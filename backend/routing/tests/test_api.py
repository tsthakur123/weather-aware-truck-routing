"""Integration test for /api/v1/routes/analyze/ with mocked upstream APIs."""

from __future__ import annotations

from unittest.mock import patch

from rest_framework.test import APIClient

from routing.services.geocoder import GeoPoint
from routing.services.osrm_client import RouteOption


def _mock_forecast(wind: float) -> dict:
    times = [f"2026-12-30T{h:02d}:00" for h in range(24)] + [
        f"2026-12-31T{h:02d}:00" for h in range(24)
    ] + [f"2027-01-01T{h:02d}:00" for h in range(24)]
    n = len(times)
    return {
        "time": times,
        "temperature_f": [55.0] * n,
        "rain_in_hr": [0.0] * n,
        "snow_in_hr": [0.0] * n,
        "wind_mph": [wind] * n,
    }


def test_analyze_recommends_safest_route_and_generates_heatmap_frames():
    routes = [
        RouteOption("route-1", "Route A (Fastest)", 100.0, 90.0, [[-98, 35], [-96.5, 35]]),
        RouteOption(
            "route-2", "Route B (North)", 120.0, 115.0, [[-98, 35], [-97, 36], [-96.5, 35]]
        ),
    ]
    call_num = 0

    def fake_wx(pts: list[tuple[float, float]]) -> tuple[list[dict], int]:
        nonlocal call_num
        wind = 48.0 if call_num == 0 else 12.0
        call_num += 1
        return [_mock_forecast(wind)] * len(pts), 1

    with (
        patch(
            "routing.views.geocode_location",
            side_effect=[
                (GeoPoint(35.0, -98.0, "Origin, OK, USA", "offline"), 0),
                (GeoPoint(35.0, -96.5, "Dest, OK, USA", "offline"), 0),
            ],
        ),
        patch("routing.views.fetch_three_routes", return_value=(routes, 1)),
        patch("routing.views.fetch_hourly_weather_batch", side_effect=fake_wx),
    ):
        client = APIClient()
        res = client.post(
            "/api/v1/routes/analyze/",
            {
                "origin": "Origin, OK",
                "destination": "Dest, OK",
                "departure_time": "2026-12-30T10:00:00Z",
                "load_weight_lb": 45000,
                "sample_interval_miles": 25,
            },
            format="json",
        )

    assert res.status_code == 200
    assert res.data["recommended_route_id"] == "route-2"
    assert res.data["routes"][0]["recommended"] is True
    assert len(res.data["heatmap_frames"]) >= 24
    # Route A should trigger >30,000 lb + 45-54 mph -> No Travel
    route_a = next(r for r in res.data["routes"] if r["route_id"] == "route-1")
    assert route_a["summary"]["no_travel_miles"] > 0
