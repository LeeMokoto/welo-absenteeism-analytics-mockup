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
from scipy.stats import binom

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
HOUR_POINTS = 4.0                      # fatigue points per duty hour beyond the tenth
OSA_POINTS = 14.0                      # fatigue points for a wholly unscreened group (untreated sleep apnoea)
EVENT_BASE = 0.8                       # telematics events per 1,000 km at the fatigue reference
EVENT_PER_POINT = 0.035                # relative rise in events per fatigue point
# Workload strain (office teams): points per hour of overtime a person works in
# a week beyond the first, and a backlog week's extra hours.
OT_POINTS = 2.5
OT_FREE_H = 1.0
BACKLOG_WEEKDAY_H = 1.0                # extra hours a person works each weekday of a backlog week
BACKLOG_SATURDAY_MIN = 420             # a backlog Saturday: 7 hours
BACKLOG_SATURDAY_SHARE = 0.7           # share of a team that comes in on a backlog Saturday
MONTH_END_DAYS = 3                     # the last working weekdays of a month


def events_per_1000km(fatigue):
    """Harsh braking and lane departures per 1,000 km, from a group's fatigue
    score. Modelled: a real tenant's telematics replace it."""
    return EVENT_BASE * np.exp(EVENT_PER_POINT * (np.asarray(fatigue, dtype=float) - FATIGUE_REFERENCE))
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
    duty_hours: float | None = None      # length of the duty, where it sets the shift (driving)
    late: float | None = None            # share of duties finishing late; default from `night`
    monday_extra: float = 1.0            # extra absence on Mondays (a weekend long-haul return)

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
    # Driving duties: the duty length sets the shift.
    "day_route": Pattern("Day routes", [1, 1, 1, 1, 1, 0, 0], True, False, 1.0, 1.0, duty_hours=9.5),
    "city_day": Pattern("City routes", [1, 1, 1, 1, 1, 1, 0], True, False, 0.8, 1.0, duty_hours=8.5),
    "night_route": Pattern("Night routes", [1, 1, 1, 1, 1, 0, 0], True, True, 2.0, 1.0, duty_hours=10.0),
    "long_haul": Pattern("Long haul", [1, 1, 1, 1, 1, 0, 0], True, False, 3.0, 1.2, duty_hours=13.5,
                         late=0.35, monday_extra=1.35),
    "b2b_nights": Pattern("Back-to-back nights", [1, 1, 1, 1, 1, 1, 0], False, True, 9.0, 1.5, duty_hours=11.0),
    # Office teams: a contact centre's day, evening and night shifts, and the back office.
    "office_day": Pattern("Day shift", [1, 1, 1, 1, 1, 0, 0], True, False, 0.2, 0.3, 0.1),
    "office_evening": Pattern("Evening shift", [1, 1, 1, 1, 1, 0, 0], True, False, 0.6, 0.5, 0.2, late=0.4),
    "uk_nights7": Pattern("Night shift", [1] * 7 + [0] * 5, False, True, 2.6, 0.6, 0.1),
    "nights4_rot": Pattern("Night shift", [1] * 4 + [0] * 3, False, True, 0.8, 0.4, 0.1),
}


@dataclass
class HeatModel:
    """Outdoor heat for a tenant's ranches, as wet bulb globe temperature.

    Modelled, not observed: a seasonal daily maximum for a Central Valley
    harvest, a persistent day-to-day anomaly, the heat events the demo is
    built to show, and a diurnal cycle from a 05:00 minimum to a 15:00
    maximum. Each date's value is drawn from its own stream, so the history
    and the forecast agree on any day they share.

    A file of hourly WBGT per ranch (data/public/weather/<tenant>_wbgt.csv:
    date, hour, ranch, wbgt_c) replaces the model wherever it has a value.
    """

    true_per_degree: float = 0.025      # share of shift time lost per degree C above the threshold
    threshold_c: float = 26.67          # 80 F
    cap: float = 0.30
    peak_c: float = 28.4                # mean daily maximum at the height of summer
    seasonal_c: float = 5.0             # how far it falls by midwinter
    peak_doy: int = 205
    anomaly_sd: float = 1.6
    diurnal_c: float = 9.0
    ranch_offsets: dict = field(default_factory=dict)
    events: list = field(default_factory=list)          # (ISO peak date, half-width days, amplitude C)
    indoor_factor: float = 0.55
    indoor_base_c: float = 11.0
    standard_start_h: float = 6.0
    early_start_h: float = 5.0
    standard_hours: float = 8.5
    early_hours: float = 8.0
    absence_per_degree: float = 0.04    # relative rise in absence per degree of shift heat
    # heat loss multiplier by days worked this season: first 5, days 6 to 20, after
    acclimatization: tuple = (1.8, 1.25, 1.0)

    def daily_max(self, ranch: str, days: pd.DatetimeIndex, seed: int) -> np.ndarray:
        doy = np.asarray(days.dayofyear)
        clim = self.peak_c - self.seasonal_c * (1 - np.cos(2 * np.pi * (doy - self.peak_doy) / 365)) / 2
        anomaly = np.array([self._anomaly(ranch, d, seed) for d in days])
        bump = np.zeros(len(days))
        for peak, half, amp in self.events:
            dist = np.abs(np.asarray((days - pd.Timestamp(peak)).days, dtype=float))
            bump += amp * np.clip(1 - dist / (half + 1), 0, None)
        return clim + anomaly + bump + self.ranch_offsets.get(ranch, 0.0)

    def _anomaly(self, ranch: str, d: pd.Timestamp, seed: int) -> float:
        # A smooth anomaly, mostly regional: ranches a few kilometres apart
        # share their weather, with a small local part on top. Each is the
        # mean of the day's and the two before's draws.
        def smooth(key):
            vals = [np.random.default_rng([seed, 7, (d - pd.Timedelta(days=k)).toordinal(), key]).normal(0, 1)
                    for k in range(3)]
            return float(np.mean(vals) * np.sqrt(3) * 0.8)
        return self.anomaly_sd * (0.9 * smooth(0) + 0.3 * smooth(sum(map(ord, ranch))))

    def hourly(self, daily_max: np.ndarray) -> np.ndarray:
        """WBGT by hour (days x 24): minimum at 05:00, maximum at 15:00."""
        h = np.arange(24, dtype=float)
        rise = (h >= 5) & (h <= 15)
        shape = np.where(rise, 0.5 - 0.5 * np.cos(np.pi * (h - 5) / 10),
                         0.5 + 0.5 * np.cos(np.pi * ((h - 15) % 24) / 14))
        return (daily_max[:, None] - self.diurnal_c) + self.diurnal_c * shape[None, :]

    def shift_excess(self, hourly: np.ndarray, start_h: float, hours: float) -> np.ndarray:
        """Mean degrees above the threshold across a shift window, per day."""
        t = np.arange(start_h, start_h + hours, 0.25)
        lo = np.floor(t).astype(int) % 24
        hi = (lo + 1) % 24
        frac = t - np.floor(t)
        vals = hourly[:, lo] * (1 - frac) + hourly[:, hi] * frac
        return np.clip(vals - self.threshold_c, 0, None).mean(axis=1)

    def indoor(self, outdoor: np.ndarray) -> np.ndarray:
        return self.indoor_factor * outdoor + self.indoor_base_c

    def sensitivity(self, days_in_season: np.ndarray) -> np.ndarray:
        a, b, c = self.acclimatization
        return np.where(days_in_season <= 5, a, np.where(days_in_season <= 20, b, c))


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
    ranch: str | None = None        # the weather station a heat tenant's site reads
    indoor: bool = False            # under a roof: heat from the outdoor reading, damped
    holidays: frozenset | None = None   # the site's own public holidays, where they differ from the tenant's
    unscreened: float = 0.0         # share of drivers without a sleep apnoea screen in 2 years
    overtime_h_week: float = 0.0    # planned overtime per person per week (office teams)
    month_end_h: float = 0.0        # extra hours a person works on each of the month's last weekdays
    month_end_days: int = MONTH_END_DAYS   # how many of the month's last weekdays that is
    backlog_rate: float = 0.0       # chance a week is a backlog week, with a Saturday worked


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
    heat_scale: float = 1.0          # after: multiplier on heat loss (shade, water, rest)
    month_end_h_before: float = 0.0  # before: extra month-end hours a person worked each of those days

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
    # The tenant's own calendar: the day its data runs to, how far back, its
    # public holidays, the periods its overview offers and how far ahead an
    # action is priced.
    as_of: date = date(2026, 12, 16)
    history_days: int = 350
    holidays: frozenset = field(default_factory=lambda: frozenset(SA_PUBLIC_HOLIDAYS))
    windows: dict = field(default_factory=lambda: {"week": 7, "four_weeks": 28, "quarter": 91})
    window_labels: dict = field(default_factory=lambda: {"week": "This week", "four_weeks": "4 weeks",
                                                         "quarter": "Quarter"})
    action_horizon_days: int = 28
    action_horizon_label: str = "a month"
    cost_basis: str = "per loaded hour"
    pulse_languages: str = "English, isiZulu or Afrikaans"
    # Absence and mean fatigue by department. None: read them from the absence
    # model's feed, which a tenant without one cannot do.
    department_rates: dict | None = None
    # Whether the tenant measures roster fatigue. A tenant whose fatigue-type
    # driver is heat does not, and its crew-days carry no fatigue score.
    fatigue_measured: bool = True
    # Heat: see HeatModel. None for a tenant without outdoor heat exposure.
    heat: "HeatModel | None" = None
    # When crews joined this season, for acclimatization: the season's first
    # day, how many days crews take to arrive, and crews that join late.
    season_start: date | None = None
    join_spread_days: int = 0
    late_joiners: list = field(default_factory=list)   # (site key, crew letter, ISO date)
    group_prefix: str = "Crew"       # how a group is named: Crew A, Route group A
    variant: str = "roster"          # the fatigue-type driver: roster, heat or duty (hours of service)
    output_label: str = "Output vs plan"
    # Where the pulse is reported: by crew, or by site where groups are too
    # small to reach 5 answers each (route groups of a few drivers).
    pulse_level: str = "crew"
    # Night runs: strain or fatigue starts to rise after this many nights in a
    # row, by this many points a night.
    night_free_run: int = 6
    night_run_points: float = NIGHT_RUN_POINTS
    # Backlog weeks known in advance, by site: ISO Mondays.
    backlog_weeks: dict = field(default_factory=dict)
    # Absence drawn by inversion from one uniform per crew-day, so a run with
    # a change and one without use the same random numbers everywhere, even
    # where the change adds or removes a shift (see simulate).
    common_draws: bool = False
    # What absence that is not sick leave is, where a tenant names it.
    absence_other_label: str | None = None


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

US_PUBLIC_HOLIDAYS = frozenset({"2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26",
                                "2026-12-25", "2027-01-01"})

VALLEY_GROWERS = TenantProfile(
    key="agriculture",
    name="Demo Valley Growers",
    # $42.50 of piece-rate output per crew-hour, held in Rand like every amount
    cost_per_hour_rand=42.50 * 18.5,
    cost_basis="of piece-rate output per crew-hour",
    target_ratio=0.88,
    sites=[
        Site("ranch-b-3", "Ranch B · Block 3 · Peaches", "Field crews", 9, "bins", {"day6": 1.0},
             shift_minutes=510, size=(12, 20), disruption_rate=0.07, presenteeism=0.017, ranch="ranch-b"),
        Site("ranch-a-12", "Ranch A · Block 12 · Table grapes", "Field crews", 14, "bins", {"day6": 1.0},
             shift_minutes=510, size=(12, 20), disruption_rate=0.07, presenteeism=0.016, ranch="ranch-a"),
        Site("ranch-a-7", "Ranch A · Block 7 · Table grapes", "Field crews", 11, "bins", {"day6": 1.0},
             shift_minutes=510, size=(12, 20), disruption_rate=0.06, presenteeism=0.015, ranch="ranch-a"),
        Site("ranch-c-2", "Ranch C · Block 2 · Citrus", "Field crews", 8, "bins", {"day6": 1.0},
             shift_minutes=510, size=(12, 20), disruption_rate=0.06, presenteeism=0.016, ranch="ranch-c"),
        Site("packhouse", "Packhouse · indoor", "Packhouse", 6, "cartons", {"day6": 1.0},
             shift_minutes=510, size=(8, 14), disruption_rate=0.05, presenteeism=0.014,
             ranch="ranch-a", indoor=True),
    ],
    small_crews={"packhouse": 1},
    department_rates={
        "Field crews": {"absence_rate": 0.042, "mean_fatigue": 50.0},
        "Packhouse": {"absence_rate": 0.040, "mean_fatigue": 50.0},
    },
    fatigue_measured=False,
    variant="heat",
    heat=HeatModel(
        true_per_degree=0.04,
        peak_c=29.0,
        ranch_offsets={"ranch-a": 0.0, "ranch-b": 0.6, "ranch-c": -0.6},
        events=[("2026-07-22", 4, 3.2), ("2026-08-07", 2, 1.8), ("2026-08-20", 3, 2.0)],
    ),
    fatigue_note="Afternoons above 85\u00b0F WBGT",
    disruption_note="Bin and tractor waits",
    pulse_languages="English or Spanish",
    pulse_response_rate=0.58,
    pulse_causes={
        "ranch-b-3": {"Heat": 0.40, "Back, neck": 0.30, "Sleep": 0.15, "Colds, flu": 0.15},
        "ranch-a-12": {"Heat": 0.36, "Back, neck": 0.32, "Sleep": 0.16, "Colds, flu": 0.16},
        "ranch-a-7": {"Heat": 0.34, "Back, neck": 0.32, "Sleep": 0.17, "Colds, flu": 0.17},
        "ranch-c-2": {"Heat": 0.32, "Back, neck": 0.33, "Sleep": 0.17, "Colds, flu": 0.18},
        "packhouse": {"Heat": 0.12, "Back, neck": 0.40, "Sleep": 0.24, "Colds, flu": 0.24},
    },
    worked_unwell={"ranch-b-3": 0.44, "ranch-a-12": 0.41, "ranch-a-7": 0.40, "ranch-c-2": 0.38, "packhouse": 0.33},
    past_actions=[
        PastAction("shade-a7", "Shade tents and water stations, Ranch A Block 7", "heat", "ranch-a-7", "2026-06-29",
                   change="Shade tents at the block ends and water within a short walk of every row",
                   owner="Ranch manager", heat_scale=0.55),
        PastAction("back-c2", "Bilingual back-care briefing, Ranch C citrus", "presenteeism", "ranch-c-2",
                   "2026-07-13", change="A ten-minute lifting and stretching briefing at the start of the week",
                   owner="Crew leads", impairment_scale=0.92),
        PastAction("early-b3", "Early start on heat-advisory days, Ranch B peaches", "heat", "ranch-b-3",
                   "2026-08-03", change="Picking starts at 05:00 on days with a heat advisory",
                   owner="Ranch manager", heat_scale=0.85),
    ],
    seed=57,
    as_of=date(2026, 8, 16),
    history_days=120,
    holidays=US_PUBLIC_HOLIDAYS,
    windows={"week": 7, "four_weeks": 28, "quarter": 77},
    window_labels={"week": "This week", "four_weeks": "4 weeks", "quarter": "Season"},
    action_horizon_days=7,
    action_horizon_label="this week",
    season_start=date(2026, 6, 1),
    join_spread_days=14,
    late_joiners=[("ranch-a-12", "N", "2026-08-15"), ("ranch-a-12", "P", "2026-08-16"),
                  ("ranch-b-3", "J", "2026-08-15"), ("ranch-a-7", "L", "2026-08-16")],
)

FREIGHT_LINES = TenantProfile(
    key="transport",
    name="Demo Freight Lines",
    # $34 per loaded driver hour, held in Rand like every amount
    cost_per_hour_rand=34.0 * 18.5,
    cost_basis="per loaded driver hour",
    target_ratio=0.88,
    group_prefix="Route group",
    variant="duty",
    output_label="On time vs plan",
    pulse_level="site",
    sites=[
        Site("dbn", "Durban · port runs", "Drivers", 12, "on-time loads",
             {"day_route": 0.3, "night_route": 0.25, "b2b_nights": 0.45}, size=(5, 9),
             disruption_rate=0.09, presenteeism=0.015, unscreened=0.21),
        Site("jhb", "Johannesburg · long haul", "Drivers", 18, "on-time loads",
             {"long_haul": 0.6, "night_route": 0.2, "day_route": 0.2}, size=(5, 9),
             disruption_rate=0.07, presenteeism=0.014, unscreened=0.39),
        Site("dal", "Dallas · regional", "Drivers", 14, "on-time loads",
             {"day_route": 0.5, "night_route": 0.25, "long_haul": 0.25}, size=(5, 9),
             disruption_rate=0.06, presenteeism=0.014, unscreened=0.18, holidays=US_PUBLIC_HOLIDAYS),
        Site("atl", "Atlanta · regional", "Drivers", 12, "on-time loads",
             {"day_route": 0.6, "night_route": 0.25, "long_haul": 0.15}, size=(5, 9),
             disruption_rate=0.06, presenteeism=0.013, unscreened=0.16, holidays=US_PUBLIC_HOLIDAYS),
        Site("cpt", "Cape Town · city", "Drivers", 8, "on-time loads", {"city_day": 1.0}, size=(5, 8),
             disruption_rate=0.05, presenteeism=0.013, unscreened=0.12),
    ],
    small_crews={"dbn": 1},
    department_rates={"Drivers": {"absence_rate": 0.046, "mean_fatigue": 55.0}},
    fatigue_note="Night runs and short rest between duties",
    disruption_note="Loading delays and breakdowns",
    pulse_languages="English, isiZulu, Afrikaans or Spanish",
    pulse_response_rate=0.61,
    pulse_causes={k: {"Sleep": 0.34, "Back, neck": 0.30, "Colds, flu": 0.18, "Stress": 0.18}
                  for k in ("dbn", "jhb", "dal", "atl", "cpt")},
    worked_unwell={"dbn": 0.39, "jhb": 0.42, "dal": 0.36, "atl": 0.34, "cpt": 0.30},
    past_actions=[
        PastAction("flu-dbn", "Flu vaccination drive, Durban", "absence", "dbn", "2026-05-04",
                   change="On-site flu vaccination for every driver before winter", owner="Occupational health",
                   absence_scale=0.80),
        PastAction("fatigue-atl", "Fatigue training for Atlanta night routes", "fatigue", "atl", "2026-07-06",
                   patterns=("night_route",), change="A fatigue-management course for night drivers and dispatchers",
                   owner="Depot manager", fatigue_points_before=12.0),
        PastAction("rest-jhb", "Booked rest stops for Johannesburg long haul", "fatigue", "jhb", "2026-09-07",
                   patterns=("long_haul",), change="Rest stops booked into every long-haul trip plan",
                   owner="Depot manager", fatigue_points_before=12.0),
        PastAction("stretch-dal", "Pre-trip stretch briefing, Dallas", "presenteeism", "dal", "2026-12-01",
                   change="A five-minute stretch and walk-round before the first trip", owner="Depot manager",
                   impairment_scale=0.95),
    ],
    seed=63,
)

SHARED_SERVICES = TenantProfile(
    key="service",
    name="Demo Shared Services",
    cost_per_hour_rand=210.0,
    cost_basis="per loaded hour",
    target_ratio=0.86,
    group_prefix="Team",
    variant="strain",
    output_label="Cases vs plan",
    sites=[
        Site("claims", "Claims processing", "Back office", 8, "cases closed in service level",
             {"office_day": 1.0}, shift_minutes=510, size=(10, 14), disruption_rate=0.09, curtailment_days_per_month=0.8,
             presenteeism=0.050, overtime_h_week=1.6, backlog_rate=0.12),
        Site("inbound-night", "Inbound contact \u00b7 night", "Contact centre", 10, "calls handled",
             {"uk_nights7": 0.6, "nights4_rot": 0.4}, shift_minutes=510, size=(11, 15), disruption_rate=0.09, curtailment_days_per_month=0.8,
             presenteeism=0.042, overtime_h_week=2.0, units=("Floor 4",)),
        Site("collections", "Collections", "Contact centre", 6, "calls handled",
             {"office_day": 0.67, "office_evening": 0.33}, shift_minutes=510, size=(10, 14),
             disruption_rate=0.09, curtailment_days_per_month=0.8, presenteeism=0.038, overtime_h_week=2.6, backlog_rate=0.10,
             units=("Floor 2",)),
        Site("inbound-day", "Inbound contact \u00b7 day", "Contact centre", 13, "calls handled",
             {"office_day": 0.6, "office_evening": 0.4}, shift_minutes=510, size=(10, 15),
             disruption_rate=0.09, curtailment_days_per_month=0.8, presenteeism=0.038, overtime_h_week=1.8, units=("Floor 3", "Floor 2")),
        Site("onboarding", "Onboarding and KYC", "Back office", 7, "cases closed in service level",
             {"office_day": 1.0}, shift_minutes=510, size=(10, 15), disruption_rate=0.08, curtailment_days_per_month=0.8,
             presenteeism=0.034, overtime_h_week=1.2, backlog_rate=0.10),
        Site("finance", "Finance operations", "Back office", 8, "cases closed in service level",
             {"office_day": 1.0}, shift_minutes=510, size=(10, 14), disruption_rate=0.08, curtailment_days_per_month=0.8,
             presenteeism=0.032, overtime_h_week=0.8, month_end_h=0.8, month_end_days=5),
    ],
    small_crews={"finance": 1},
    department_rates={
        "Contact centre": {"absence_rate": 0.062, "mean_fatigue": 58.0},
        "Back office": {"absence_rate": 0.052, "mean_fatigue": 57.0},
    },
    # Colds on the open-plan floors: inbound day's third floor, rising for 3 weeks.
    wave={"site": "inbound-day", "unit": "Floor 3", "weeks": 3, "peak": 1.7},
    wave_reason="Colds and flu",
    fatigue_note="Overtime, long night runs, backlog weeks",
    disruption_note="System outages and load-shedding",
    pulse_languages="English, isiZulu or Afrikaans",
    pulse_response_rate=0.71,
    pulse_causes={
        "claims": {"Stress": 0.46, "Sleep": 0.20, "Back, neck": 0.20, "Colds, flu": 0.14},
        "inbound-night": {"Stress": 0.34, "Sleep": 0.34, "Back, neck": 0.16, "Colds, flu": 0.16},
        "collections": {"Stress": 0.44, "Sleep": 0.20, "Back, neck": 0.18, "Colds, flu": 0.18},
        "inbound-day": {"Stress": 0.34, "Sleep": 0.16, "Back, neck": 0.18, "Colds, flu": 0.32},
        "onboarding": {"Stress": 0.40, "Sleep": 0.18, "Back, neck": 0.26, "Colds, flu": 0.16},
        "finance": {"Stress": 0.42, "Sleep": 0.20, "Back, neck": 0.22, "Colds, flu": 0.16},
    },
    worked_unwell={"claims": 0.46, "inbound-night": 0.40, "collections": 0.41, "inbound-day": 0.43,
                   "onboarding": 0.35, "finance": 0.33},
    past_actions=[
        PastAction("flu-inbound-day", "Flu vaccination drive, inbound contact day floors", "absence", "inbound-day",
                   "2026-04-13", change="Flu vaccination at work for every team before winter",
                   owner="Employee wellness", absence_scale=0.70),
        PastAction("month-end-finance", "Month-end close started earlier, finance operations", "fatigue",
                   "finance", "2026-08-03", change="Close work starts a week earlier, so no month-end day runs "
                   "more than an hour over", owner="Finance operations manager", month_end_h_before=2.5),
        PastAction("desk-onboarding", "Desk and screen set-up checks, onboarding and KYC", "presenteeism",
                   "onboarding", "2026-09-07", change="Every desk and screen set up with each person, then checked",
                   owner="Employee wellness", impairment_scale=0.65),
        PastAction("breaks-collections", "Protected breaks between call blocks, collections", "presenteeism",
                   "collections", "2026-11-23", change="Two ten-minute breaks a shift, kept out of the call queue",
                   owner="Contact centre manager", impairment_scale=0.94),
    ],
    seed=71,
    as_of=date(2026, 12, 12),
    # Backlog weeks: three in a row to date, and two already planned after the festive break.
    backlog_weeks={"claims": ["2026-11-23", "2026-11-30", "2026-12-07", "2026-12-14", "2027-01-04"]},
    night_free_run=5,
    night_run_points=12.0,
    common_draws=True,
    absence_other_label="family responsibility and other",
)

PROFILES = {"base": MINING_AND_POWER, "agriculture": VALLEY_GROWERS, "transport": FREIGHT_LINES,
            "service": SHARED_SERVICES}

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
    "day_route": "Day routes, under 10 h duty",
    "city_day": "City routes",
    "night_route": "Night routes",
    "long_haul": "Long haul, over 13 h duty",
    "b2b_nights": "Back-to-back nights, under 10 h rest",
    "office_day": "Day shift",
    "office_evening": "Evening shift, to 21:00",
    "uk_nights7": "Nights, up to 7 in a row",
    "nights4_rot": "Rotating 4 nights",
}

# Crew letters, without I and O, which read as numbers.
_LETTERS = [c for c in "ABCDEFGHJKLMNPQRSTUVWXYZ"]


def crew_name(i: int, prefix: str = "Crew") -> str:
    if i < len(_LETTERS):
        return f"{prefix} {_LETTERS[i]}"
    return f"{prefix} {_LETTERS[i // len(_LETTERS) - 1]}{_LETTERS[i % len(_LETTERS)]}"


WEATHER_DIR = ROOT / "data" / "public" / "weather"


def weather_daily(profile: "TenantProfile", ranch: str, days: pd.DatetimeIndex) -> np.ndarray:
    """Daily maximum WBGT for a ranch: observed where a weather file has it,
    modelled otherwise (see HeatModel)."""
    modelled = profile.heat.daily_max(ranch, days, profile.seed)
    path = WEATHER_DIR / f"{profile.key}_wbgt.csv"
    if not path.exists():
        return modelled
    obs = pd.read_csv(path, parse_dates=["date"])
    obs = obs[obs["ranch"] == ranch].groupby("date")["wbgt_c"].max()
    have = obs.reindex(days)
    return np.where(have.notna(), have.to_numpy(dtype=float), modelled)


def department_rates(feed_path: Path | None = None, profile: "TenantProfile | None" = None) -> dict:
    """Absence per person-day and mean fatigue, by department, from the absence feed.

    A tenant with no absence feed yet carries its own rates on its profile."""
    if profile is not None and profile.department_rates:
        return profile.department_rates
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
            name = crew_name(i, profile.group_prefix)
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
    crews = pd.DataFrame(rows)
    # When each crew joined this season. Its own stream, so a tenant without a
    # season draws exactly the crews it always did.
    crews["joined"] = pd.NaT
    if profile.season_start:
        jr = np.random.default_rng([profile.seed, 11])
        start = pd.Timestamp(profile.season_start)
        crews["joined"] = [start + pd.Timedelta(days=int(d)) for d in jr.integers(0, profile.join_spread_days + 1, len(crews))]
        for site_key, letter, when in profile.late_joiners:
            crews.loc[crews["crew_id"] == f"{site_key}:{profile.group_prefix} {letter}", "joined"] = pd.Timestamp(when)
    return crews


@dataclass
class Scenario:
    """Changes applied from a date: the open actions, as the forecast models them."""

    start: date | None = None
    pattern_swap: dict = field(default_factory=dict)       # crew_id -> new pattern key
    wave_relief: float = 0.0                               # share of the illness wave removed
    impairment_scale: dict = field(default_factory=dict)   # crew_id -> multiplier
    early_start: dict = field(default_factory=dict)        # crew_id -> list of ISO dates on the early window
    fatigue_shift: dict = field(default_factory=dict)      # crew_id -> fatigue points added (negative: removed)
    monday_absence_scale: dict = field(default_factory=dict)  # crew_id -> multiplier on Monday absence
    heat_scale: dict = field(default_factory=dict)         # crew_id -> multiplier on heat loss (breaks, shade)
    acclimatization_staged: list = field(default_factory=list)  # crews whose first days are staged up
    no_backlog: list = field(default_factory=list)         # crews whose backlog weeks are cancelled
    overtime_shift: dict = field(default_factory=dict)     # crew_id -> weekly overtime hours added per person

    def active(self, days: pd.DatetimeIndex) -> np.ndarray:
        if self.start is None:
            return np.zeros(len(days), dtype=bool)
        return np.asarray(days >= pd.Timestamp(self.start))


def _monday_scale(sc, ids, active, n_c, n_d) -> np.ndarray:
    out = np.ones((n_c, n_d))
    for crew_id, k in sc.monday_absence_scale.items():
        out[int(np.flatnonzero(ids == crew_id)[0]), active] = k
    return out


def _is_holiday(d, holidays=None) -> bool:
    return d.strftime("%Y-%m-%d") in (SA_PUBLIC_HOLIDAYS if holidays is None else holidays)


def _returns(days: pd.DatetimeIndex, holidays=None) -> np.ndarray:
    """A working weekday whose run of days off just before it included a public holiday."""
    out = np.zeros(len(days), dtype=bool)
    for i, d in enumerate(days):
        if d.weekday() >= 5 or _is_holiday(d, holidays):
            continue
        prev = d - timedelta(days=1)
        while prev.weekday() >= 5 or _is_holiday(prev, holidays):
            if _is_holiday(prev, holidays):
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
    site_codes = pd.factorize(crews["site"])[0]
    for j, m in enumerate(months):
        v = crew_level * (1 + month_drift[m])
        if profile.pulse_level == "site":
            # one result per site, from all its answers, applied to its groups
            n = np.bincount(site_codes, responses[m])
            w = np.bincount(site_codes, v * responses[m]) / np.maximum(n, 1)
            out[:, j] = np.where(n[site_codes] >= 5, np.clip(w[site_codes], 0, 0.2), np.nan)
        else:
            out[:, j] = np.where(responses[m] >= 5, np.clip(v, 0, 0.2), np.nan)
    sizes = crews["size"].to_numpy()
    response_rate = {str(m): round(float(responses[m].sum() / sizes.sum()), 3) for m in uniq}
    return out, response_rate


def _month_end_days(days: pd.DatetimeIndex, holidays, n: int = MONTH_END_DAYS) -> set:
    """The last n working weekdays of every month the days touch."""
    out = set()
    for m in pd.PeriodIndex(days, freq="M").unique():
        month = pd.date_range(m.start_time, m.end_time.normalize())
        work = [d for d in month if d.weekday() < 5 and not _is_holiday(d, holidays)]
        out |= {d.strftime("%Y-%m-%d") for d in work[-n:]}
    return out


def _festive(week_start: pd.Timestamp) -> bool:
    return any((week_start + pd.Timedelta(days=k)).strftime("%m-%d") in ("12-25", "01-01") for k in range(7))


def backlog_week(profile, site, week_start: pd.Timestamp) -> bool:
    """Whether a site works a backlog week starting on this Monday: planned
    ahead (on the profile), or drawn from the week's own stream at the site's
    rate. No backlog week is drawn over Christmas or New Year."""
    if week_start.strftime("%Y-%m-%d") in set(profile.backlog_weeks.get(site.key, [])):
        return True
    return bool(site.backlog_rate > 0 and not _festive(week_start)
                and np.random.default_rng([profile.seed, 13, week_start.toordinal(), sum(map(ord, site.key))]).random()
                < site.backlog_rate)


def _office_overtime(profile, crews, days, key_arr, on, hol_c, sc, active, month_end_extra):
    """Planned overtime per person for office teams, crews x days.

    Returns the hours a person works over their shift on each worked weekday,
    the week's planned overtime per person (on every day of the week), and the
    backlog Saturdays a team works. Every part is set by the calendar and the
    team's own figures, so the history and a forecast agree on any week they
    share. A tenant without office teams gets zeros and no Saturdays."""
    n_c, n_d = len(crews), len(days)
    ot_day = np.zeros((n_c, n_d))
    ot_week = np.zeros((n_c, n_d))
    sat = np.zeros((n_c, n_d), dtype=bool)
    sites = {s.key: s for s in profile.sites}
    office = [s for s in profile.sites if s.overtime_h_week or s.month_end_h or s.backlog_rate
              or s.key in profile.backlog_weeks]
    if not office and not month_end_extra.any():
        return ot_day, ot_week, sat

    weekday = np.asarray(days.weekday)
    week_start = days - pd.to_timedelta(weekday, unit="D")
    weeks = pd.DatetimeIndex(week_start.unique())
    span = days.union(weeks).union(weeks + pd.Timedelta(days=6))
    me_sets, me_arr, me_cnt = {}, {}, {}
    for n in {s.month_end_days for s in profile.sites}:
        me_sets[n] = _month_end_days(span, profile.holidays, n)
        me_arr[n] = np.array([d.strftime("%Y-%m-%d") in me_sets[n] for d in days])
        in_week = {w: sum((w + pd.Timedelta(days=k)).strftime("%Y-%m-%d") in me_sets[n] for k in range(5)) for w in weeks}
        me_cnt[n] = np.array([in_week[w] for w in week_start])

    backlog = {(s.key, w): backlog_week(profile, s, w) for s in profile.sites for w in weeks}

    # each team's own level of overtime, from its own stream
    team = np.random.default_rng([profile.seed, 17]).lognormal(0, 0.3, n_c)
    ids = crews["crew_id"].to_numpy()
    shift_h = np.zeros((n_c, n_d))
    for crew_id, h in sc.overtime_shift.items():
        shift_h[int(np.flatnonzero(ids == crew_id)[0]), active] += h
    cancelled = np.zeros((n_c, n_d), dtype=bool)
    for crew_id in sc.no_backlog:
        cancelled[int(np.flatnonzero(ids == crew_id)[0]), active] = True

    sat_h = BACKLOG_SATURDAY_MIN / 60.0 * BACKLOG_SATURDAY_SHARE
    for i, c in enumerate(crews.itertuples()):
        s = sites[c.site]
        week_h = np.clip(s.overtime_h_week * team[i] + shift_h[i], 0, None)
        share = np.array([sum(PATTERNS[k].cycle) / len(PATTERNS[k].cycle) for k in key_arr[i]])
        bound = np.array([PATTERNS[k].weekday_bound and not PATTERNS[k].night for k in key_arr[i]])
        in_backlog = np.array([backlog[(s.key, w)] for w in week_start]) & bound & ~cancelled[i]
        me_h = s.month_end_h + month_end_extra[i]
        me, me_count = me_arr[s.month_end_days], me_cnt[s.month_end_days]
        workday = on[i] & (weekday < 5)
        ot_day[i] = np.where(workday, week_h / (7 * share)
                             + np.where(in_backlog, BACKLOG_WEEKDAY_H, 0.0)
                             + np.where(me, me_h, 0.0), 0.0)
        sat[i] = in_backlog & (weekday == 5) & ~hol_c[i]
        ot_week[i] = (week_h + np.where(in_backlog, 5 * BACKLOG_WEEKDAY_H + sat_h, 0.0) + me_h * me_count)
    return ot_day, ot_week, sat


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
    holiday = np.array([_is_holiday(d, profile.holidays) for d in days])
    returning = _returns(days, profile.holidays)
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
    heat_after = np.ones((n_c, n_d))
    month_end_extra = np.zeros((n_c, n_d))
    for a in profile.past_actions:
        rows = np.isin(ids, a.crew_ids(crews))
        after = np.zeros(n_d, dtype=bool) if a.key in exclude else np.asarray(days >= pd.Timestamp(a.start))
        before = ~after
        if a.pattern_before:
            base_keys[np.ix_(rows, before)] = a.pattern_before
        fatigue_before[np.ix_(rows, before)] += a.fatigue_points_before
        absence_after[np.ix_(rows, after)] *= a.absence_scale
        impairment_after[np.ix_(rows, after)] *= a.impairment_scale
        heat_after[np.ix_(rows, after)] *= a.heat_scale
        month_end_extra[np.ix_(rows, before)] += a.month_end_h_before

    # Holidays by crew: a site may keep its own (a US depot in a South
    # African tenant), and the return after one raises absence there only.
    hol_c = np.repeat(holiday[None, :], n_c, axis=0)
    ret_c = np.repeat(returning[None, :], n_c, axis=0)
    for i, c in enumerate(crews.itertuples()):
        own = sites[c.site].holidays
        if own is not None:
            hol_c[i] = [_is_holiday(d, own) for d in days]
            ret_c[i] = _returns(days, own)
    duty_min = np.full((n_c, n_d), np.nan)
    duty_points = np.zeros((n_c, n_d))
    monday = np.ones((n_c, n_d))
    key_arr = np.empty((n_c, n_d), dtype=object)

    for i, c in enumerate(crews.itertuples()):
        keys = base_keys[i].copy()
        if c.crew_id in sc.pattern_swap:
            keys[active] = sc.pattern_swap[c.crew_id]
        key_arr[i] = keys
        for key in set(keys):
            mask = keys == key
            p = PATTERNS[key]
            o = p.on(day_index, weekday, c.offset)
            r = p.run_length(day_index, weekday, c.offset)
            # weekday-bound day rosters do not work public holidays
            if p.weekday_bound:
                o = o & ~hol_c[i]
            on[i, mask] = o[mask]
            run[i, mask] = r[mask]
            short_rest[i, mask] = p.short_rests_28d
            notice[i, mask] = p.short_notice_28d
            split[i, mask] = p.split_28d
            late[i, mask] = p.late if p.late is not None else (0.85 if p.night else 0.10)
            if p.duty_hours:
                duty_min[i, mask] = p.duty_hours * 60
                duty_points[i, mask] = max(0.0, p.duty_hours - 10) * HOUR_POINTS
            monday[i, mask] = p.monday_extra

    dept = crews["department"].map(lambda d: rates[d]).tolist()
    base_rate = np.array([d["absence_rate"] for d in dept])[:, None]
    dept_fatigue = np.array([d["mean_fatigue"] for d in dept])[:, None]
    night = np.array([PATTERNS[p].night for p in crews["pattern"]])[:, None]

    # Office overtime: planned extra hours, backlog Saturdays and the week's
    # total, which is what workload strain is set by.
    ot_day, ot_week, backlog_sat = _office_overtime(profile, crews, days, key_arr, on, hol_c, sc, active,
                                                    month_end_extra)
    on = on | backlog_sat
    run = np.where(backlog_sat, 6, run)
    ot_points = OT_POINTS * np.clip(ot_week - OT_FREE_H, 0, None)

    roster_points = roster.fatigue_contribution(short_rest, late, split, notice)
    run_points = np.where(late > 0.5, np.clip(run - profile.night_free_run, 0, None) * profile.night_run_points,
                          np.clip(run - 4, 0, None) * DAY_RUN_POINTS)
    # Day-to-day variation, from its own stream so it is the same in every
    # draw: it is part of the measured score, not of the uncertainty.
    daily = np.random.default_rng([profile.seed, 5]).normal(0, DAILY_FATIGUE_SD, (n_c, n_d))
    # a crew's fatigue sits at its department's mean, moved by its roster
    # Untreated sleep apnoea among drivers never screened adds fatigue across a group.
    osa = np.array([sites[k].unscreened for k in crews["site"]])[:, None] * OSA_POINTS
    shift_pts = np.zeros((n_c, n_d))
    for crew_id, pts in sc.fatigue_shift.items():
        shift_pts[int(np.flatnonzero(ids == crew_id)[0]), active] += pts
    fatigue = np.clip(dept_fatigue + roster_points + run_points + daily + fatigue_before + duty_points + osa + shift_pts
                      + ot_points, 0, 100)

    # A crew is rostered only from the day it joined the season.
    joined = pd.to_datetime(crews["joined"]) if "joined" in crews else pd.Series(pd.NaT, index=crews.index)
    days_in = np.full((n_c, n_d), 999.0)
    for i, j in enumerate(joined):
        if pd.notna(j):
            d = np.asarray((days - j).days, dtype=float) + 1
            on[i] &= d >= 1
            days_in[i] = d

    shift = np.repeat(np.array([sites[s].shift_minutes for s in crews["site"]], dtype=float)[:, None], n_d, axis=1)
    # a driving duty's length is its shift
    shift = np.where(np.isnan(duty_min), shift, duty_min)
    heat_excess = np.zeros((n_c, n_d))
    heat_sens = np.ones((n_c, n_d))
    wbgt_max = np.full((n_c, n_d), np.nan)
    weather = {}
    H = profile.heat
    if H is not None:
        early = np.zeros((n_c, n_d), dtype=bool)
        dates = np.array([d.strftime("%Y-%m-%d") for d in days])
        for crew_id, when in sc.early_start.items():
            i = int(np.flatnonzero(ids == crew_id)[0])
            early[i] = np.isin(dates, when) & active
        cache = {}
        for i, c in enumerate(crews.itertuples()):
            site = sites[c.site]
            key = (site.ranch, site.indoor)
            if key not in cache:
                daily = weather_daily(profile, site.ranch, days)
                hourly = H.hourly(daily)
                if site.indoor:
                    daily, hourly = H.indoor(daily), H.indoor(hourly)
                else:
                    weather[site.ranch] = {"daily": daily, "hourly": hourly}
                cache[key] = (daily,
                              H.shift_excess(hourly, H.standard_start_h, H.standard_hours),
                              H.shift_excess(hourly, H.early_start_h, H.early_hours))
            daily, std, ear = cache[key]
            wbgt_max[i] = daily
            heat_excess[i] = np.where(early[i], ear, std)
            shift[i] = np.where(early[i], H.early_hours * 60, shift[i])
        heat_excess = heat_excess * heat_after
        for crew_id, k in sc.heat_scale.items():
            i = int(np.flatnonzero(ids == crew_id)[0])
            heat_excess[i, active] *= k
        heat_sens = H.sensitivity(days_in)
        for crew_id in sc.acclimatization_staged:
            i = int(np.flatnonzero(ids == crew_id)[0])
            staged = active & (days_in[i] <= 5)
            heat_sens[i, staged] = H.acclimatization[1]

    size = crews["size"].to_numpy()[:, None].astype(float)
    scheduled = np.where(on, size, 0.0)
    scheduled = np.where(on & hol_c & ~night, np.round(size * HOLIDAY_ROSTER), scheduled)
    # a backlog Saturday: most of the team comes in for a shorter day
    scheduled = np.where(backlog_sat, np.round(size * BACKLOG_SATURDAY_SHARE), scheduled)
    shift = np.where(backlog_sat, float(BACKLOG_SATURDAY_MIN), shift)

    wave = _wave_factor(profile, crews, days, as_of)
    if sc.wave_relief:
        wave = np.where(active[None, :], 1 + (wave - 1) * (1 - sc.wave_relief), wave)
    p_abs = (
        base_rate
        * DOW_ABSENCE[weekday][None, :]
        * np.where(ret_c, RETURN_FACTOR, 1.0)
        * np.where(weekday[None, :] == 0, monday * _monday_scale(sc, ids, active, n_c, n_d), 1.0)
        * (1 + ABSENCE_PER_FATIGUE_POINT * (fatigue - dept_fatigue))
        * wave
        * absence_after
        * (1 + (H.absence_per_degree if H is not None else 0.0) * heat_excess * heat_sens)
    )
    p_abs = np.clip(p_abs, 0, 0.6)

    impairment, pulse_response = _impairment(profile, crews, days)
    impairment = impairment * impairment_after
    for crew_id, k in sc.impairment_scale.items():
        i = int(np.flatnonzero(crews["crew_id"].to_numpy() == crew_id)[0])
        impairment[i, active] = impairment[i, active] * k

    dis_rate = np.array([sites[s].disruption_rate for s in crews["site"]])[:, None]
    rate = np.array([sites[s].output_per_minute for s in crews["site"]])[:, None]

    shape = (draws, n_c, n_d)
    n_sched = np.broadcast_to(scheduled.astype(int), shape)
    if profile.common_draws:
        # numpy's binomial takes no random number where a crew is not rostered,
        # so a change that adds a shift moves every later draw. One uniform
        # per crew-day, inverted, keeps the draws paired.
        u = rng.random(shape)
        absent = np.clip(binom.ppf(u, n_sched, np.broadcast_to(p_abs, shape)), 0, n_sched).astype(int)
    else:
        absent = rng.binomial(n_sched, np.broadcast_to(p_abs, shape))
    present = scheduled[None] - absent
    # half of absent shifts are covered with overtime by the people present
    overtime = np.round(absent * shift[None] * 0.5)
    # planned overtime, worked by the people present
    overtime = overtime + present * (ot_day * 60.0)[None]
    stoppage = rng.random(shape) < dis_rate[None]
    # curtailment hits a whole site on the same day
    site_codes, site_keys = pd.factorize(crews["site"])
    site_p = np.array([sites[k].curtailment_days_per_month / 30.0 for k in site_keys])
    site_curtail = rng.random((draws, len(site_keys), n_d)) < site_p[None, :, None]
    curtailed = site_curtail[:, site_codes, :]
    available = present * shift[None] + overtime
    disruption = available * (stoppage * rng.uniform(0.08, 0.35, shape) + curtailed * 0.15)

    fatigue_share = np.clip((fatigue - FATIGUE_REFERENCE) * TRUE_FATIGUE_LOSS_PER_POINT, 0, FATIGUE_LOSS_CAP)
    if not profile.fatigue_measured:
        fatigue_share = np.zeros_like(fatigue_share)
    heat_share = (np.clip(heat_excess * H.true_per_degree * heat_sens, 0, H.cap) if H is not None
                  else np.zeros((n_c, n_d)))
    remaining = available * (1 - fatigue_share[None] - heat_share[None])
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
        "heat_excess": heat_excess, "heat_sensitivity": heat_sens, "wbgt_max": wbgt_max,
        "weather": weather, "days_in_season": days_in,
        "ot_day": ot_day, "ot_week": ot_week, "backlog_saturday": backlog_sat,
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
        "shift_minutes": sim["shift"][ci, di],
        "overtime_minutes": sim["overtime"][draw][ci, di],
        "fatigue_score": sim["fatigue"][ci, di].round(1) if profile.fatigue_measured else np.nan,
        "wbgt_max_c": sim["wbgt_max"][ci, di].round(2),
        "wbgt_shift_c": (profile.heat.threshold_c + sim["heat_excess"][ci, di]).round(3)
        if profile.heat is not None else np.nan,
        "heat_sensitivity": sim["heat_sensitivity"][ci, di],
        "presenteeism_impairment": sim["impairment"][ci, di],
        "disruption_minutes": sim["disruption"][draw][ci, di].round(1),
        "style_changes": np.nan,
        "output_actual": sim["output"][draw][ci, di].round(2),
        "output_target": sim["target"][0][ci, di].round(2),
        "source_dataset": f"synthetic_{profile.key}",
        "sick_absent": sick,
        "run_length": sim["run"][ci, di],
        "overtime_planned_h": sim["ot_day"][ci, di].round(3),
        "overtime_week_h": sim["ot_week"][ci, di].round(3),
        "backlog_saturday": sim["backlog_saturday"][ci, di],
    })
    return df
