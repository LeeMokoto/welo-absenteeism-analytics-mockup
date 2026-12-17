"""The Transport tenant: fatigue as hours of service.

These pin:

- duty length setting the shift, and adding fatigue past the tenth hour;
- a depot's own public holidays (US depots in a mixed tenant);
- sleep apnoea screening as a share only, and the screening drive lowering
  fatigue for the groups it covers;
- the hours-of-service page: risk climbing after hour 10, the depots adding
  up to the tenant, and the pairing check showing the change and its cost;
- the pulse reported by depot where route groups are too small for 5 answers;
- event rates per route group, never per driver.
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


@pytest.fixture(scope="module")
def feed():
    return B.build("transport")


@pytest.fixture(scope="module")
def sim():
    prof = S.FREIGHT_LINES
    crews = S.build_crews(prof, B.THRESHOLD)
    days = pd.date_range("2026-11-23", "2026-12-06")
    return prof, crews, days, S.simulate(prof, crews, days, prof.as_of, S.department_rates(profile=prof),
                                         np.random.default_rng(1))


def test_duty_length_sets_the_shift_and_adds_fatigue(sim):
    prof, crews, days, s = sim
    long = (crews["pattern"] == "long_haul").to_numpy()
    day = (crews["pattern"] == "day_route").to_numpy()
    assert np.all(s["shift"][long] == 13.5 * 60)
    assert np.all(s["shift"][day] == 9.5 * 60)
    # three and a half hours past the tenth, at HOUR_POINTS each
    assert s["fatigue"][long].mean() - s["fatigue"][day].mean() > 3.5 * S.HOUR_POINTS * 0.7


def test_a_us_depot_keeps_us_holidays(sim):
    prof, crews, days, s = sim
    thanksgiving = int(np.flatnonzero(days == pd.Timestamp("2026-11-26"))[0])
    dal_day = ((crews["site"] == "dal") & (crews["pattern"] == "day_route")).to_numpy()
    cpt = (crews["site"] == "cpt").to_numpy()
    assert not s["on"][dal_day, thanksgiving].any()
    assert s["on"][cpt, thanksgiving].any()


def test_screening_is_a_share_never_a_person(feed):
    f = feed["drivers"]["fatigue"]
    assert 0 < f["screened"] < 1
    for d in f["by_depot"]:
        assert set(d) == {"depot", "drivers", "duties_over_13h", "short_rests", "night_duty", "screened", "fatigue_loss"}
    text = json.dumps(feed).lower()
    for word in ("apnoea_result", "diagnos", "employee", "driver_id"):
        assert word not in text


def test_risk_climbs_after_the_tenth_hour(feed):
    curve = {c["hour"]: c["events"] for c in feed["drivers"]["fatigue"]["curve"]}
    assert curve[10] == curve[1]
    assert curve[14] > curve[12] > curve[10] * 1.2


def test_depots_add_up_to_the_tenant(feed):
    f = feed["drivers"]["fatigue"]
    assert sum(d["drivers"] for d in f["by_depot"]) == sum(
        c for c in S.build_crews(S.FREIGHT_LINES, B.THRESHOLD).query("size >= 5")["size"])
    assert f["share"] == feed["windows"]["four_weeks"]["losses"]["fatigue"]["share"]


def test_the_pairing_check_shows_the_change_and_its_cost(feed):
    pc = feed["drivers"]["fatigue"]["pairing_check"]
    assert pc["proposed"]["rests_week"] < pc["now"]["rests_week"]
    assert pc["proposed"]["events"] < pc["now"]["events"]
    assert pc["proposed"]["fatigue_loss"] < pc["now"]["fatigue_loss"]
    assert pc["relief_drivers"] > 0
    assert pc["recoverable_hours_month"] > 0


def test_actions_price_only_the_groups_they_change(feed):
    keys = {o["key"] for o in feed["opportunities"]}
    assert keys == {"open-fatigue-pairings", "open-fatigue-screening", "open-absence-monday"}
    for o in feed["opportunities"]:
        lo, hi = o["recoverable_range"]
        assert lo > 0, o["key"]


def test_the_pulse_is_reported_by_depot(feed):
    p = feed["drivers"]["pulse"]
    assert p["level"] == "site"
    assert p["sites_reported"] == p["sites"] == 5
    w = feed["windows"]["four_weeks"]
    assert w["losses"]["presenteeism"]["share"] > 0.008


def test_event_rates_are_per_route_group(feed):
    for site in feed["groups"]["sites"]:
        for c in site["crews"]:
            if not c["suppressed"]:
                assert c["events_per_1000km"] > 0
                assert c["name"].startswith("Route group")


def test_past_actions_include_a_confirmed_roster_result(feed):
    results = {a["key"]: a["result"] for a in feed["recovered"]["actions"]}
    assert results["rest-jhb"] == "Confirmed"
    assert results["stretch-dal"] == "Measuring"


def test_on_time_is_the_output_measure(feed):
    assert feed["output_label"] == "On time vs plan"
    assert {s["output_unit"] for s in feed["windows"]["four_weeks"]["sites"]} == {"on-time loads"}
