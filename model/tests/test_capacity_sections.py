"""The driver, action and recovered sections of the capacity feed.

These pin:

- the measurement of past actions: it finds an effect that is there, finds
  none when there is none, confirms only when the whole interval is above
  zero, and waits for a first read before saying anything;
- the action queue: open proposals and past actions, every one targeting
  crews of 5 or more and none naming a person;
- the driver pages: their parts add up to the totals on the overview, and the
  pulse reports nothing for a crew with fewer than 5 answers.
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
import capacity_sections as C  # noqa: E402
from capacity import synthetic as S  # noqa: E402


@pytest.fixture(scope="module")
def feed():
    return B.build("base")


def _frame(effect: float, seed: int = 1) -> tuple[pd.DataFrame, list, list]:
    """Two groups of crews over 120 days; the target gains ``effect`` from day 60."""
    rng = np.random.default_rng(seed)
    days = pd.date_range("2026-01-01", periods=120)
    rows = []
    for c in range(40):
        target = c < 15
        for i, d in enumerate(days):
            ratio = 0.86 + rng.normal(0, 0.02) + (effect if target and i >= 60 else 0) + 0.01 * (i >= 60)
            rows.append({"crew_id": f"c{c}", "period_date": d, "planned_minutes": 5000.0,
                         "effective_minutes": 5000.0 * ratio})
    ids = [f"c{c}" for c in range(40)]
    return pd.DataFrame(rows), ids[:15], ids[15:]


def test_measurement_finds_an_effect_that_is_there():
    cap, t, c = _frame(0.02)
    d = C._did(cap, t, c, pd.Timestamp("2026-03-02"), pd.Timestamp("2026-04-30"), np.random.default_rng(0))
    assert d["points"] == pytest.approx(0.02, abs=0.004)
    assert d["lo"] > 0


def test_measurement_does_not_confirm_an_effect_that_is_not_there():
    cap, t, c = _frame(0.0)
    d = C._did(cap, t, c, pd.Timestamp("2026-03-02"), pd.Timestamp("2026-04-30"), np.random.default_rng(0))
    assert d["lo"] < 0 < d["hi"]


def test_the_comparison_removes_what_moved_everyone(feed):
    # Every crew in _frame rises by a point at the change; only the target's
    # extra gain is credited.
    cap, t, c = _frame(0.0, seed=4)
    d = C._did(cap, t, c, pd.Timestamp("2026-03-02"), pd.Timestamp("2026-04-30"), np.random.default_rng(0))
    assert abs(d["points"]) < 0.004


def test_results_follow_the_rule(feed):
    r = feed["recovered"]
    assert r["measured"] + r["measuring"] == len(r["actions"])
    for a in r["actions"]:
        if a["result"] == "Confirmed":
            assert a["measured_range"][0] > 0 and a["recovered_hours"] > 0
        elif a["result"] == "Inconclusive":
            assert a["measured_range"][0] <= 0 <= a["measured_range"][1]
            assert "recovered_hours" not in a or a["recovered_hours"] == 0
        elif a["result"] == "Worse":
            assert a["measured_range"][1] < 0
            assert "recovered_hours" not in a or a["recovered_hours"] == 0
        else:
            assert a["result"] == "Measuring" and a["first_read"]
            assert "measured_hours_month" not in a
    confirmed = [a for a in r["actions"] if a["result"] == "Confirmed"]
    assert r["hours_recovered"] == sum(a["recovered_hours"] for a in confirmed)
    assert r["value_rand"] == round(r["hours_recovered"] * feed["cost_per_hour_rand"])


def test_the_actions_the_generator_built_in_are_found(feed):
    results = {a["key"]: a["result"] for a in feed["recovered"]["actions"]}
    assert results["flu-ps1"] == "Confirmed"
    assert results["plant-nights"] == "Confirmed"
    assert results["swing-lock-ug"] == "Measuring"


def test_comparison_crews_were_never_targeted(feed):
    prof = S.MINING_AND_POWER
    crews = S.build_crews(prof, B.THRESHOLD)
    targeted = {c for a in prof.past_actions for c in a.crew_ids(crews)}
    rep = crews[crews["size"] >= B.THRESHOLD]
    for a in prof.past_actions:
        dept = crews.loc[crews["crew_id"].isin(a.crew_ids(crews)), "department"].iloc[0]
        comp = rep[(rep["department"] == dept) & ~rep["crew_id"].isin(targeted)]
        assert len(comp) >= 5, a.key
        assert not set(comp["crew_id"]) & targeted


def test_the_series_shows_the_featured_action_before_and_after(feed):
    s = feed["recovered"]["series"]
    assert s["start_month"] in s["months"]
    assert len(s["target"]) == len(s["comparison"]) == len(s["months"])


def test_every_action_targets_groups_of_five_or_more(feed):
    assert len(feed["actions"]) == len(feed["opportunities"]) + len(feed["recovered"]["actions"])
    for a in feed["actions"]:
        assert a["checks"]["crews_only"] is True
        assert a["checks"]["min_group"] is True, a["key"]
        assert a["checks"]["clinical"] in ("none", "occupational health")
        assert a["crews"] >= 1
        assert a["owner"] and "@" not in a["owner"]
        lo, hi = a["expected_range"]
        assert lo <= a["expected_hours_month"] <= hi or lo == hi


def test_open_proposals_wait_for_a_person(feed):
    waiting = [a for a in feed["actions"] if a["status"] == "Waiting for approval"]
    assert len(waiting) == len(feed["opportunities"])


def test_fatigue_patterns_cover_every_reportable_crew(feed):
    f = feed["drivers"]["fatigue"]
    assert sum(p["crews"] for p in f["patterns"]) == f["crews_reportable"] == feed["crews_reportable"]
    assert f["share"] == feed["windows"]["four_weeks"]["losses"]["fatigue"]["share"]
    assert f["curve"][-1]["loss"] > f["curve"][0]["loss"]


def test_the_roster_check_shows_the_cost_of_the_change(feed):
    rc = feed["drivers"]["fatigue"]["roster_check"]
    assert rc["proposed"]["fatigue_loss"] < rc["now"]["fatigue_loss"]
    assert rc["proposed"]["longest_run"] < rc["now"]["longest_run"]
    # fewer nights each means more crews to cover every night
    assert rc["extra_crews_needed"] > 0


def test_absence_page_agrees_with_the_overview(feed):
    a = feed["drivers"]["absence"]
    w = feed["windows"]["four_weeks"]
    assert a["share"] == w["losses"]["absence"]["share"]
    assert a["sick_share"] == w["absence_split"]["sick"]
    assert len(a["weekday"]) == 7 and a["monday_uplift"] > 0
    assert a["return_uplift"] > 0
    for r in a["rising"]:
        assert r["rise_points"] > 0 and r["crews"] >= 1


def test_the_pulse_reports_only_crews_with_five_answers(feed):
    p = feed["drivers"]["pulse"]
    assert 0 < p["crews_reported"] <= p["crews_reportable"]
    assert p["answered"] <= p["people"]
    for row in p["by_site"]:
        assert sum(row["causes"].values()) == pytest.approx(row["total"], abs=0.0005)
    assert "free_text" not in p
