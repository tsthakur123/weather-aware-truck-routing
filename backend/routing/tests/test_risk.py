"""Unit tests verifying exact Spotter weather & load-weight risk rules."""

from __future__ import annotations

from routing.services.risk import evaluate_checkpoint_risk, rank_key


def test_wind_thresholds_standard_load():
    assert evaluate_checkpoint_risk(20, 0, 0, 20_000).level == "Low"
    assert evaluate_checkpoint_risk(25, 0, 0, 20_000).level == "Moderate"
    assert evaluate_checkpoint_risk(35, 0, 0, 20_000).level == "High"
    assert evaluate_checkpoint_risk(45, 0, 0, 20_000).level == "Severe"
    assert evaluate_checkpoint_risk(55, 0, 0, 10_000).level == "No Travel"


def test_load_weight_escalation_rules():
    # 45-54 mph + >30,000 lb -> No Travel
    r1 = evaluate_checkpoint_risk(48, 0, 0, 35_000)
    assert r1.level == "No Travel"
    assert r1.load_rule_applied is not None

    # 35-44 mph + >40,000 lb -> Severe
    r2 = evaluate_checkpoint_risk(38, 0, 0, 45_000)
    assert r2.level == "Severe"
    assert r2.load_rule_applied is not None

    # 35-44 mph + 35,000 lb -> stays High
    r3 = evaluate_checkpoint_risk(38, 0, 0, 35_000)
    assert r3.level == "High"
    assert r3.load_rule_applied is None


def test_rain_and_snow_thresholds():
    assert evaluate_checkpoint_risk(5, 0.05, 0, 20_000).level == "Low"
    assert evaluate_checkpoint_risk(5, 0.20, 0, 20_000).level == "Moderate"
    assert evaluate_checkpoint_risk(5, 0.40, 0, 20_000).level == "High"
    assert evaluate_checkpoint_risk(5, 0.80, 0, 20_000).level == "Severe"
    assert evaluate_checkpoint_risk(5, 1.20, 0, 20_000).level == "No Travel"

    assert evaluate_checkpoint_risk(5, 0, 0.4, 20_000).level == "Low"
    assert evaluate_checkpoint_risk(5, 0, 0.8, 20_000).level == "Moderate"
    assert evaluate_checkpoint_risk(5, 0, 1.5, 20_000).level == "High"
    assert evaluate_checkpoint_risk(5, 0, 2.5, 20_000).level == "Severe"
    assert evaluate_checkpoint_risk(5, 0, 3.5, 20_000).level == "No Travel"


def test_route_ranking_prefers_safety_over_duration():
    fast_risky = {
        "no_travel_miles": 0.0,
        "severe_miles": 40.0,
        "high_miles": 20.0,
        "avg_risk_score": 2.4,
        "duration_minutes": 300.0,
    }
    slower_safe = {
        "no_travel_miles": 0.0,
        "severe_miles": 0.0,
        "high_miles": 10.0,
        "avg_risk_score": 1.3,
        "duration_minutes": 360.0,
    }
    assert rank_key(slower_safe) < rank_key(fast_risky)
