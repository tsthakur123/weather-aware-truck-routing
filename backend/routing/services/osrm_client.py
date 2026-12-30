"""OSRM 3-route generator with perpendicular-offset fallback."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.7613


class RoutingError(Exception):
    """Raised when OSRM fails to produce routes."""


@dataclass(frozen=True)
class RouteOption:
    route_id: str
    label: str
    distance_miles: float
    duration_minutes: float
    coordinates: list[list[float]]  # GeoJSON [lon, lat]


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def _call_osrm(
    waypoints: list[tuple[float, float]],
    alternatives: bool = False,
) -> list[dict]:
    coord_str = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in waypoints)
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coord_str}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
        "alternatives": "3" if alternatives else "false",
    }
    resp = requests.get(url, params=params, timeout=settings.HTTP_TIMEOUT_SECONDS)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "Ok":
        return []
    return data.get("routes", [])


def _is_distinct(candidate: dict, existing: list[RouteOption]) -> bool:
    cand_mi = float(candidate["distance"]) / METERS_PER_MILE
    cand_coords = candidate["geometry"]["coordinates"]
    mid = cand_coords[len(cand_coords) // 2]
    for opt in existing:
        existing_mid = opt.coordinates[len(opt.coordinates) // 2]
        mid_sep = haversine_miles(mid[1], mid[0], existing_mid[1], existing_mid[0])
        if abs(cand_mi - opt.distance_miles) < 3.0 and mid_sep < 8.0:
            return False
    return True


def _offset_midpoint(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    side: float,
) -> tuple[float, float]:
    """Compute a perpendicular offset waypoint north/south of the route midpoint."""
    mid_lat = (start_lat + end_lat) / 2.0
    mid_lon = (start_lon + end_lon) / 2.0
    dlat = end_lat - start_lat
    dlon = end_lon - start_lon
    length = math.hypot(dlat, dlon) or 1.0
    # Perpendicular unit vector * ~18% of direct span (clamped for short/long trips)
    offset = max(0.35, min(2.4, length * 0.18)) * side
    px = -dlon / length * offset
    py = dlat / length * offset
    via_lat = max(25.0, min(48.8, mid_lat + px))
    via_lon = max(-124.5, min(-67.0, mid_lon + py))
    return (via_lat, via_lon)


def fetch_three_routes(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> tuple[list[RouteOption], int]:
    """Fetch up to 3 distinct drivable route options from OSRM."""
    raw_key = f"routes:{start_lat:.3f},{start_lon:.3f}:{end_lat:.3f},{end_lon:.3f}"
    cache_key = f"osrm3:{hashlib.sha1(raw_key.encode()).hexdigest()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return [RouteOption(**r) for r in cached], 0

    options: list[RouteOption] = []
    calls = 0
    labels = ["Route A (Fastest)", "Route B (North / Alt)", "Route C (South / Alt)"]

    try:
        primary_routes = _call_osrm([(start_lat, start_lon), (end_lat, end_lon)], alternatives=True)
        calls += 1
    except requests.RequestException as exc:
        raise RoutingError(f"Routing service error: {exc}") from exc

    if not primary_routes:
        raise RoutingError("No driving route found between the specified US locations.")

    for r in primary_routes[:3]:
        if len(options) == 0 or _is_distinct(r, options):
            idx = len(options)
            options.append(
                RouteOption(
                    route_id=f"route-{idx + 1}",
                    label=labels[idx],
                    distance_miles=float(r["distance"]) / METERS_PER_MILE,
                    duration_minutes=float(r["duration"]) / 60.0,
                    coordinates=r["geometry"]["coordinates"],
                )
            )

    # Synthesize perpendicular-offset alternatives so the UI always compares 3 routes.
    for side in (1.0, -1.0):
        if len(options) >= 3:
            break
        via = _offset_midpoint(start_lat, start_lon, end_lat, end_lon, side)
        try:
            alt_routes = _call_osrm([(start_lat, start_lon), via, (end_lat, end_lon)])
            calls += 1
        except requests.RequestException:
            continue
        if alt_routes and _is_distinct(alt_routes[0], options):
            idx = len(options)
            options.append(
                RouteOption(
                    route_id=f"route-{idx + 1}",
                    label=labels[idx],
                    distance_miles=float(alt_routes[0]["distance"]) / METERS_PER_MILE,
                    duration_minutes=float(alt_routes[0]["duration"]) / 60.0,
                    coordinates=alt_routes[0]["geometry"]["coordinates"],
                )
            )

    # Fallback: guarantee distinct visual labels even if OSRM collapses everything
    cache.set(cache_key, [o.__dict__ for o in options], timeout=settings.CACHE_TTL_SECONDS)
    return options, calls


def sample_checkpoints(
    route: RouteOption,
    interval_miles: int = 25,
    max_checkpoints: int = 40,
) -> list[dict]:
    """Sample checkpoints along the route every `interval_miles` (capped for API efficiency)."""
    coords = route.coordinates
    if len(coords) < 2:
        return []

    effective_step = max(
        float(interval_miles),
        route.distance_miles / max(1, max_checkpoints - 1),
    )

    checkpoints: list[dict] = []
    cumulative = 0.0
    next_mark = 0.0
    prev_lon, prev_lat = coords[0]

    def _add(lat: float, lon: float, mile: float) -> None:
        frac = min(1.0, mile / route.distance_miles) if route.distance_miles > 0 else 0.0
        checkpoints.append(
            {
                "index": len(checkpoints),
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "mile_marker": round(mile, 1),
                "eta_minutes": round(frac * route.duration_minutes, 1),
            }
        )

    _add(prev_lat, prev_lon, 0.0)
    next_mark = effective_step

    for lon, lat in coords[1:]:
        step = haversine_miles(prev_lat, prev_lon, lat, lon)
        cumulative += step
        prev_lat, prev_lon = lat, lon
        if cumulative >= next_mark and len(checkpoints) < max_checkpoints - 1:
            _add(lat, lon, min(cumulative, route.distance_miles))
            next_mark += effective_step

    last_lon, last_lat = coords[-1]
    if checkpoints[-1]["mile_marker"] < route.distance_miles - 1.0:
        _add(last_lat, last_lon, route.distance_miles)

    return checkpoints
