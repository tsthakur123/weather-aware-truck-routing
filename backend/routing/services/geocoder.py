"""Offline US city geocoder with SHA-1 cached Nominatim fallback."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI",
    "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN",
    "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH",
    "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA",
    "WV", "WI", "WY",
}

STATE_NAME_TO_ABBR = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
    "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
    "DISTRICT OF COLUMBIA": "DC", "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI",
    "IDAHO": "ID", "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
    "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
    "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN", "MISSISSIPPI": "MS",
    "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK",
    "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI",
    "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX",
    "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}

_CITY_INDEX: dict[tuple[str, str], tuple[float, float]] | None = None


class GeocodingError(Exception):
    """Raised when a US location cannot be geocoded."""


@dataclass(frozen=True)
class GeoPoint:
    latitude: float
    longitude: float
    display_name: str
    source: str


def normalize_city(city: str) -> str:
    cleaned = city.strip().upper()
    cleaned = re.sub(r"\s+\([^)]*\)", "", cleaned)
    cleaned = re.sub(r"[^A-Z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^ST\s+", "SAINT ", cleaned)
    cleaned = re.sub(r"^FT\s+", "FORT ", cleaned)
    cleaned = re.sub(r"^MT\s+", "MOUNT ", cleaned)
    return cleaned


def _load_city_index() -> dict[tuple[str, str], tuple[float, float]]:
    global _CITY_INDEX
    if _CITY_INDEX is not None:
        return _CITY_INDEX
    path = Path(settings.US_CITIES_PATH)
    index: dict[tuple[str, str], tuple[float, float]] = {}
    if path.exists():
        for rec in json.loads(path.read_text(encoding="utf-8")):
            st = str(rec["state"]).strip().upper()
            ct = normalize_city(str(rec["city"]))
            index[(ct, st)] = (float(rec["lat"]), float(rec["lon"]))
    else:
        logger.warning("Offline US cities dataset missing at %s", path)
    _CITY_INDEX = index
    return index


def _parse_query(query: str) -> tuple[str | None, str | None]:
    cleaned = re.sub(r",?\s*(USA|US|UNITED STATES)\s*$", "", query.strip(), flags=re.I)
    if "," not in cleaned:
        return None, None
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if len(parts) < 2:
        return None, None
    raw_state = parts[-1].upper()
    state = raw_state if raw_state in US_STATES else STATE_NAME_TO_ABBR.get(raw_state)
    return (parts[0], state) if state else (None, None)


def geocode_location(query: str) -> tuple[GeoPoint, int]:
    cleaned = query.strip()
    if not cleaned:
        raise GeocodingError("Location cannot be empty.")

    cache_key = f"geo:{hashlib.sha1(cleaned.lower().encode('utf-8')).hexdigest()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return GeoPoint(**cached), 0

    city, state = _parse_query(cleaned)
    if city and state:
        idx = _load_city_index()
        norm = normalize_city(city)
        for cand in (norm, norm.replace("SAINT ", "ST "), norm.replace("FORT ", "FT ")):
            if (cand, state) in idx:
                lat, lon = idx[(cand, state)]
                pt = GeoPoint(lat, lon, f"{city.title()}, {state}, USA", "offline_city_index")
                cache.set(cache_key, pt.__dict__, timeout=settings.CACHE_TTL_SECONDS)
                return pt, 0

    try:
        resp = requests.get(
            f"{settings.NOMINATIM_BASE_URL}/search",
            params={"q": cleaned, "countrycodes": "us", "format": "json", "limit": 1},
            headers={"User-Agent": settings.NOMINATIM_USER_AGENT},
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise GeocodingError(f"Failed to geocode '{cleaned}': {exc}") from exc

    if not results:
        raise GeocodingError(f"No US location found for '{cleaned}'.")

    top = results[0]
    pt = GeoPoint(
        float(top["lat"]),
        float(top["lon"]),
        top.get("display_name", cleaned),
        "nominatim",
    )
    cache.set(cache_key, pt.__dict__, timeout=settings.CACHE_TTL_SECONDS)
    return pt, 1
