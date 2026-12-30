"""Exact weather & load-weight risk classification rules from Spotter spec."""

from __future__ import annotations

from dataclasses import dataclass

RISK_LEVELS = {
    1: "Low",
    2: "Moderate",
    3: "High",
    4: "Severe",
    5: "No Travel",
}


@dataclass(frozen=True)
class RiskAssessment:
    score: int  # 1..5
    level: str  # Low | Moderate | High | Severe | No Travel
    wind_level: str
    rain_level: str
    snow_level: str
    load_rule_applied: str | None


def classify_wind(wind_mph: float) -> int:
    if wind_mph < 25:
        return 1
    if wind_mph < 35:
        return 2
    if wind_mph < 45:
        return 3
    if wind_mph < 55:
        return 4
    return 5


def classify_rain(rain_in_hr: float) -> int:
    if rain_in_hr < 0.10:
        return 1
    if rain_in_hr <= 0.25:
        return 2
    if rain_in_hr <= 0.50:
        return 3
    if rain_in_hr <= 1.00:
        return 4
    return 5


def classify_snow(snow_in_hr: float) -> int:
    if snow_in_hr < 0.5:
        return 1
    if snow_in_hr <= 1.0:
        return 2
    if snow_in_hr <= 2.0:
        return 3
    if snow_in_hr <= 3.0:
        return 4
    return 5


def evaluate_checkpoint_risk(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_weight_lb: float,
) -> RiskAssessment:
    """Apply exact weather thresholds + truck load-weight escalation rules."""
    wind_score = classify_wind(wind_mph)
    rain_score = classify_rain(rain_in_hr)
    snow_score = classify_snow(snow_in_hr)
    load_rule: str | None = None

    if wind_mph >= 55:
        wind_score = 5
        load_rule = "≥55 mph wind → No Travel for any load"
    elif 45 <= wind_mph < 55 and load_weight_lb > 30_000:
        wind_score = 5
        load_rule = "45–54 mph wind + >30,000 lb → No Travel"
    elif 35 <= wind_mph < 45 and load_weight_lb > 40_000:
        wind_score = max(wind_score, 4)
        load_rule = "35–44 mph wind + >40,000 lb → Severe"

    score = max(wind_score, rain_score, snow_score)
    return RiskAssessment(
        score=score,
        level=RISK_LEVELS[score],
        wind_level=RISK_LEVELS[wind_score],
        rain_level=RISK_LEVELS[rain_score],
        snow_level=RISK_LEVELS[snow_score],
        load_rule_applied=load_rule,
    )


def rank_key(summary: dict) -> tuple[float, float, float, float, float]:
    """Exact Spotter recommendation priority:
    1. Fewest No Travel miles
    2. Fewest Severe miles
    3. Fewest High miles
    4. Lowest average risk score
    5. Shortest travel time
    """
    return (
        summary["no_travel_miles"],
        summary["severe_miles"],
        summary["high_miles"],
        summary["avg_risk_score"],
        summary["duration_minutes"],
    )
