"""DRF views for Weather-Aware Truck Routing."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RouteAnalyzeRequestSerializer
from .services.geocoder import GeocodingError, geocode_location
from .services.osrm_client import RoutingError, fetch_three_routes, sample_checkpoints
from .services.risk import evaluate_checkpoint_risk, rank_key
from .services.weather_client import (
    WeatherError,
    extract_hour_slice,
    fetch_hourly_weather_batch,
)

logger = logging.getLogger(__name__)


def _find_hour_index(times: list[str], target_dt: datetime) -> int:
    """Find the closest hourly forecast index for a UTC target datetime."""
    if not times:
        return 0
    target_key = target_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:00")
    try:
        return times.index(target_key)
    except ValueError:
        if target_key < times[0]:
            return 0
        return len(times) - 1


def _thin_geometry(coords: list[list[float]], max_pts: int = 800) -> list[list[float]]:
    if len(coords) <= max_pts:
        return [[round(c[0], 5), round(c[1], 5)] for c in coords]
    step = max(1, len(coords) // max_pts)
    thinned = coords[::step]
    if thinned[-1] != coords[-1]:
        thinned.append(coords[-1])
    return [[round(c[0], 5), round(c[1], 5)] for c in thinned]


class HealthView(APIView):
    def get(self, request: Request) -> Response:
        return Response({"status": "ok", "service": "weather-aware-truck-routing"})


class RouteAnalyzeView(APIView):
    """Analyze 3 route options with ETA-aligned weather risk & 48-hr heatmap frames."""

    def post(self, request: Request) -> Response:
        t0 = time.perf_counter()
        serializer = RouteAnalyzeRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        origin_q: str = data["origin"]
        dest_q: str = data["destination"]
        load_weight_lb: float = data["load_weight_lb"]
        interval_miles: int = int(data["sample_interval_miles"])
        departure: datetime = data.get("departure_time") or datetime.now(UTC)
        if departure.tzinfo is None:
            departure = departure.replace(tzinfo=UTC)
        else:
            departure = departure.astimezone(UTC)

        api_calls = {"geocoding": 0, "routing": 0, "weather": 0}

        try:
            origin_pt, g1 = geocode_location(origin_q)
            dest_pt, g2 = geocode_location(dest_q)
            api_calls["geocoding"] = g1 + g2
        except GeocodingError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            route_options, r_calls = fetch_three_routes(
                origin_pt.latitude,
                origin_pt.longitude,
                dest_pt.latitude,
                dest_pt.longitude,
            )
            api_calls["routing"] = r_calls
        except RoutingError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        # Sample checkpoints for each route, then batch-fetch weather in ONE call per route.
        route_checkpoints = [
            sample_checkpoints(opt, interval_miles=interval_miles, max_checkpoints=35)
            for opt in route_options
        ]

        route_forecasts: list[list[dict]] = []
        try:
            for cps in route_checkpoints:
                pts = [(cp["latitude"], cp["longitude"]) for cp in cps]
                fx, w_calls = fetch_hourly_weather_batch(pts)
                api_calls["weather"] += w_calls
                route_forecasts.append(fx)
        except WeatherError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        # Determine base hour index for the 0–48 hour forecast heatmap slider.
        base_times = (
            route_forecasts[0][0]["time"]
            if route_forecasts and route_forecasts[0]
            else []
        )
        base_hour_idx = _find_hour_index(base_times, departure)
        max_forecast_hours = max(0, min(48, len(base_times) - 1 - base_hour_idx))

        analyzed_routes: list[dict] = []
        # Pre-compute 48-hour heatmap frames across all corridor points (0 extra API calls!).
        heatmap_frames: list[dict] = [
            {
                "hour_offset": h,
                "timestamp": (
                    base_times[base_hour_idx + h]
                    if base_times and base_hour_idx + h < len(base_times)
                    else (departure + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00")
                ),
                "points": [],  # [lat, lon, risk_score_1_to_5, wind_mph, rain_in_hr, snow_in_hr]
            }
            for h in range(max_forecast_hours + 1)
        ]

        for opt, cps, forecasts in zip(
            route_options, route_checkpoints, route_forecasts, strict=True
        ):
            enriched_cps: list[dict] = []
            miles_by_level = {
                "Low": 0.0,
                "Moderate": 0.0,
                "High": 0.0,
                "Severe": 0.0,
                "No Travel": 0.0,
            }
            weighted_risk_sum = 0.0
            total_seg_miles = 0.0
            load_rules_hit: set[str] = set()

            for i, (cp, fx) in enumerate(zip(cps, forecasts, strict=True)):
                eta_dt = departure + timedelta(minutes=cp["eta_minutes"])
                eta_idx = _find_hour_index(fx.get("time", []), eta_dt)
                wx = extract_hour_slice(fx, eta_idx)
                risk = evaluate_checkpoint_risk(
                    wind_mph=wx["wind_mph"],
                    rain_in_hr=wx["rain_in_hr"],
                    snow_in_hr=wx["snow_in_hr"],
                    load_weight_lb=load_weight_lb,
                )
                if risk.load_rule_applied:
                    load_rules_hit.add(risk.load_rule_applied)

                # Attribute segment length (midpoint rule) to this checkpoint's risk level.
                prev_m = cps[i - 1]["mile_marker"] if i > 0 else cp["mile_marker"]
                next_m = cps[i + 1]["mile_marker"] if i + 1 < len(cps) else cp["mile_marker"]
                seg_miles = (next_m - prev_m) / 2.0 if 0 < i < len(cps) - 1 else (
                    (cps[1]["mile_marker"] - cp["mile_marker"]) / 2.0
                    if i == 0 and len(cps) > 1
                    else (cp["mile_marker"] - cps[i - 1]["mile_marker"]) / 2.0
                    if i > 0
                    else opt.distance_miles
                )
                miles_by_level[risk.level] += seg_miles
                weighted_risk_sum += risk.score * seg_miles
                total_seg_miles += seg_miles

                enriched_cps.append(
                    {
                        **cp,
                        "eta_iso": eta_dt.strftime("%Y-%m-%dT%H:%MZ"),
                        "weather": wx,
                        "risk": {
                            "score": risk.score,
                            "level": risk.level,
                            "wind_level": risk.wind_level,
                            "rain_level": risk.rain_level,
                            "snow_level": risk.snow_level,
                            "load_rule_applied": risk.load_rule_applied,
                        },
                    }
                )

                # Populate 0–48 hr heatmap slider frames (stride 2 on large routes keeps JSON lean).
                if i % 2 == 0 or i == len(cps) - 1:
                    for h in range(max_forecast_hours + 1):
                        h_wx = extract_hour_slice(fx, base_hour_idx + h)
                        h_risk = evaluate_checkpoint_risk(
                            wind_mph=h_wx["wind_mph"],
                            rain_in_hr=h_wx["rain_in_hr"],
                            snow_in_hr=h_wx["snow_in_hr"],
                            load_weight_lb=load_weight_lb,
                        )
                        heatmap_frames[h]["points"].append(
                            [
                                cp["latitude"],
                                cp["longitude"],
                                h_risk.score,
                                h_wx["wind_mph"],
                                h_wx["rain_in_hr"],
                                h_wx["snow_in_hr"],
                            ]
                        )

            avg_risk = (weighted_risk_sum / total_seg_miles) if total_seg_miles > 0 else 1.0
            max_score = max((c["risk"]["score"] for c in enriched_cps), default=1)
            level_names = {1: "Low", 2: "Moderate", 3: "High", 4: "Severe", 5: "No Travel"}

            summary = {
                "distance_miles": round(opt.distance_miles, 1),
                "duration_minutes": round(opt.duration_minutes, 1),
                "avg_risk_score": round(avg_risk, 2),
                "max_risk_score": max_score,
                "max_risk_level": level_names[max_score],
                "low_miles": round(miles_by_level["Low"], 1),
                "moderate_miles": round(miles_by_level["Moderate"], 1),
                "high_miles": round(miles_by_level["High"], 1),
                "severe_miles": round(miles_by_level["Severe"], 1),
                "no_travel_miles": round(miles_by_level["No Travel"], 1),
                "load_rules_triggered": sorted(load_rules_hit),
            }

            analyzed_routes.append(
                {
                    "route_id": opt.route_id,
                    "label": opt.label,
                    "recommended": False,
                    "recommendation_reason": "",
                    "summary": summary,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": _thin_geometry(opt.coordinates),
                    },
                    "checkpoints": enriched_cps,
                }
            )

        # Rank routes strictly using Spotter's exact safety priority order.
        ranked = sorted(analyzed_routes, key=lambda r: rank_key(r["summary"]))
        best = ranked[0]
        best["recommended"] = True
        best["recommendation_reason"] = (
            f"Safest option: {best['summary']['no_travel_miles']} mi No Travel, "
            f"{best['summary']['severe_miles']} mi Severe, "
            f"{best['summary']['high_miles']} mi High, "
            f"avg risk {best['summary']['avg_risk_score']}/5."
        )
        for rank_idx, route in enumerate(ranked, start=1):
            route["rank"] = rank_idx

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return Response(
            {
                "query": {
                    "origin": {
                        "query": origin_q,
                        "display_name": origin_pt.display_name,
                        "latitude": round(origin_pt.latitude, 5),
                        "longitude": round(origin_pt.longitude, 5),
                    },
                    "destination": {
                        "query": dest_q,
                        "display_name": dest_pt.display_name,
                        "latitude": round(dest_pt.latitude, 5),
                        "longitude": round(dest_pt.longitude, 5),
                    },
                    "departure_time": departure.strftime("%Y-%m-%dT%H:%MZ"),
                    "load_weight_lb": load_weight_lb,
                    "sample_interval_miles": interval_miles,
                },
                "recommended_route_id": best["route_id"],
                "routes": ranked,
                "heatmap_frames": heatmap_frames,
                "meta": {
                    "external_api_calls": api_calls,
                    "total_external_calls": sum(api_calls.values()),
                    "response_time_ms": round(elapsed_ms, 1),
                },
            },
            status=status.HTTP_200_OK,
        )
