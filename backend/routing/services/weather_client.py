"""Batch Open-Meteo hourly forecast client (zero API key, 1 call per route)."""

from __future__ import annotations

import hashlib
import logging

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


class WeatherError(Exception):
    """Raised when Open-Meteo fails to return forecast data."""


def fetch_hourly_weather_batch(
    points: list[tuple[float, float]],
) -> tuple[list[dict], int]:
    """Fetch 72-hour hourly weather for multiple (lat, lon) points in ONE HTTP call.

    Returns (list_of_location_forecasts, external_api_calls_made).
    Each entry contains aligned arrays for `time`, `temperature_2m` (°F),
    `rain` (in/hr), `snowfall` (in/hr), and `wind_speed_10m` (mph).
    """
    if not points:
        return [], 0

    sig = ";".join(f"{lat:.2f},{lon:.2f}" for lat, lon in points)
    cache_key = f"wx:{hashlib.sha1(sig.encode()).hexdigest()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached, 0

    lats = ",".join(f"{lat:.4f}" for lat, _ in points)
    lons = ",".join(f"{lon:.4f}" for _, lon in points)
    params = {
        "latitude": lats,
        "longitude": lons,
        "hourly": "temperature_2m,rain,snowfall,wind_speed_10m",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
        "forecast_days": 3,
        "timezone": "UTC",
    }

    try:
        resp = requests.get(
            settings.OPEN_METEO_BASE_URL,
            params=params,
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        raise WeatherError(f"Weather service error: {exc}") from exc

    # Open-Meteo returns a dict for 1 point and a list for >1 points.
    items = payload if isinstance(payload, list) else [payload]
    normalized: list[dict] = []
    for item in items:
        hourly = item.get("hourly") or {}
        normalized.append(
            {
                "time": hourly.get("time", []),
                "temperature_f": hourly.get("temperature_2m", []),
                "rain_in_hr": hourly.get("rain", []),
                "snow_in_hr": hourly.get("snowfall", []),
                "wind_mph": hourly.get("wind_speed_10m", []),
            }
        )

    cache.set(cache_key, normalized, timeout=settings.CACHE_TTL_SECONDS)
    return normalized, 1


def extract_hour_slice(forecast: dict, hour_index: int) -> dict:
    """Safely read weather values at `hour_index`, clamping to available forecast length."""
    times = forecast.get("time") or []
    if not times:
        return {
            "time": None,
            "temperature_f": 60.0,
            "rain_in_hr": 0.0,
            "snow_in_hr": 0.0,
            "wind_mph": 0.0,
        }
    idx = max(0, min(hour_index, len(times) - 1))

    def _val(key: str, default: float = 0.0) -> float:
        arr = forecast.get(key) or []
        v = arr[idx] if idx < len(arr) else None
        return float(v) if v is not None else default

    return {
        "time": times[idx],
        "temperature_f": round(_val("temperature_f", 60.0), 1),
        "rain_in_hr": round(_val("rain_in_hr", 0.0), 3),
        "snow_in_hr": round(_val("snow_in_hr", 0.0), 3),
        "wind_mph": round(_val("wind_mph", 0.0), 1),
    }
