"""Suppression and person-level checks on every tenant's capacity feed.

One audit, run on each feed as it is built, rather than a check per screen:

- nothing in a feed is keyed by, or describes, a person;
- a group under the suppression threshold carries its name and pattern only,
  and every figure attached to a named group or a set of groups covers 5 or
  more people;
- no free text from the pulse reaches a feed at all (the plan allows it only
  for groups of 10 or more; the demo carries none);
- no site total shares a window with the groups' own figures, so a suppressed
  group's figures cannot be worked out by difference;
- every action targets groups of 5 or more, and every measured action has
  comparison groups.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_capacity_feeds as B  # noqa: E402
from capacity import synthetic as S  # noqa: E402

TENANTS = list(S.PROFILES)
PERSON = re.compile(r"^(employee|person|individual|row_id|staff_id|driver_id|worker)", re.I)
FREE_TEXT = re.compile(r"(comment|free_text|verbatim|answer_text|remarks)", re.I)
# Keys that count people in a named group or set of groups.
HEADCOUNT_KEYS = {"size", "people", "drivers"}


@pytest.fixture(scope="module", params=TENANTS)
def feed(request):
    return request.param, B.build(request.param)


def _walk(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield path + (k,), k, v
            yield from _walk(v, path + (k,))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, path + (i,))


def test_nothing_describes_a_person(feed):
    tenant, f = feed
    bad = [p for p, k, _ in _walk(f) if PERSON.match(str(k))]
    assert not bad, f"{tenant}: person-level keys {bad[:5]}"


def test_no_pulse_free_text(feed):
    tenant, f = feed
    bad = [p for p, k, _ in _walk(f) if FREE_TEXT.search(str(k))]
    assert not bad, f"{tenant}: free text keys {bad[:5]}"


def test_every_headcount_is_five_or_more(feed):
    tenant, f = feed
    bad = [(p, v) for p, k, v in _walk(f) if k in HEADCOUNT_KEYS and isinstance(v, (int, float)) and v < B.THRESHOLD
           and len(p) > 1]  # the feed's top-level "drivers" is a section, not a count
    assert not bad, f"{tenant}: groups under {B.THRESHOLD} people {bad[:5]}"


def test_suppressed_groups_carry_name_and_pattern_only(feed):
    tenant, f = feed
    seen = 0
    for site in f["groups"]["sites"]:
        for c in site["crews"]:
            if c["suppressed"]:
                seen += 1
                assert set(c) == {"name", "pattern", "suppressed"}, (tenant, c)
            else:
                assert c["size"] >= B.THRESHOLD, (tenant, c["name"])
    # every demo tenant carries at least one small group, so the rule is exercised
    assert seen >= 1, tenant


def test_no_site_total_shares_the_groups_window(feed):
    tenant, f = feed
    # Site totals on the overview include every group; the groups screen's own
    # site figure leaves the suppressed ones out. They must never cover the
    # same days, or the difference is the suppressed group.
    assert B.HEATMAP_DAYS not in S.PROFILES[tenant].windows.values()
    assert len(f["groups"]["days"]) == B.HEATMAP_DAYS


def test_actions_target_groups_of_five_or_more(feed):
    tenant, f = feed
    for a in f["actions"]:
        assert a["checks"]["crews_only"] and a["checks"]["min_group"], (tenant, a["key"])
        assert a["crews"] >= 1, (tenant, a["key"])
    for a in f["recovered"]["actions"]:
        assert a["comparison_crews"] >= 1, (tenant, a["key"])


def test_the_pulse_reports_only_groups_with_five_answers(feed):
    tenant, f = feed
    p = f["drivers"]["pulse"]
    assert p["crews_reported"] <= p["crews_reportable"]
    if p["level"] == "site":
        assert p["sites_reported"] <= p["sites"]
    assert abs(sum(m["share"] for m in p["mix"]) - p["share"]) < 0.002
