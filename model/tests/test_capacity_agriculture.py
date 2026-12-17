"""The Agriculture tenant: heat as the fatigue-type driver.

These pin:

- heat in the accounting: shift-window WBGT and acclimatization, with the
  old daily-maximum behaviour unchanged for anyone who supplies neither;
- the heat calibration recovering the effect the generator put in;
- the tenant's own calendar: a harvest season, US holidays, rest days with
  nothing to forecast, and a season with no period before it;
- the heat page: the hottest day, the early start costing less than the
  standard one, and crews in their first days counted as acclimatizing;
- the heat actions, and a non-heat action measured without the weather.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_capacity_feeds as B  # noqa: E402
from capacity import synthetic as S  # noqa: E402
from capacity.compute import CapacityParams, compute_capacity  # noqa: E402
from capacity.schema import coerce  # noqa: E402


@pytest.fixture(scope="module")
def feed():
    return B.build("agriculture")


def _row(**kw):
    base = {"period_date": "2026-08-20", "crew_id": "c1", "department": "Field", "scheduled_headcount": 10,
            "present_headcount": 10, "shift_minutes": 480, "overtime_minutes": 0, "output_actual": 1.0,
            "wbgt_max_c": 31.0}
    base.update(kw)
    return coerce(pd.DataFrame([base]), "test")


def test_heat_uses_the_shift_window_and_acclimatization_when_supplied():
    p = CapacityParams(heat_threshold_c=26.67, heat_loss_per_degree=0.04)
    daily = compute_capacity(_row(), p)
    shift = compute_capacity(_row(wbgt_shift_c=28.67), p)
    new = compute_capacity(_row(wbgt_shift_c=28.67, heat_sensitivity=1.8), p)
    # the daily maximum alone: 4.33 degrees over
    assert daily["heat_minutes"].iloc[0] == pytest.approx(4800 * 4.33 * 0.04, rel=1e-3)
    # the shift window: 2 degrees over
    assert shift["heat_minutes"].iloc[0] == pytest.approx(4800 * 2 * 0.04)
    assert new["heat_minutes"].iloc[0] == pytest.approx(4800 * 2 * 0.04 * 1.8)


def test_the_heat_calibration_recovers_the_effect(feed):
    m = feed["method"]
    assert m["driver"] == "heat" and m["unit"] == "degree_c"
    assert m["applied"] is True
    assert m["ci90"][0] <= m["true_per_point"] <= m["ci90"][1]
    assert abs(m["capacity_ratio_estimated"] - m["capacity_ratio_true"]) < 0.002


def test_the_tenant_measures_heat_not_roster_fatigue(feed):
    assert feed["drivers_measured"] == ["absence", "heat", "presenteeism", "disruption"]
    w = feed["windows"]["four_weeks"]
    assert w["losses"]["fatigue"]["hours"] == 0
    assert w["losses"]["heat"]["hours"] > 0
    assert "heat" in feed["drivers"] and "fatigue" not in feed["drivers"]


def test_the_season_has_no_period_before_it(feed):
    season = feed["windows"]["quarter"]
    assert season["label"] == "Season"
    assert season["start"] == "2026-06-01"
    assert season["trend_points"] is None


def test_rest_days_have_nothing_to_forecast(feed):
    fc = feed["forecast"]
    for d, p in zip(fc["days"], fc["sites"]["all"]["planned"], strict=True):
        if pd.Timestamp(d["date"]).weekday() == 6:
            assert p["ratio"] is None and p["planned_hours"] == 0
        else:
            assert p["ratio"] is not None


def test_us_holidays_not_south_african_ones():
    prof = S.VALLEY_GROWERS
    assert "2026-07-03" in prof.holidays
    assert "2026-12-16" not in prof.holidays


def test_crews_are_rostered_only_from_the_day_they_joined():
    prof = S.VALLEY_GROWERS
    crews = S.build_crews(prof, B.THRESHOLD)
    days = pd.date_range("2026-08-10", "2026-08-22")
    sim = S.simulate(prof, crews, days, prof.as_of, S.department_rates(profile=prof), np.random.default_rng(1))
    for site, letter, when in prof.late_joiners:
        i = int(np.flatnonzero(crews["crew_id"].to_numpy() == f"{site}:Crew {letter}")[0])
        assert not sim["on"][i, days < pd.Timestamp(when)].any()
        assert sim["on"][i, days >= pd.Timestamp(when)].any()


def test_the_heat_page_picks_the_hottest_day(feed):
    h = feed["drivers"]["heat"]
    hottest = h["hottest"]
    assert hottest["max_c"] == max(d["max_c"] for d in h["focus_days"])
    assert hottest["loss_early"] < hottest["loss_standard"]
    assert hottest["hours_above_85"] > 0 and hottest["above_from"] < hottest["above_to"]
    assert hottest["crews_acclimatizing"] >= 1
    joined = next(g for g in h["acclimatization"] if g["group"] == "Joined this week")
    assert joined["crews"] == len(S.VALLEY_GROWERS.late_joiners)


def test_heat_actions_recover_time_this_week(feed):
    keys = {o["key"] for o in feed["opportunities"]}
    assert {"open-heat-early-start", "open-heat-breaks", "open-acclimatization"} <= keys
    assert feed["action_horizon"] == "this week"
    for o in feed["opportunities"]:
        assert o["recoverable_hours_month"] > 0


def test_the_hot_days_drive_the_pressure_points(feed):
    assert feed["forecast"]["pressure_points"]
    assert any("WBGT" in p["driver"] for p in feed["forecast"]["pressure_points"])


def test_past_actions_follow_the_design(feed):
    results = {a["key"]: a["result"] for a in feed["recovered"]["actions"]}
    assert results["shade-a7"] == "Confirmed"
    assert results["early-b3"] == "Measuring"
    assert results["back-c2"] in ("Inconclusive", "Confirmed")


def test_weather_is_labelled_modelled_without_a_weather_file(feed):
    assert feed["weather_source"] == "modelled"


def test_the_same_day_has_the_same_weather_in_history_and_forecast():
    prof = S.VALLEY_GROWERS
    a = prof.heat.daily_max("ranch-a", pd.date_range("2026-08-01", "2026-08-20"), prof.seed)
    b = prof.heat.daily_max("ranch-a", pd.date_range("2026-08-15", "2026-08-25"), prof.seed)
    assert a[-6:] == pytest.approx(b[:6])
