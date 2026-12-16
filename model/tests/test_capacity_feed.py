"""The productive capacity feed for the demo tenants.

These pin what the screens rely on and what the demo must never do:

- the array accounting used for forecasts gives the same answer as the frame
  accounting in capacity.compute;
- the calibration finds the fatigue effect the generator put in;
- every window's losses and effective hours add up to its planned hours;
- a crew under the suppression threshold carries no figures, and nothing in
  the feed describes a person;
- the forecast's range brackets its central figure, and the open actions
  change nothing before they start;
- building twice gives the same feed.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_capacity_feeds as B  # noqa: E402
from capacity import synthetic as S  # noqa: E402
from capacity.compute import compute_capacity  # noqa: E402


@pytest.fixture(scope="module")
def feed():
    return B.build("base")


@pytest.fixture(scope="module")
def history():
    prof = S.MINING_AND_POWER
    crews = S.build_crews(prof, B.THRESHOLD)
    rates = S.department_rates()
    days = pd.date_range(end=pd.Timestamp(B.AS_OF), periods=56)
    sim = S.simulate(prof, crews, days, B.AS_OF, rates, np.random.default_rng(prof.seed))
    return prof, crews, days, sim


def test_array_accounting_matches_the_frame_accounting(history):
    prof, crews, days, sim = history
    params = B.params_for(S.TRUE_FATIGUE_LOSS_PER_POINT)
    acc = B.capacity_arrays(sim, params)
    df = S.crew_days(prof, crews, days, sim, B.AS_OF)
    # The frame rounds the score and stoppage minutes for display; give it the
    # unrounded values so the two accountings can be held to the same answer.
    on = sim["on"] & (sim["scheduled"] > 0)
    df["fatigue_score"] = sim["fatigue"][on]
    df["disruption_minutes"] = sim["disruption"][0][on]
    cap = compute_capacity(df, params)
    for key, col in [("planned", "planned_minutes"), ("absence", "absence_minutes"),
                     ("fatigue", "fatigue_minutes"), ("presenteeism", "presenteeism_minutes"),
                     ("disruption", "disruption_minutes_applied"), ("effective", "effective_minutes")]:
        assert acc[key][0][on].sum() == pytest.approx(cap[col].sum(), rel=1e-9), key


def test_calibration_recovers_the_fatigue_effect(feed):
    m = feed["method"]
    lo, hi = m["ci90"]
    assert m["applied"] is True
    assert lo <= m["true_per_point"] <= hi
    assert abs(m["estimated_per_point"] - m["true_per_point"]) / m["true_per_point"] < 0.1
    # measured with the estimate, capacity is within a fifth of a point of the truth
    assert abs(m["capacity_ratio_estimated"] - m["capacity_ratio_true"]) < 0.002


def test_calibration_applies_nothing_when_there_is_no_effect(history):
    prof, crews, days, sim = history
    df = S.crew_days(prof, crews, days, sim, B.AS_OF)
    # Rebuild output with no fatigue loss at all.
    available = df["present_headcount"] * df["shift_minutes"] + df["overtime_minutes"]
    imp = df["presenteeism_impairment"].astype(float).fillna(0.0)
    noise = np.random.default_rng(3).lognormal(0, 0.03, len(df))
    df["output_actual"] = np.clip(available * (1 - imp) - df["disruption_minutes"], 0, None) * noise
    m = B.calibrate_fatigue(df)
    assert m["ci90"][0] <= 0.0002
    assert m["estimated_per_point"] < 0.0004


@pytest.mark.parametrize("window", list(B.WINDOWS))
def test_every_window_adds_up(feed, window):
    w = feed["windows"][window]
    lost = sum(v["hours"] for v in w["losses"].values())
    assert w["effective_hours"] + lost == pytest.approx(w["planned_hours"], abs=len(w["losses"]) + 1)
    shares = sum(v["share"] for v in w["losses"].values())
    assert w["capacity_ratio"] + shares == pytest.approx(1.0, abs=0.001)
    health = sum(w["losses"][k]["hours"] for k in B.HEALTH)
    assert w["health_loss_hours"] == pytest.approx(health, abs=len(B.HEALTH))
    assert w["cost_rand"] == round(w["health_loss_hours"] * feed["cost_per_hour_rand"])
    assert w["absence_split"]["sick"] + w["absence_split"]["other"] == pytest.approx(1.0, abs=0.001)


def test_disruption_is_never_counted_as_health(feed):
    w = feed["windows"]["four_weeks"]
    health = sum(w["losses"][k]["hours"] for k in B.HEALTH)
    assert w["losses"]["disruption"]["hours"] > 0
    assert w["health_loss_hours"] == pytest.approx(health, abs=len(B.HEALTH))


def test_a_small_crew_carries_no_figures(feed):
    small = [c for s in feed["groups"]["sites"] for c in s["crews"] if c["suppressed"]]
    assert small, "the demo should show at least one suppressed crew"
    for c in small:
        assert set(c) == {"name", "pattern", "suppressed"}, c
    shown = [c for s in feed["groups"]["sites"] for c in s["crews"] if not c["suppressed"]]
    assert all(c["size"] >= feed["suppression_threshold"] for c in shown)


def test_nothing_in_the_feed_describes_a_person(feed):
    text = json.dumps(feed).lower()
    for word in ["employee_id", "employee_key", "individual", "person_id", "row_id"]:
        assert word not in text, word

    def keys(v):
        if isinstance(v, dict):
            for k, x in v.items():
                yield k
                yield from keys(x)
        elif isinstance(v, list):
            for x in v:
                yield from keys(x)

    assert not {k for k in keys(feed) if "employee" in k or "person" in k}


def test_the_grid_cells_cover_the_heatmap_days(feed):
    n = len(feed["groups"]["days"])
    assert n == B.HEATMAP_DAYS
    for s in feed["groups"]["sites"]:
        for c in s["crews"]:
            if not c["suppressed"]:
                assert len(c["cells"]) == n
                assert all(v is None or 0 < v < 1.2 for v in c["cells"])


def test_the_forecast_range_brackets_the_forecast(feed):
    fc = feed["forecast"]
    assert len(fc["days"]) == B.FORECAST_DAYS
    for site in fc["sites"].values():
        for p in site["planned"] + site["with_actions"]:
            assert p["low"] <= p["ratio"] + 0.002 and p["ratio"] <= p["high"] + 0.002


def test_open_actions_change_nothing_before_they_start(feed):
    fc = feed["forecast"]
    start = fc["actions_from"]
    for site in fc["sites"].values():
        for d, p, a in zip(fc["days"], site["planned"], site["with_actions"], strict=True):
            if d["date"] < start:
                assert p == a


def test_open_actions_recover_capacity(feed):
    assert len(feed["opportunities"]) == 3
    for o in feed["opportunities"]:
        assert o["recoverable_hours_month"] > 0, o
        assert o["crews"] >= 1
    assert feed["recoverable_hours_month"] == sum(o["recoverable_hours_month"] for o in feed["opportunities"])
    fc = feed["forecast"]["sites"]["all"]
    assert np.mean([p["ratio"] for p in fc["with_actions"]]) > np.mean([p["ratio"] for p in fc["planned"]])


def test_pressure_points_are_below_target(feed):
    fc = feed["forecast"]
    assert fc["pressure_points"]
    for p in fc["pressure_points"]:
        assert p["ratio"] < fc["target"]
        assert p["short_hours"] > 0
        assert p["driver"] and p["response"]


def test_the_post_festive_return_is_flagged(feed):
    drivers = {(p["date"], p["driver"]) for p in feed["forecast"]["pressure_points"]}
    assert ("2026-12-28", "Post-festive return") in drivers


def test_building_twice_gives_the_same_feed(feed):
    assert B.build("base") == feed


def test_return_days_follow_public_holidays():
    days = pd.date_range("2026-12-14", "2026-12-31")
    r = dict(zip([d.date() for d in days], S._returns(days), strict=True))
    assert r[date(2026, 12, 17)]      # after the Day of Reconciliation
    assert r[date(2026, 12, 28)]      # after Christmas and the Day of Goodwill
    assert not r[date(2026, 12, 21)]  # an ordinary Monday
    assert not r[date(2026, 12, 25)]  # the holiday itself
