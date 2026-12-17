"""The Service operations tenant: workload strain for office teams.

These pin:

- planned overtime and backlog Saturdays setting the strain score, from
  schedules and overtime records only;
- backlog weeks agreeing between the history and a forecast;
- the strain page: loss rising with overtime, functions adding up to the
  tenant, and the pattern check showing the change and its cost;
- every open action priced on paired draws, with its whole range above zero;
- team stories naming the schedule first;
- nothing in the feed that reads like activity monitoring or a person.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_capacity_feeds as B  # noqa: E402
from capacity import synthetic as S  # noqa: E402

PROFILE = S.SHARED_SERVICES


@pytest.fixture(scope="module")
def feed():
    return B.build("service")


@pytest.fixture(scope="module")
def sim():
    crews = S.build_crews(PROFILE, B.THRESHOLD)
    days = pd.date_range("2026-11-16", "2026-12-12")
    return crews, days, S.simulate(PROFILE, crews, days, PROFILE.as_of, S.department_rates(profile=PROFILE),
                                   np.random.default_rng(1))


def test_backlog_saturdays_are_worked_and_add_strain(sim):
    crews, days, s = sim
    claims = (crews["site"] == "claims").to_numpy()
    finance = (crews["site"] == "finance").to_numpy()
    saturdays = [pd.Timestamp(d) for d in ("2026-11-28", "2026-12-05", "2026-12-12")]
    cols = [int(np.flatnonzero(days == d)[0]) for d in saturdays]
    assert s["backlog_saturday"][np.ix_(claims, cols)].all()
    assert not s["backlog_saturday"][finance].any()
    # a backlog Saturday is a shorter shift for most of the team
    assert np.all(s["shift"][np.ix_(claims, cols)] == S.BACKLOG_SATURDAY_MIN)
    size = crews.loc[claims, "size"].to_numpy()
    assert np.all(s["scheduled"][np.ix_(claims, cols)] == np.round(size * S.BACKLOG_SATURDAY_SHARE)[:, None])
    # a backlog week's overtime raises the week's strain
    week = (days >= "2026-11-30") & (days <= "2026-12-04")
    before = (days >= "2026-11-16") & (days <= "2026-11-20")
    assert s["ot_week"][np.ix_(claims, week)].mean() > s["ot_week"][np.ix_(claims, before)].mean() + 5
    assert s["fatigue"][np.ix_(claims, week)].mean() > s["fatigue"][np.ix_(claims, before)].mean() + 10


def test_backlog_weeks_agree_between_history_and_forecast():
    site = next(x for x in PROFILE.sites if x.key == "claims")
    weeks = pd.date_range("2026-06-01", periods=20, freq="W-MON")
    first = [S.backlog_week(PROFILE, site, w) for w in weeks]
    assert first == [S.backlog_week(PROFILE, site, w) for w in weeks]
    assert S.backlog_week(PROFILE, site, pd.Timestamp("2026-12-14"))
    # none is drawn over Christmas
    assert not S.backlog_week(PROFILE, site, pd.Timestamp("2026-12-21"))


def test_other_tenants_have_no_office_overtime():
    for prof in (S.MINING_AND_POWER, S.FREIGHT_LINES):
        crews = S.build_crews(prof, B.THRESHOLD)
        days = pd.date_range("2026-11-23", "2026-12-06")
        s = S.simulate(prof, crews, days, prof.as_of, S.department_rates(profile=prof), np.random.default_rng(1))
        assert not s["ot_day"].any() and not s["ot_week"].any() and not s["backlog_saturday"].any()


def test_strain_rises_with_overtime(feed):
    curve = [c for c in feed["drivers"]["fatigue"]["curve"] if c["share"] is not None]
    assert curve[-1]["share"] > 2 * curve[0]["share"]
    assert sum(c["teams"] for c in feed["drivers"]["fatigue"]["curve"]) > 0


def test_functions_add_up_to_the_tenant(feed):
    f = feed["drivers"]["fatigue"]
    assert f["variant"] == "strain"
    reportable = S.build_crews(PROFILE, B.THRESHOLD).query("size >= 5")
    assert sum(r["people"] for r in f["by_function"]) == reportable["size"].sum()
    assert sum(r["teams"] for r in f["by_function"]) == len(reportable)
    assert f["share"] == feed["windows"]["four_weeks"]["losses"]["fatigue"]["share"]
    assert f["night_teams"] == {"over": 6, "total": 10, "free_run": 5}
    assert f["backlog_saturdays"] == {"function": "Claims processing", "count": 3}


def test_the_pattern_check_shows_the_change_and_its_cost(feed):
    pc = feed["drivers"]["fatigue"]["pattern_check"]
    assert pc["now"]["over_free_run"] > 0 and pc["proposed"]["over_free_run"] == 0
    assert pc["proposed"]["moved_strain_loss"] < pc["now"]["moved_strain_loss"]
    assert pc["relief_teams"] >= 1
    assert pc["recoverable_hours_month"] > 0


def test_every_action_is_priced_on_paired_draws(feed):
    keys = {o["key"] for o in feed["opportunities"]}
    assert keys == {"open-presenteeism-backlog", "open-strain-nights", "open-absence-floor"}
    for o in feed["opportunities"]:
        lo, hi = o["recoverable_range"]
        assert 0 < lo <= o["recoverable_hours_month"] <= hi, o["key"]


def test_with_actions_forecast_includes_every_action(feed):
    # the forecast with actions carries the backlog cap and the night rotation
    sites = feed["forecast"]["sites"]
    later = [i for i, d in enumerate(feed["forecast"]["days"]) if d["date"] >= feed["forecast"]["actions_from"]]
    for key in ("claims", "inbound-night"):
        planned = [sites[key]["planned"][i]["ratio"] for i in later if sites[key]["planned"][i]["ratio"]]
        acted = [sites[key]["with_actions"][i]["ratio"] for i in later if sites[key]["with_actions"][i]["ratio"]]
        assert np.mean(acted) > np.mean(planned), key


def test_team_stories_name_the_schedule_first(feed):
    stories = {(s["key"], c["name"]): c for s in feed["groups"]["sites"] for c in s["crews"] if not c["suppressed"]}
    nights = [c for (k, _), c in stories.items() if k == "inbound-night" and c["why"].startswith("7 nights")]
    assert len(nights) == 6
    assert all(c["action"] == "Move to a rotating 4-night pattern" for c in nights)
    assert any("backlog Saturdays" in c["why"] for (k, _), c in stories.items() if k == "claims")
    for c in stories.values():
        assert c["name"].startswith("Team ")


def test_no_monitoring_and_no_people(feed):
    text = json.dumps(feed).lower()
    for word in ("keystroke", "screen time", "email", "calendar", "employee_id", "person_id", "idle"):
        assert word not in text, word
    for site in feed["groups"]["sites"]:
        for c in site["crews"]:
            if c["suppressed"]:
                assert set(c) == {"name", "pattern", "suppressed"}


def test_the_pulse_is_reported_by_team(feed):
    p = feed["drivers"]["pulse"]
    assert p["level"] == "crew"
    assert p["causes"][0] == "Stress"
    assert p["response_rate"] > 0.6


def test_past_actions_are_measured_and_one_is_still_measuring(feed):
    results = {a["key"]: a["result"] for a in feed["recovered"]["actions"]}
    assert results["desk-onboarding"] == "Confirmed"
    assert results["breaks-collections"] == "Measuring"
    clinical = {a["key"]: a["checks"]["clinical"] for a in feed["actions"]}
    assert clinical["desk-onboarding"] == "the wellbeing service"


def test_cases_are_the_output_measure(feed):
    assert feed["output_label"] == "Cases vs plan"
    assert {s["output_unit"] for s in feed["windows"]["four_weeks"]["sites"]} == {
        "calls handled", "cases closed in service level"}
    assert feed["cost_per_hour_rand"] == 210.0
