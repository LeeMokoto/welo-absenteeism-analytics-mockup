"""Synthetic crew-day history and forecasts for a demo tenant.

The demo needs crew-day data that a real deployment would get from its roster,
time and attendance, and output systems. This generates it for one tenant
profile, with the effects written down, so the capacity feed can report how
close the method gets to effects it knows.

What ties it to the rest of the model:

- Absence rates and mean fatigue by department come from the absence model's
  own feed (``dashboard_feed.json``), so the capacity screens and the absence
  screens describe the same workforce.
- Roster fatigue uses ``welo_pipeline.roster.fatigue_contribution``, the same
  function the absence model's features use, so a short rest adds the same
  fatigue here as it does there.

Everything is at crew level. A crew is a group of people who work the same
roster; no record here is a person, and nothing is generated per person.

One function does the drawing (``simulate``). History is one draw; a forecast
is many draws over future days, with an optional scenario applied, which is how
the "with open actions" forecast and each action's recoverable hours are worked
out: the same model, run with and without the change.

The effect sizes are directional, like every synthetic knob in this repo. They
say a long night run costs some capacity, not how much it costs in any real
workforce. Real crew-day data replaces all of this.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from welo_pipeline import roster

ROOT = Path(__file__).resolve().parents[1]

# South African public holidays across the history and forecast windows. A
# holiday that falls on a Sunday is observed on the Monday.
SA_PUBLIC_HOLIDAYS = {
    "2026-01-01", "2026-03-21", "2026-04-03", "2026-04-06", "2026-04-27", "2026-05-01",
    "2026-06-16", "2026-08-10", "2026-09-24", "2026-12-16", "2026-12-25",
    "2026-12-26", "2027-01-01", "2027-03-22",
}

# Absence by weekday, Monday first. Normalised to average 1 over a working week.
_DOW = np.array([1.22, 0.98, 0.94, 0.94, 1.04, 0.96, 0.92])
DOW_ABSENCE = _DOW / _DOW[:5].mean()
# The first working day after a holiday, or after the festive break.
RETURN_FACTOR = 1.35
# On a public holiday, continuous-operations crews run on a reduced roster.
HOLIDAY_ROSTER = 0.6

# True effects. The calibration in build_capacity_feeds estimates the first one
# back from output; the feed reports both, so the method is checked.
TRUE_FATIGUE_LOSS_PER_POINT = 0.0016   # share of available time per point above the reference
FATIGUE_REFERENCE = 50.0
FATIGUE_LOSS_CAP = 0.25
ABSENCE_PER_FATIGUE_POINT = 0.012      # relative rise in absence per point above the department mean
NIGHT_RUN_POINTS = 3.0                 # fatigue points per consecutive night beyond the sixth
DAY_RUN_POINTS = 0.8                   # per consecutive day shift beyond the fourth
DAILY_FATIGUE_SD = 3.0                 # day-to-day variation: sleep, travel, the shift itself
SICK_SHARE = 0.71                      # share of unplanned absence that is sick leave


@dataclass
class Pattern:
    """A roster pattern: which days are worked, and how hard they are."""

    label: str
    cycle: list            # 1 = on, 0 = off, repeating
    weekday_bound: bool    # cycle aligned to the calendar week (Mon first)
    night: bool
    short_rests_28d: float
    short_notice_28d: float
    split_28d: float = 0.4

    def on(self, day_index: np.ndarray, weekday: np.ndarray, offset: int) -> np.ndarray:
        c = np.asarray(self.cycle)
        idx = weekday if self.weekday_bound else (day_index + offset) % len(c)
        return c[idx % len(c)].astype(bool)

    def run_length(self, day_index: np.ndarray, weekday: np.ndarray, offset: int) -> np.ndarray:
        """How many shifts in a row this one is, counting itself (0 when off)."""
        c = np.asarray(self.cycle)
        n = len(c)
        pos = weekday if self.weekday_bound else (day_index + offset) % n
        runs = np.zeros(n, dtype=int)
        # walk twice round the cycle so a run that wraps is counted in full
        count = 0
        for i in range(2 * n):
            count = count + 1 if c[i % n] else 0
            runs[i % n] = count
        return np.where(c[pos % n] == 1, runs[pos % n], 0)


PATTERNS = {
    "day5": Pattern("Day shift", [1, 1, 1, 1, 1, 0, 0], True, False, 0.8, 0.6),
    "day6": Pattern("Day shift", [1, 1, 1, 1, 1, 1, 0], True, False, 1.2, 0.8),
    "cont4": Pattern("Day shift", [1, 1, 1, 1, 0, 0, 0, 0], False, False, 1.0, 0.6),
    "night4": Pattern("Night shift", [1, 1, 1, 1, 0, 0, 0, 0], False, True, 1.4, 0.8),
    "night7": Pattern("Night shift", [1] * 7 + [0] * 7, False, True, 1.8, 0.8),
    "night10": Pattern("Night shift", [1] * 10 + [0] * 4, False, True, 3.0, 1.0),
    "night11": Pattern("Night shift", [1] * 11 + [0] * 3, False, True, 4.0, 1.2),
    "swing": Pattern("Swing shift", [1, 1, 1, 0, 1, 1, 1, 0], False, False, 2.2, 3.0, 1.2),
}


@dataclass
class Site:
    key: str
    name: str
    department: str        # the absence model department it draws its rates from
    crews: int
    output_unit: str
    patterns: dict         # pattern key -> share of the site's crews
    shift_minutes: int = 540
    size: tuple = (8, 15)  # crew size range, inclusive
    output_per_minute: float = 1.0
    disruption_rate: float = 0.05   # chance of a stoppage on a crew-day
    curtailment_days_per_month: float = 0.0
    presenteeism: float = 0.015     # mean at-work impairment, 0 to 1
    units: tuple = ()               # named units within the site, if any


@dataclass
class PastAction:
    """An action already taken, built into the history so it can be measured.

    The crews' roster and rates today are the state after the action. Before
    ``start`` they were in the before-state: an older roster pattern, or extra
    fatigue points. After it, absence or at-work impairment may be scaled.
    Leaving an action out of a run (``exclude`` in ``simulate``) means it never
    happened: the before-state holds throughout. That is how an action's
    expected effect is priced, and why it is the counterfactual the
    measurement in build_capacity_feeds estimates.
    """

    key: str
    title: str
    driver: str
    site: str
    start: str                       # ISO date
    patterns: tuple = ()             # which of the site's crews: by pattern; empty means all
    change: str = ""                 # what changed, in a sentence
    owner: str = "Site manager"      # a role, never a person
    pattern_before: str | None = None
    fatigue_points_before: float = 0.0
    absence_scale: float = 1.0
    impairment_scale: float = 1.0

    def crew_ids(self, crews: pd.DataFrame) -> list:
        m = crews["site"] == self.site
        if self.patterns:
            m &= crews["pattern"].isin(self.patterns)
        return crews.loc[m, "crew_id"].tolist()


@dataclass
class TenantProfile:
    key: str
    name: str
    sites: list
    cost_per_hour_rand: float
    target_ratio: float
    # the share of rostered time the output plan assumes becomes output
    output_plan_ratio: float = 0.93
    # what the illness wave is, in the words a site manager would use
    wave_reason: str = "Illness"
    # what the operational losses are, for the overview's disruption line
    disruption_note: str = "Stoppages and waiting"
    fatigue_note: str = "Short rests and long runs"
    # crews forced to a pattern, by site key: the cases the demo is built to show
    forced: dict = field(default_factory=dict)
    # crews sized below the suppression threshold, by site key
    small_crews: dict = field(default_factory=dict)
    # an illness wave: site key, unit, weeks it has been rising, peak factor
    wave: dict | None = None
    # crews with high at-work impairment, by site key: (count, impairment)
    impaired: dict = field(default_factory=dict)
    pulse_response_rate: float = 0.64
    # what the pulse says impairment comes from, by site: cause -> share
    pulse_causes: dict = field(default_factory=dict)
    # share who worked while unwell at least twice in 4 weeks, by site
    worked_unwell: dict = field(default_factory=dict)
    past_actions: list = field(default_factory=list)
    seed: int = 41


MINING_AND_POWER = TenantProfile(
    key="base",
    name="Demo Mining & Power Group",
    cost_per_hour_rand=380.0,
    target_ratio=0.88,
    sites=[
        Site("mine-a-ug", "Mine A · Underground", "Production operations", 42, "tonnes",
             {"day6": 0.45, "night10": 0.35, "swing": 0.20}, size=(9, 16),
             disruption_rate=0.10, presenteeism=0.020),
        Site("ps-2", "Power Station 2", "Plant and processing", 29, "energy availability",
             {"cont4": 0.5, "night4": 0.5}, size=(8, 13), disruption_rate=0.07,
             curtailment_days_per_month=1.5, presenteeism=0.016,
             units=("Boiler", "Turbine", "Coal handling")),
        Site("mine-b-oc", "Mine B · Opencast", "Production operations", 27, "tonnes",
             {"day6": 0.6, "night7": 0.4}, size=(9, 15), disruption_rate=0.09, presenteeism=0.014),
        Site("ps-1", "Power Station 1", "Plant and processing", 31, "energy availability",
             {"cont4": 0.5, "night4": 0.5}, size=(8, 13), disruption_rate=0.06,
             curtailment_days_per_month=1.0, presenteeism=0.015,
             units=("Boiler", "Turbine", "Coal handling")),
        Site("mine-a-pp", "Mine A · Processing plant", "Plant and processing", 18, "tonnes",
             {"cont4": 0.5, "night4": 0.5}, size=(8, 13), disruption_rate=0.07, presenteeism=0.013),
        Site("eng", "Engineering and maintenance", "Engineering and maintenance", 22, "work orders",
             {"day5": 0.8, "swing": 0.2}, size=(7, 12), disruption_rate=0.05, presenteeism=0.012),
    ],
    forced={"mine-a-ug": {"C": "night11", "D": "night11", "F": "swing"}},
    small_crews={"mine-a-ug": 1, "eng": 1},
    wave={"site": "ps-2", "unit": "Boiler", "weeks": 3, "peak": 1.9},
    wave_reason="Respiratory illness",
    disruption_note="Breakdowns, load curtailment, waiting",
    fatigue_note="Short rests and long night runs",
    impaired={"mine-a-ug": (4, 0.045)},
    pulse_causes={
        "mine-a-ug": {"Sleep": 0.34, "Back, neck": 0.36, "Colds, flu": 0.14, "Stress": 0.16},
        "mine-b-oc": {"Sleep": 0.26, "Back, neck": 0.38, "Colds, flu": 0.18, "Stress": 0.18},
        "ps-2": {"Sleep": 0.24, "Back, neck": 0.22, "Colds, flu": 0.32, "Stress": 0.22},
        "ps-1": {"Sleep": 0.26, "Back, neck": 0.24, "Colds, flu": 0.24, "Stress": 0.26},
        "mine-a-pp": {"Sleep": 0.28, "Back, neck": 0.30, "Colds, flu": 0.20, "Stress": 0.22},
        "eng": {"Sleep": 0.22, "Back, neck": 0.30, "Colds, flu": 0.20, "Stress": 0.28},
    },
    worked_unwell={"mine-a-ug": 0.41, "mine-b-oc": 0.36, "ps-2": 0.38, "ps-1": 0.33,
                   "mine-a-pp": 0.34, "eng": 0.29},
    past_actions=[
        PastAction("flu-ps1", "Flu vaccination drive, Power Station 1", "absence", "ps-1", "2026-05-04",
                   change="On-site flu vaccination for every crew before winter",
                   owner="Occupational health", absence_scale=0.86),
        PastAction("standby-eng", "Standby rota capped at 1 week in 3, engineering", "fatigue", "eng",
                   "2026-09-07", patterns=("swing",),
                   change="No crew on standby more than one week in three", owner="Engineering manager",
                   fatigue_points_before=9.0),
        PastAction("plant-nights", "Plant crews moved off 10-night runs", "fatigue", "mine-a-pp", "2026-10-05",
                   patterns=("night4",), change="Night crews moved from 10 on, 4 off to 4 on, 4 off",
                   owner="Plant manager", pattern_before="night10"),
        PastAction("back-clinic-oc", "Pre-shift stretch and back clinic, Mine B opencast", "presenteeism",
                   "mine-b-oc", "2026-11-02", change="A physiotherapist on site twice a week",
                   owner="Occupational health", impairment_scale=0.92),
        PastAction("swing-lock-ug", "Swing roster locked 48 hours ahead, Mine A underground", "fatigue",
                   "mine-a-ug", "2026-12-07", patterns=("swing",),
                   change="Swing shifts fixed 48 hours before they start", owner="Mine manager",
                   fatigue_points_before=3.0),
    ],
)

PROFILES = {"base": MINING_AND_POWER}

# How each pattern reads on a screen.
PATTERN_NAMES = {
    "day5": "Day, 5 on 2 off",
    "day6": "Day, 6 on 1 off",
    "cont4": "Day, 4 on 4 off",
    "night4": "Night, 4 on 4 off",
    "night7": "Night, 7 on 7 off",
    "night10": "Night, 10 on 4 off",
    "night11": "Night, 11 on 3 off",
    "swing": "Swing shift",
}

# Crew letters, without I and O, which read as numbers.
_LETTERS = [c for c in "ABCDEFGHJKLMNPQRSTUVWXYZ"]


def crew_name(i: int) -> str:
    if i < len(_LETTERS):
        return f"Crew {_LETTERS[i]}"
    return f"Crew {_LETTERS[i // len(_LETTERS) - 1]}{_LETTERS[i % len(_LETTERS)]}"


def department_rates(feed_path: Path | None = None) -> dict:
    """Absence per person-day and mean fatigue, by department, from the absence feed."""
    path = feed_path or ROOT / "data" / "outputs" / "dashboard_feed.json"
    feed = json.loads(Path(path).read_text())
    out = {}
    for c in feed["cohorts"]["cohort_department"]:
        out[c["label"]] = {
            "absence_rate": float(c["absent_days_per_head_annual"]) / 230.0,
            "mean_fatigue": float(c["mean_fatigue"]),
        }
    return out


def build_crews(profile: TenantProfile, threshold: int = 5) -> pd.DataFrame:
    """The tenant's crews: site, unit, pattern, size and roster offset."""
    rng = np.random.default_rng(profile.seed)
    rows = []
    for site in profile.sites:
        keys = list(site.patterns)
        counts = np.floor(np.array([site.patterns[k] for k in keys]) * site.crews).astype(int)
        counts[0] += site.crews - counts.sum()
        assigned = [k for k, n in zip(keys, counts, strict=True) for _ in range(n)]
        rng.shuffle(assigned)
        forced = profile.forced.get(site.key, {})
        small = profile.small_crews.get(site.key, 0)
        for i in range(site.crews):
            name = crew_name(i)
            pattern = forced.get(name.split()[-1], assigned[i])
            size = int(rng.integers(site.size[0], site.size[1] + 1))
            # the last crews of a site are the small ones, so the forced cases keep their size
            if i >= site.crews - small:
                size = int(rng.integers(2, threshold))
            rows.append({
                "crew_id": f"{site.key}:{name}",
                "crew": name,
                "site": site.key,
                "site_name": site.name,
                "department": site.department,
                "unit": site.units[i % len(site.units)] if site.units else None,
                "pattern": pattern,
                "pattern_label": PATTERNS[pattern].label,
                "size": size,
                "offset": int(rng.integers(0, 14)),
            })
    return pd.DataFrame(rows)


@dataclass
class Scenario:
    """Changes applied from a date: the open actions, as the forecast models them."""

    start: date | None = None
    pattern_swap: dict = field(default_factory=dict)       # crew_id -> new pattern key
    wave_relief: float = 0.0                               # share of the illness wave removed
    impairment_scale: dict = field(default_factory=dict)   # crew_id -> multiplier

    def active(self, days: pd.DatetimeIndex) -> np.ndarray:
        if self.start is None:
            return np.zeros(len(days), dtype=bool)
        return np.asarray(days >= pd.Timestamp(self.start))


def _is_holiday(d) -> bool:
    return d.strftime("%Y-%m-%d") in SA_PUBLIC_HOLIDAYS


def _returns(days: pd.DatetimeIndex) -> np.ndarray:
    """A working weekday whose run of days off just before it included a public holiday."""
    out = np.zeros(len(days), dtype=bool)
    for i, d in enumerate(days):
        if d.weekday() >= 5 or _is_holiday(d):
            continue
        prev = d - timedelta(days=1)
        while prev.weekday() >= 5 or _is_holiday(prev):
            if _is_holiday(prev):
                out[i] = True
                break
            prev -= timedelta(days=1)
    return out


def _wave_factor(profile: TenantProfile, crews: pd.DataFrame, days: pd.DatetimeIndex, as_of: date) -> np.ndarray:
    """Illness wave multiplier, crews x days. Rises linearly to its peak at as_of and holds."""
    out = np.ones((len(crews), len(days)))
    w = profile.wave
    if not w:
        return out
    hit = ((crews["site"] == w["site"]) & (crews["unit"] == w["unit"])).to_numpy()
    end = pd.Timestamp(as_of)
    start = end - pd.Timedelta(weeks=w["weeks"])
    t = np.clip(np.asarray((days - start) / (end - start), dtype=float), 0, 1)
    out[hit, :] = 1 + (w["peak"] - 1) * t[None, :]
    return out


def _impairment(profile: TenantProfile, crews: pd.DataFrame, days: pd.DatetimeIndex) -> tuple[np.ndarray, dict]:
    """At-work impairment from the monthly pulse, crews x days. NaN where a crew's pulse
    had fewer than 5 responses, which the capacity accounting treats as unmeasured."""
    rng = np.random.default_rng(profile.seed + 3)
    sites = {s.key: s for s in profile.sites}
    base = np.array([sites[s].presenteeism for s in crews["site"]])
    crew_level = base * rng.lognormal(0, 0.25, len(crews))
    for site_key, (count, level) in profile.impaired.items():
        idx = np.flatnonzero((crews["site"] == site_key).to_numpy())[-count - 3:-3]
        crew_level[idx] = level
    months = pd.PeriodIndex(days, freq="M")
    uniq = months.unique()
    # Each month's pulse is drawn from its own stream, so a forecast that
    # covers only December sees the same December pulse as the history does.
    month_rng = {m: np.random.default_rng([profile.seed, 3, m.ordinal]) for m in uniq}
    month_drift = {m: month_rng[m].normal(0, 0.12, len(crews)) for m in uniq}
    responses = {m: month_rng[m].binomial(crews["size"].to_numpy(), profile.pulse_response_rate) for m in uniq}
    out = np.empty((len(crews), len(days)))
    for j, m in enumerate(months):
        v = crew_level * (1 + month_drift[m])
        out[:, j] = np.where(responses[m] >= 5, np.clip(v, 0, 0.2), np.nan)
    sizes = crews["size"].to_numpy()
    response_rate = {str(m): round(float(responses[m].sum() / sizes.sum()), 3) for m in uniq}
    return out, response_rate


def simulate(
    profile: TenantProfile,
    crews: pd.DataFrame,
    days: pd.DatetimeIndex,
    as_of: date,
    rates: dict,
    rng: np.random.Generator,
    scenario: Scenario | None = None,
    draws: int = 1,
    exclude: frozenset = frozenset(),
) -> dict:
    """Draw crew-days. Returns arrays shaped (draws, crews, days) plus the
    deterministic inputs, so a forecast can take many draws at once."""
    sc = scenario or Scenario()
    n_c, n_d = len(crews), len(days)
    day_index = np.asarray((days - pd.Timestamp("2026-01-05")).days)  # a Monday
    weekday = np.asarray(days.weekday)
    holiday = np.array([_is_holiday(d) for d in days])
    returning = _returns(days)
    active = sc.active(days)
    sites = {s.key: s for s in profile.sites}

    on = np.zeros((n_c, n_d), dtype=bool)
    run = np.zeros((n_c, n_d))
    short_rest = np.zeros((n_c, n_d))
    notice = np.zeros((n_c, n_d))
    split = np.zeros((n_c, n_d))
    late = np.zeros((n_c, n_d))
    # Past actions: before-state on days before each one started (or always,
    # for an action left out of this run), after-state from its start.
    ids = crews["crew_id"].to_numpy()
    base_keys = np.empty((n_c, n_d), dtype=object)
    base_keys[:] = crews["pattern"].to_numpy()[:, None]
    fatigue_before = np.zeros((n_c, n_d))
    absence_after = np.ones((n_c, n_d))
    impairment_after = np.ones((n_c, n_d))
    for a in profile.past_actions:
        rows = np.isin(ids, a.crew_ids(crews))
        after = np.zeros(n_d, dtype=bool) if a.key in exclude else np.asarray(days >= pd.Timestamp(a.start))
        before = ~after
        if a.pattern_before:
            base_keys[np.ix_(rows, before)] = a.pattern_before
        fatigue_before[np.ix_(rows, before)] += a.fatigue_points_before
        absence_after[np.ix_(rows, after)] *= a.absence_scale
        impairment_after[np.ix_(rows, after)] *= a.impairment_scale

    for i, c in enumerate(crews.itertuples()):
        keys = base_keys[i].copy()
        if c.crew_id in sc.pattern_swap:
            keys[active] = sc.pattern_swap[c.crew_id]
        for key in set(keys):
            mask = keys == key
            p = PATTERNS[key]
            o = p.on(day_index, weekday, c.offset)
            r = p.run_length(day_index, weekday, c.offset)
            # weekday-bound day rosters do not work public holidays
            if p.weekday_bound:
                o = o & ~holiday
            on[i, mask] = o[mask]
            run[i, mask] = r[mask]
            short_rest[i, mask] = p.short_rests_28d
            notice[i, mask] = p.short_notice_28d
            split[i, mask] = p.split_28d
            late[i, mask] = 0.85 if p.night else 0.10

    dept = crews["department"].map(lambda d: rates[d]).tolist()
    base_rate = np.array([d["absence_rate"] for d in dept])[:, None]
    dept_fatigue = np.array([d["mean_fatigue"] for d in dept])[:, None]
    night = np.array([PATTERNS[p].night for p in crews["pattern"]])[:, None]

    roster_points = roster.fatigue_contribution(short_rest, late, split, notice)
    run_points = np.where(late > 0.5, np.clip(run - 6, 0, None) * NIGHT_RUN_POINTS,
                          np.clip(run - 4, 0, None) * DAY_RUN_POINTS)
    # Day-to-day variation, from its own stream so it is the same in every
    # draw: it is part of the measured score, not of the uncertainty.
    daily = np.random.default_rng([profile.seed, 5]).normal(0, DAILY_FATIGUE_SD, (n_c, n_d))
    # a crew's fatigue sits at its department's mean, moved by its roster
    fatigue = np.clip(dept_fatigue + roster_points + run_points + daily + fatigue_before, 0, 100)

    size = crews["size"].to_numpy()[:, None].astype(float)
    scheduled = np.where(on, size, 0.0)
    scheduled = np.where(on & holiday[None, :] & ~night, np.round(size * HOLIDAY_ROSTER), scheduled)

    wave = _wave_factor(profile, crews, days, as_of)
    if sc.wave_relief:
        wave = np.where(active[None, :], 1 + (wave - 1) * (1 - sc.wave_relief), wave)
    p_abs = (
        base_rate
        * DOW_ABSENCE[weekday][None, :]
        * np.where(returning, RETURN_FACTOR, 1.0)[None, :]
        * (1 + ABSENCE_PER_FATIGUE_POINT * (fatigue - dept_fatigue))
        * wave
        * absence_after
    )
    p_abs = np.clip(p_abs, 0, 0.6)

    impairment, pulse_response = _impairment(profile, crews, days)
    impairment = impairment * impairment_after
    for crew_id, k in sc.impairment_scale.items():
        i = int(np.flatnonzero(crews["crew_id"].to_numpy() == crew_id)[0])
        impairment[i, active] = impairment[i, active] * k

    shift = np.array([sites[s].shift_minutes for s in crews["site"]], dtype=float)[:, None]
    dis_rate = np.array([sites[s].disruption_rate for s in crews["site"]])[:, None]
    rate = np.array([sites[s].output_per_minute for s in crews["site"]])[:, None]

    shape = (draws, n_c, n_d)
    absent = rng.binomial(np.broadcast_to(scheduled.astype(int), shape), np.broadcast_to(p_abs, shape))
    present = scheduled[None] - absent
    # half of absent shifts are covered with overtime by the people present
    overtime = np.round(absent * shift[None] * 0.5)
    stoppage = rng.random(shape) < dis_rate[None]
    # curtailment hits a whole site on the same day
    site_codes, site_keys = pd.factorize(crews["site"])
    site_p = np.array([sites[k].curtailment_days_per_month / 30.0 for k in site_keys])
    site_curtail = rng.random((draws, len(site_keys), n_d)) < site_p[None, :, None]
    curtailed = site_curtail[:, site_codes, :]
    available = present * shift[None] + overtime
    disruption = available * (stoppage * rng.uniform(0.08, 0.35, shape) + curtailed * 0.15)

    fatigue_share = np.clip((fatigue - FATIGUE_REFERENCE) * TRUE_FATIGUE_LOSS_PER_POINT, 0, FATIGUE_LOSS_CAP)
    remaining = available * (1 - fatigue_share[None])
    remaining = remaining * (1 - np.nan_to_num(impairment)[None])
    effective_true = np.clip(remaining - disruption, 0, None)
    noise = rng.lognormal(0, 0.03, shape)
    output = effective_true * rate[None] * noise
    target = scheduled[None] * shift[None] * profile.output_plan_ratio * rate[None]

    return {
        "on": on, "scheduled": scheduled, "absent": absent, "present": present,
        "overtime": overtime, "fatigue": fatigue, "impairment": impairment,
        "disruption": disruption, "output": output, "target": target,
        "p_abs": p_abs, "shift": shift, "run": run, "short_rest": short_rest,
        "notice": notice, "holiday": holiday, "returning": returning,
        "pulse_response": pulse_response, "wave": wave,
    }


def crew_days(profile: TenantProfile, crews: pd.DataFrame, days: pd.DatetimeIndex,
              sim: dict, as_of: date, draw: int = 0) -> pd.DataFrame:
    """One draw as a canonical crew-day frame, rostered days only."""
    n_c, n_d = len(crews), len(days)
    ci, di = np.meshgrid(np.arange(n_c), np.arange(n_d), indexing="ij")
    ci, di = ci.ravel(), di.ravel()
    keep = sim["on"].ravel() & (sim["scheduled"].ravel() > 0)
    ci, di = ci[keep], di[keep]
    sick = np.random.default_rng(profile.seed + 9).binomial(sim["absent"][draw][ci, di].astype(int), SICK_SHARE)
    df = pd.DataFrame({
        "period_date": days[di],
        "data_as_of": pd.Timestamp(as_of),
        "site": crews["site"].to_numpy()[ci],
        "department": crews["department"].to_numpy()[ci],
        "crew_id": crews["crew_id"].to_numpy()[ci],
        "scheduled_headcount": sim["scheduled"][ci, di],
        "present_headcount": sim["present"][draw][ci, di],
        "shift_minutes": sim["shift"][ci, 0],
        "overtime_minutes": sim["overtime"][draw][ci, di],
        "fatigue_score": sim["fatigue"][ci, di].round(1),
        "wbgt_max_c": np.nan,
        "presenteeism_impairment": sim["impairment"][ci, di],
        "disruption_minutes": sim["disruption"][draw][ci, di].round(1),
        "style_changes": np.nan,
        "output_actual": sim["output"][draw][ci, di].round(2),
        "output_target": sim["target"][0][ci, di].round(2),
        "source_dataset": f"synthetic_{profile.key}",
        "sick_absent": sick,
        "run_length": sim["run"][ci, di],
    })
    return df
