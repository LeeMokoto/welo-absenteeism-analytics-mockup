"""Build the productive capacity feed for each demo tenant.

    python build_capacity_feeds.py            # every tenant with a profile
    python build_capacity_feeds.py base       # one tenant

Writes ``data/outputs/capacity_feed.<tenant>.json``. The app's build turns it
into module data (scripts/build-capacity-module-data.mjs), the same way the
absence feeds are carried.

What the feed holds, all at crew or site level:

- ``windows``: the overview for the last week, 4 weeks and quarter, each with
  the previous period for the trend: planned and effective hours, the loss
  breakdown, cost, and one row per site.
- ``groups``: the crew-by-day heatmap for the last 14 days, per site, with each
  crew's loss split, what is driving it and a suggested response. Crews under
  the suppression threshold carry no figures at all.
- ``opportunities``: where capacity can be recovered, each priced by running
  the same model with and without the change.
- ``forecast``: the next 14 days per site, as planned and with the open
  actions, with a likely range from simulation and the pressure points.
- ``method``: the fatigue loss slope the generator used and the one the
  calibration estimated from output, so the screens can say how close the
  method gets on data where the answer is known.

The history is synthetic (capacity/synthetic.py) and says so: ``synthetic`` is
true and every number is a model output, not a measurement.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

import capacity_sections as C
from capacity import synthetic as S
from capacity.compute import CapacityParams, compute_capacity

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "outputs"

# Mining & Power's calendar, kept here for the tests; each tenant's own is on its profile.
AS_OF = S.MINING_AND_POWER.as_of
HISTORY_DAYS = S.MINING_AND_POWER.history_days
FORECAST_DAYS = 14
HEATMAP_DAYS = 14
THRESHOLD = 5
FORECAST_DRAWS = 300
ACTION_DRAWS = 150
ACTION_HORIZON_DAYS = 28
N_BOOT = 200
RANGE = (10, 90)

WINDOWS = S.MINING_AND_POWER.windows
# Losses that can move from one day to the next, and how far above its
# fortnight level one must be (as a share of planned time) to explain a day.
DAILY_DRIVERS = ["absence", "fatigue"]


def daily_drivers(profile) -> list:
    return ["absence", "heat"] if profile.heat is not None else DAILY_DRIVERS


def measured_drivers(profile) -> list:
    return ["absence", "heat" if profile.heat is not None else "fatigue", "presenteeism", "disruption"]
SPIKE = 0.004
WINDOW_LABELS = S.MINING_AND_POWER.window_labels
LOSSES = ["absence", "fatigue", "heat", "presenteeism", "disruption"]
HEALTH = ["absence", "fatigue", "heat", "presenteeism"]
LOSS_COLUMNS = {
    "absence": "absence_minutes",
    "fatigue": "fatigue_minutes",
    "heat": "heat_minutes",
    "presenteeism": "presenteeism_minutes",
    "disruption": "disruption_minutes_applied",
}


# --- Accounting on arrays -----------------------------------------------------

def capacity_arrays(sim: dict, params: CapacityParams) -> dict:
    """The same accounting as capacity.compute, on (draws, crews, days) arrays.

    Forecasts run hundreds of draws, and the frame version is built for one
    extract at a time. A test holds the two to the same answer."""
    shift = sim["shift"][None]
    scheduled = sim["scheduled"][None]
    present = sim["present"]
    overtime = sim["overtime"]
    absence = np.clip(scheduled - present, 0, None) * shift
    available = present * shift + overtime
    score = sim["fatigue"][None]
    f_share = np.clip((score - params.fatigue_score_reference).clip(min=0) * params.fatigue_loss_per_score_point,
                      0, params.fatigue_loss_cap)
    fatigue = available * f_share
    excess = sim.get("heat_excess")
    if excess is not None and params.heat_loss_per_degree:
        h_share = np.clip(excess * params.heat_loss_per_degree * sim["heat_sensitivity"], 0, params.heat_loss_cap)[None]
        heat = available * h_share
    else:
        heat = np.zeros_like(available)
    impairment = np.nan_to_num(np.clip(sim["impairment"], 0, 1))[None]
    presenteeism = (available - fatigue - heat) * impairment
    remaining = available - fatigue - heat - presenteeism
    disruption = np.minimum(sim["disruption"], np.clip(remaining, 0, None))
    effective = remaining - disruption
    planned = scheduled * shift + overtime
    return {"planned": planned, "effective": effective, "absence": absence, "fatigue": fatigue,
            "heat": heat, "presenteeism": presenteeism, "disruption": disruption}


# --- Calibration ---------------------------------------------------------------

def _fatigue_fit(d: pd.DataFrame, upper: float = 0.02) -> float:
    """The slope that best explains output, with a free output rate per crew.

    For a candidate slope, a crew's expected output is its impaired available
    time reduced by the fatigue share, less stoppages. The fit compares log
    output with log expected output within each crew, so each crew's own
    output rate drops out with its mean."""
    out = np.log(d["out"].to_numpy())
    impaired = d["impaired"].to_numpy()
    stop = d["stop"].to_numpy()
    x = d["excess"].to_numpy()
    codes = d["crew_code"].to_numpy()
    n = codes.max() + 1
    counts = np.bincount(codes, minlength=n)

    def sse(beta: float) -> float:
        pred = np.clip(impaired * (1 - beta * x) - stop, 1e-6, None)
        r = out - np.log(pred)
        r = r - (np.bincount(codes, r, n) / np.maximum(counts, 1))[codes]
        return float(r @ r)

    # A coarse grid first, then a bounded refinement around its best point:
    # the error surface can have a false minimum where a steep slope pushes
    # expected output to zero for the most exposed crew-days.
    grid = np.linspace(0.0, upper, 81)
    best = grid[int(np.argmin([sse(b) for b in grid]))]
    step = grid[1] - grid[0]
    return float(minimize_scalar(sse, bounds=(max(0.0, best - step), best + step), method="bounded",
                                 options={"xatol": 1e-7}).x)


def calibrate_fatigue(df: pd.DataFrame, seed: int = 7) -> dict:
    """The fatigue slope; see calibrate."""
    return calibrate(df, "fatigue", seed=seed)


def calibrate(df: pd.DataFrame, driver: str, profile: S.TenantProfile | None = None, seed: int = 7) -> dict:
    """Estimate a driver's loss per unit from output: fatigue per score point,
    or heat per degree of shift WBGT above the threshold (times the crew's
    acclimatization multiplier).

    Absence, at-work impairment and stoppages are measured directly; fatigue's
    cost is not, so it is the one thing estimated. Within each crew, output is
    compared with the time that was neither lost to impairment nor to a
    stoppage, and the fatigue slope is the one that best explains what is left
    (see _fatigue_fit). Crew constants (site, kit, how output is counted) drop
    out with the crew means.

    The 90% interval comes from resampling whole days, so days that share a
    site-wide stoppage stay together. The slope is applied only if the whole
    interval shows a loss.
    """
    impairment = df["presenteeism_impairment"].astype(float).fillna(0.0)
    available = df["present_headcount"] * df["shift_minutes"] + df["overtime_minutes"]
    d = pd.DataFrame({
        "period_date": df["period_date"],
        "crew_code": pd.factorize(df["crew_id"])[0],
        "out": df["output_actual"],
        "impaired": available * (1 - impairment),
        "stop": df["disruption_minutes"].fillna(0.0),
        "excess": _excess(df, driver, profile),
    })
    d = d[(d["impaired"] - d["stop"] > 0) & (d["out"] > 0)].reset_index(drop=True)
    upper = 0.2 if driver == "heat" else 0.02
    point = _fatigue_fit(d, upper)

    rng = np.random.default_rng(seed)
    day_codes, _ = pd.factorize(d["period_date"])
    rows_by_day = [np.flatnonzero(day_codes == k) for k in range(day_codes.max() + 1)]
    boots = []
    for _ in range(N_BOOT):
        pick = rng.integers(0, len(rows_by_day), len(rows_by_day))
        boots.append(_fatigue_fit(d.iloc[np.concatenate([rows_by_day[k] for k in pick])], upper))
    lo, hi = np.quantile(boots, [0.05, 0.95])
    applied = bool(lo > 0)
    heat = driver == "heat"
    return {
        "driver": driver,
        "unit": "degree_c" if heat else "point",
        "true_per_point": profile.heat.true_per_degree if heat else S.TRUE_FATIGUE_LOSS_PER_POINT,
        "estimated_per_point": round(point, 5),
        "ci90": [round(float(lo), 5), round(float(hi), 5)],
        "applied": applied,
        "reference_score": round(profile.heat.threshold_c, 2) if heat else S.FATIGUE_REFERENCE,
        "rows": int(len(d)),
    }


def _excess(df: pd.DataFrame, driver: str, profile) -> pd.Series:
    if driver == "heat":
        sens = df["heat_sensitivity"].astype(float).fillna(1.0)
        return ((df["wbgt_shift_c"] - profile.heat.threshold_c).clip(lower=0) * sens).fillna(0.0)
    return (df["fatigue_score"] - S.FATIGUE_REFERENCE).clip(lower=0)


def params_for(per_point: float, profile: S.TenantProfile | None = None, heat_per_degree: float = 0.0) -> CapacityParams:
    """Accounting parameters: the fatigue slope, and for a heat tenant its heat slope."""
    h = profile.heat if profile is not None else None
    return CapacityParams(
        fatigue_loss_per_excess_h=0.0,
        fatigue_score_reference=S.FATIGUE_REFERENCE,
        fatigue_loss_per_score_point=per_point,
        fatigue_loss_cap=S.FATIGUE_LOSS_CAP,
        heat_threshold_c=h.threshold_c if h else 26.6,
        heat_loss_per_degree=heat_per_degree,
        heat_loss_cap=h.cap if h else 0.30,
    )


# --- Summaries -----------------------------------------------------------------

def _h(minutes: float) -> float:
    return float(minutes) / 60.0


def _share(part: float, whole: float) -> float | None:
    return round(float(part) / float(whole), 4) if whole else None


def _period(cap: pd.DataFrame, end: pd.Timestamp, days: int) -> pd.DataFrame:
    start = end - pd.Timedelta(days=days - 1)
    return cap[(cap["period_date"] >= start) & (cap["period_date"] <= end)]


def _totals(g: pd.DataFrame) -> dict:
    planned = g["planned_minutes"].sum()
    effective = g["effective_minutes"].sum()
    out = {
        "planned_hours": round(_h(planned)),
        "effective_hours": round(_h(effective)),
        "capacity_ratio": _share(effective, planned),
        "losses": {k: {"hours": round(_h(g[c].sum())), "share": _share(g[c].sum(), planned)}
                   for k, c in LOSS_COLUMNS.items()},
    }
    out["health_loss_hours"] = round(_h(sum(g[LOSS_COLUMNS[k]].sum() for k in HEALTH)))
    return out


def _trend(now, before):
    """Points of capacity against the period before, or None where there was none
    (the first weeks of a season)."""
    return round((now - before) * 100, 1) if now is not None and before is not None else None


def window_summary(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile,
                   end: pd.Timestamp, days: int, label: str) -> dict:
    cur = _period(cap, end, days)
    prev = _period(cap, end - pd.Timedelta(days=days), days)
    t = _totals(cur)
    p = _totals(prev)
    absent = (cur["scheduled_headcount"] - cur["present_headcount"]).clip(lower=0).sum()
    sick = cur["sick_absent"].sum()
    sites = []
    for site in profile.sites:
        g = cur[cur["site"] == site.key]
        gp = prev[prev["site"] == site.key]
        st, sp = _totals(g), _totals(gp)
        sites.append({
            "key": site.key,
            "name": site.name,
            "crews": int((crews["site"] == site.key).sum()),
            "capacity_ratio": st["capacity_ratio"],
            "absence": st["losses"]["absence"]["share"],
            "fatigue": st["losses"]["fatigue"]["share"],
            "presenteeism": st["losses"]["presenteeism"]["share"],
            "heat": st["losses"]["heat"]["share"],
            "disruption": st["losses"]["disruption"]["share"],
            "output_vs_plan": _share(g["output_actual"].sum(), g["output_target"].sum()),
            "output_unit": site.output_unit,
            "trend_points": _trend(st["capacity_ratio"], sp["capacity_ratio"]),
        })
    sites.sort(key=lambda s: s["capacity_ratio"] if s["capacity_ratio"] is not None else 1)
    return {
        "label": label,
        "start": (end - pd.Timedelta(days=days - 1)).date().isoformat(),
        "end": end.date().isoformat(),
        **t,
        "previous_capacity_ratio": p["capacity_ratio"],
        "trend_points": _trend(t["capacity_ratio"], p["capacity_ratio"]),
        "cost_rand": round(t["health_loss_hours"] * profile.cost_per_hour_rand),
        "absence_split": {"sick": _share(sick, absent), "other": _share(absent - sick, absent)},
        "sites": sites,
    }


# --- Crews ---------------------------------------------------------------------

_STORIES = {
    "absence": ("Absence above the site average, highest on Mondays.", "Watch Monday absence"),
    "presenteeism": ("At-work impairment well above the site average in the {month} pulse.",
                     "Book the on-site clinic for this crew"),
    "disruption": ("More stoppages than the site average. Not a health loss.", "Check planned maintenance"),
    "fatigue": ("Fatigue above the site average for its roster.", "Review rest between shifts"),
}


_STRAIN_STORIES = {
    "absence": ("Absence above the function average, highest on Mondays.", "Watch Monday absence"),
    "presenteeism": ("At-work impairment well above the function average in the {month} pulse.",
                     "Offer the wellbeing service to this team"),
    "disruption": ("More outage time than the function average. Not a health loss.", "Check system incidents"),
    "fatigue": ("Strain above the function average.", "Review overtime with the team lead"),
}


def _crew_story_strain(c: dict, site_avg: dict, month_label: str) -> tuple[str, str]:
    """An office team: a long night run or backlog Saturdays first, because
    the schedule is what a manager can change; then overtime; then the loss
    furthest above the function average."""
    free = c["night_free_run"]
    if c["night"] and c["max_run"] > free:
        return (f"{c['max_run']} nights in a row. Strain rises after night {free}.",
                "Move to a rotating 4-night pattern")
    if c["saturdays"] >= 2:
        return (f"{c['saturdays']} backlog Saturdays in two weeks, about {c['ot_week_peak']:.0f} h overtime a person "
                "in those weeks.", "Cap Saturday overtime and share the backlog")
    if c["wave"] and (c["losses"].get("absence") or 0) > (site_avg.get("absence") or 0):
        return (f"{c['wave_reason']} on {c['wave_unit'].lower()}: sick leave rising for 3 weeks.",
                "Let mildly ill staff work from home")
    if c["ot_week"] > 4:
        return (f"About {c['ot_week']:.1f} h overtime a person a week.", "Review overtime with the team lead")
    excess = {k: (c["losses"].get(k) or 0) - (site_avg.get(k) or 0) for k in _STRAIN_STORIES}
    worst = max(excess, key=excess.get)
    if excess[worst] > 0.005:
        why, action = _STRAIN_STORIES[worst]
        return why.format(month=month_label), action
    return ("Steady schedule with little overtime.", "No action needed")


def _crew_story(c: dict, site_avg: dict, month_label: str) -> tuple[str, str]:
    if c.get("strain_tenant"):
        return _crew_story_strain(c, site_avg, month_label)
    if c.get("heat_tenant"):
        if c.get("days_in_season", 999) <= 5:
            return ("In its first 5 days this season, so hot afternoons cost it the most.",
                    "Stage its hours up and pair it with a seasoned crew")
        extra = (c["losses"].get("heat") or 0) - (site_avg.get("heat") or 0)
        if extra > 0.005:
            return ("Heat costs this crew more than the block average on hot afternoons.",
                    "Hourly rest, shade and water above 85\u00b0F")
    return _crew_story_roster(c, site_avg, month_label)


def _crew_story_roster(c: dict, site_avg: dict, month_label: str) -> tuple[str, str]:
    """What is driving a crew's capacity, and a response, from its own figures.

    A long night run or a short-notice swing roster is named first, because
    the roster is what a manager can change. Otherwise the loss furthest above
    the site average explains it, if any is more than half a point above."""
    if c["night"] and c["max_run"] >= 7:
        tail = f" with {c['short_rests']} short rests under 12 hours" if c["short_rests"] >= 3 else ""
        why = f"{c['max_run']} night shifts in a row{tail}. Fatigue loss rises after night 6."
        action = "Propose a 4-on, 4-off roster" if c["max_run"] >= 9 else "Review the night run length"
        return why, action
    if c["pattern"] == "swing" and c["short_notice"] >= 2:
        return (f"Short-notice shift changes about {c['short_notice']} times a month.",
                "Lock the swing roster 48 hours ahead")
    excess = {k: (c["losses"].get(k) or 0) - (site_avg.get(k) or 0) for k in _STORIES}
    worst = max(excess, key=excess.get)
    if excess[worst] > 0.005:
        why, action = _STORIES[worst]
        return why.format(month=month_label), action
    return ("Steady roster with normal rest between shifts.", "No action needed")


def groups(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, end: pd.Timestamp,
           month_label: str) -> dict:
    days = pd.date_range(end=end, periods=HEATMAP_DAYS)
    cur = cap[cap["period_date"].isin(days)]
    out = []
    reportable = set(crews.loc[crews["size"] >= THRESHOLD, "crew_id"])
    for site in profile.sites:
        # Reportable crews only, here: beside each crew's own figures, a site
        # total that included a suppressed crew would let it be worked out.
        g = cur[(cur["site"] == site.key) & cur["crew_id"].isin(reportable)]
        site_tot = _totals(g)
        site_avg = {k: site_tot["losses"][k]["share"] or 0 for k in LOSSES}
        rows = []
        for c in crews[crews["site"] == site.key].itertuples():
            base = {"name": c.crew, "pattern": c.pattern_label}
            if c.size < THRESHOLD:
                rows.append({**base, "suppressed": True})
                continue
            gc = g[g["crew_id"] == c.crew_id].set_index("period_date")
            tot = _totals(gc)
            pat = S.PATTERNS[c.pattern]
            story = {
                "pattern": c.pattern,
                "night": pat.night,
                "max_run": int(gc["run_length"].max()) if len(gc) else 0,
                "short_rests": int(round(pat.short_rests_28d)),
                "short_notice": int(round(pat.short_notice_28d)),
                "losses": {k: tot["losses"][k]["share"] for k in LOSSES},
                "heat_tenant": profile.heat is not None,
                "strain_tenant": profile.variant == "strain",
                "night_free_run": profile.night_free_run,
                "saturdays": int(gc["backlog_saturday"].sum()) if "backlog_saturday" in gc else 0,
                "ot_week": float(gc["overtime_week_h"].mean()) if "overtime_week_h" in gc and len(gc) else 0.0,
                "ot_week_peak": float(gc["overtime_week_h"].max()) if "overtime_week_h" in gc and len(gc) else 0.0,
                "wave": bool(profile.wave and c.site == profile.wave["site"] and c.unit == profile.wave["unit"]),
                "wave_unit": (profile.wave or {}).get("unit"),
                "wave_reason": profile.wave_reason,
                "days_in_season": int((end - pd.Timestamp(c.joined)).days + 1) if pd.notna(c.joined) else 999,
            }
            why, action = _crew_story(story, site_avg, month_label)
            cells = []
            for d in days:
                if d in gc.index:
                    r = gc.loc[d]
                    cells.append(round(float(r["effective_minutes"] / r["planned_minutes"]), 4)
                                 if r["planned_minutes"] > 0 else None)
                else:
                    cells.append(None)
            events = None
            if profile.variant == "duty" and len(gc):
                events = round(float(S.events_per_1000km(gc.loc[gc["planned_minutes"] > 0, "fatigue_score"]).mean()), 2)
            rows.append({
                **base,
                "suppressed": False,
                "events_per_1000km": events,
                "size": int(c.size),
                "unit": c.unit if isinstance(c.unit, str) else None,
                "cells": cells,
                "capacity_ratio": tot["capacity_ratio"],
                "losses": {k: tot["losses"][k]["share"] for k in LOSSES},
                "why": why,
                "action": action,
            })
        out.append({"key": site.key, "name": site.name, "capacity_ratio": site_tot["capacity_ratio"],
                    "crews": rows})
    return {"days": [d.date().isoformat() for d in days], "sites": out}


# --- Opportunities and forecast --------------------------------------------------

def _next_monday(d: date) -> date:
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def _sum_effective(profile, crews, days, rates, params, scenario, draws, seed):
    sim = S.simulate(profile, crews, days, profile.as_of, rates, np.random.default_rng(seed), scenario, draws)
    acc = capacity_arrays(sim, params)
    return acc, sim


def opportunities(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, rates: dict,
                  params: CapacityParams, end: pd.Timestamp, month_label: str) -> list:
    start = _next_monday(profile.as_of)
    found = []
    last28 = _period(cap, end, 28)

    # Fatigue: the site's night crews on runs of 7 or more, led by the longest.
    runs = {k: p.cycle.count(1) for k, p in S.PATTERNS.items() if p.night}
    long = crews[crews["pattern"].map(lambda k: runs.get(k, 0) >= 7) & (crews["size"] >= THRESHOLD)]
    if len(long):
        site_key = long.groupby("site").size().idxmax()
        long = long[long["site"] == site_key]
        site = long["site_name"].iloc[0]
        worst = long[long["pattern"].map(runs) == long["pattern"].map(runs).max()]
        pat = S.PATTERNS[worst["pattern"].iloc[0]]
        names = " and ".join(worst["crew"].str.replace("Crew ", "", regex=False))
        found.append({
            "driver": "fatigue",
            "site": site_key,
            "title": f"{len(long)} night crews at {site} work runs of 7 nights or more; "
                     f"crews {names} run {pat.cycle.count(1)} in a row with {int(round(pat.short_rests_28d))} short rests",
            "action": f"Move the site's night crews to a 4-on, 4-off pattern from {start.day} {start:%B}",
            "crews": int(len(long)),
            "owner": "Mine manager" if "Mine" in site else "Site manager",
            "group_label": f"{site} night crews",
            "scenario": {"pattern_swap": {cid: "night4" for cid in long["crew_id"]}},
        })

    # Absence: the site and unit whose absence rose most over the last 3 weeks.
    if profile.wave:
        w = profile.wave
        site_name = next(s.name for s in profile.sites if s.key == w["site"])
        g = cap[(cap["site"] == w["site"])
                & cap["crew_id"].isin(crews[crews["unit"] == w["unit"]]["crew_id"])]
        recent = _period(g, end, 21)
        before = g[(g["period_date"] < end - pd.Timedelta(days=20))
                   & (g["period_date"] >= end - pd.Timedelta(days=76))]
        rise = ((recent["absence_minutes"].sum() / recent["planned_minutes"].sum())
                - (before["absence_minutes"].sum() / before["planned_minutes"].sum())) * 100
        found.append({
            "driver": "absence",
            "site": w["site"],
            "title": f"Sick leave in {site_name} {w['unit'].lower()} crews is up {rise:.1f} points over 3 weeks",
            "action": "Run the respiratory check with occupational health and pre-book relief cover",
            "crews": int(((crews["site"] == w["site"]) & (crews["unit"] == w["unit"])).sum()),
            "owner": "Occupational health",
            "clinical": "occupational health",
            "crew_ids": crews.loc[(crews["site"] == w["site"]) & (crews["unit"] == w["unit"])
                                  & (crews["size"] >= THRESHOLD), "crew_id"].tolist(),
            "scenario": {"wave_relief": 0.6},
        })

    # Presenteeism: the site with the highest at-work impairment.
    by_site = last28.groupby("site").apply(
        lambda x: x["presenteeism_minutes"].sum() / x["planned_minutes"].sum(), include_groups=False)
    top = by_site.idxmax()
    site_name = next(s.name for s in profile.sites if s.key == top)
    site_crews = crews[(crews["site"] == top) & (crews["size"] >= THRESHOLD)]
    crew_imp = last28[last28["site"] == top].groupby("crew_id")["presenteeism_impairment"].mean()
    # every reportable crew above the company's average impairment
    company = last28["presenteeism_impairment"].mean()
    hot = [c for c in crew_imp[crew_imp > company].index if c in set(site_crews["crew_id"])]
    next_pulse = (pd.Timestamp(profile.as_of) + pd.offsets.MonthBegin(2)).strftime("%B")
    found.append({
        "driver": "presenteeism",
        "site": top,
        "title": f"{site_name} reports the highest at-work impairment in the {month_label} pulse",
        "action": f"Offer the on-site musculoskeletal clinic and re-pulse in {next_pulse}",
        "crews": len(hot),
        "owner": "Occupational health",
        "clinical": "occupational health",
        "scenario": {"impairment_scale": {c: 0.6 for c in hot}},
    })

    # Price each one: the same model, with and without the change, over a month.
    # Recovered hours are the capacity regained on the hours already planned:
    # a roster change also moves which shifts are worked, and counting those
    # as recovered (or lost) would price the roster, not the health effect.
    horizon = pd.date_range(start=start, periods=profile.action_horizon_days)
    base_acc, _ = _sum_effective(profile, crews, horizon, rates, params, S.Scenario(), ACTION_DRAWS, 101)
    names = {x.key: x.name for x in profile.sites}
    for o in found:
        sc = S.Scenario(start=start, **o["scenario"])
        acc, _ = _sum_effective(profile, crews, horizon, rates, params, sc, ACTION_DRAWS, 101)
        o["recoverable_hours_month"], o["recoverable_range"] = recovered_range(base_acc, acc)
        o["start"] = start.isoformat()
        o["site_name"] = names[o["site"]]
        o["key"] = f"open-{o['driver']}"
        o["crew_ids"] = sorted(set(o["scenario"].get("pattern_swap", {})) | set(o["scenario"].get("impairment_scale", {}))
                               | set(o.get("crew_ids", [])))
        if o["driver"] == "fatigue":
            ids = o["crew_ids"]
            mask = np.isin(crews["crew_id"].to_numpy(), ids)
            o["after_fatigue_share"] = float(acc["fatigue"][:, mask, :].sum() / acc["planned"][:, mask, :].sum())
    return found


def heat_opportunities(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, rates: dict,
                       params: CapacityParams, end: pd.Timestamp) -> list:
    """Where a heat tenant can recover capacity over the coming week."""
    H = profile.heat
    start = _next_monday(profile.as_of)
    horizon = pd.date_range(start=start, periods=profile.action_horizon_days)
    sites = {x.key: x for x in profile.sites}
    field = crews[crews["site"].map(lambda k: not sites[k].indoor) & (crews["size"] >= THRESHOLD)]
    found = []

    # Early start on the days a ranch peaks above 85 F (29.4 C).
    hot_days, hot_ranches = set(), set()
    for ranch in sorted({x.ranch for x in profile.sites if x.ranch and not x.indoor}):
        daily = S.weather_daily(profile, ranch, horizon)
        # a heat-advisory day: the ranch peaks at 87 F WBGT or more
        hits = [d.strftime("%Y-%m-%d") for d, v in zip(horizon, daily, strict=True) if v >= 30.56]
        if hits:
            hot_days |= set(hits)
            hot_ranches.add(ranch)
    if hot_days:
        target = field[field["site"].map(lambda k: sites[k].ranch in hot_ranches)]
        dates = sorted(hot_days)
        first, last = pd.Timestamp(dates[0]), pd.Timestamp(dates[-1])
        letters = sorted(r.replace("ranch-", "").upper() for r in hot_ranches)
        ranch_names = (f"Ranch {letters[0]}" if len(letters) == 1
                       else "Ranches " + ", ".join(letters[:-1]) + " and " + letters[-1])
        found.append({
            "driver": "heat", "site": target["site"].iloc[0],
            "title": (f"{first:%A} to {last:%A}" if first != last else f"{first:%A}")
                     + f" peak at 87\u00b0F WBGT or more on {ranch_names}",
            "action": f"Start picking at {int(H.early_start_h)}:00 and finish by "
                      f"{int(H.early_start_h + H.early_hours)}:00 on those days",
            "key": "open-heat-early-start",
            "crews": int(len(target)), "owner": "Ranch manager", "group_label": f"Field crews on {ranch_names}",
            "scenario": {"early_start": {cid: dates for cid in target["crew_id"]}},
        })

    # Hourly breaks for the block that loses most to heat.
    last28 = _period(cap, end, 28)
    by_site = last28[last28["crew_id"].isin(field["crew_id"])].groupby("site").apply(
        lambda x: x["heat_minutes"].sum() / x["planned_minutes"].sum(), include_groups=False)
    worst = by_site.idxmax()
    ids = field["crew_id"].tolist()
    found.append({
        "driver": "heat", "site": worst,
        "title": f"Hot afternoons cost every field block; {sites[worst].name} loses the most",
        "action": "Hourly rest, shade and water breaks on every block when WBGT passes 85\u00b0F",
        "key": "open-heat-breaks",
        "crews": len(ids), "owner": "Ranch manager",
        "scenario": {"heat_scale": {c: 0.7 for c in ids}},
    })

    # Acclimatization: crews in their first five days during the coming week.
    new = crews[(crews["size"] >= THRESHOLD) & crews["joined"].notna()
                & (pd.to_datetime(crews["joined"]) > pd.Timestamp(start) - pd.Timedelta(days=5))]
    if len(new):
        found.append({
            "driver": "acclimatization", "site": new["site"].iloc[0],
            "title": f"{len(new)} crews joined this week and are in their first 5 days",
            "action": "Stage their hours up over the week and pair them with seasoned crews",
            "key": "open-acclimatization",
            "crews": int(len(new)), "owner": "Crew leads",
            "crew_ids": new["crew_id"].tolist(),
            "scenario": {"acclimatization_staged": new["crew_id"].tolist()},
        })

    base_acc, _ = _sum_effective(profile, crews, horizon, rates, params, S.Scenario(), ACTION_DRAWS, 101)
    for o in found:
        sc = S.Scenario(start=start, **o["scenario"])
        acc, _ = _sum_effective(profile, crews, horizon, rates, params, sc, ACTION_DRAWS, 101)
        o["recoverable_hours_month"], o["recoverable_range"] = recovered_range(base_acc, acc)
        o["start"] = start.isoformat()
        o["site_name"] = sites[o["site"]].name
        sc_ = o["scenario"]
        o["crew_ids"] = sorted(set(sc_.get("early_start", {})) | set(sc_.get("heat_scale", {}))
                               | set(sc_.get("acclimatization_staged", [])) | set(o.get("crew_ids", [])))
    return found


def duty_opportunities(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, rates: dict,
                       params: CapacityParams, end: pd.Timestamp) -> list:
    """Where a driving tenant can recover capacity: night pairings, sleep
    apnoea screening, and the first shift after a long-haul weekend."""
    start = _next_monday(profile.as_of)
    sites = {x.key: x for x in profile.sites}
    rep = crews[crews["size"] >= THRESHOLD]
    found = []

    b2b = rep[rep["pattern"] == "b2b_nights"]
    if len(b2b):
        site_key = b2b.groupby("site").size().idxmax()
        b2b = b2b[b2b["site"] == site_key]
        drivers = int(crews.loc[crews["site"] == site_key, "size"].sum())
        found.append({
            "key": "open-fatigue-pairings", "driver": "fatigue", "site": site_key,
            "title": f"{sites[site_key].name.split(' ·')[0]} runs {len(b2b)} route groups on back-to-back nights, "
                     "with rests under 10 hours between duties",
            "action": f"Rebalance night pairings across the depot's {drivers} drivers",
            "crews": int(len(b2b)), "owner": "Depot manager", "group_label": f"{sites[site_key].name.split(' ·')[0]} night pairings",
            "scenario": {"pattern_swap": {cid: "night_route" for cid in b2b["crew_id"]}},
        })

    worst = max(profile.sites, key=lambda x: x.unscreened)
    if worst.unscreened > 0.2:
        ids = rep.loc[rep["site"] == worst.key, "crew_id"].tolist()
        found.append({
            "key": "open-fatigue-screening", "driver": "fatigue", "site": worst.key,
            "title": f"Sleep apnoea screening covers {1 - worst.unscreened:.0%} of {worst.name.split(' ·')[0]} drivers",
            "action": "Run a screening drive at the depot; results stay with the clinic",
            "crews": len(ids), "owner": "Occupational health", "clinical": "occupational health",
            # screening to 90% coverage, and treating what it finds
            "scenario": {"fatigue_shift": {c: -S.OSA_POINTS * (worst.unscreened - 0.10) for c in ids}},
        })

    long = rep[rep["pattern"] == "long_haul"]
    if len(long):
        mondays = cap[cap["period_date"].dt.weekday == 0]
        mondays = mondays[mondays["crew_id"].isin(long["crew_id"])]
        by = mondays.merge(crews[["crew_id", "site"]], on="crew_id", suffixes=("", "_c"))
        rate = by.groupby("site").apply(lambda x: x["absence_minutes"].sum() / x["planned_minutes"].sum(),
                                        include_groups=False)
        site_key = rate.idxmax()
        ids = long.loc[long["site"] == site_key, "crew_id"].tolist()
        found.append({
            "key": "open-absence-monday", "driver": "absence", "site": site_key,
            "title": f"Monday absence in {sites[site_key].name.split(' ·')[0]} peaks after weekend long-haul returns",
            "action": "Move returning drivers' first shift to Tuesday",
            "crews": len(ids), "owner": "Depot manager",
            "scenario": {"monday_absence_scale": {c: 1 / S.PATTERNS["long_haul"].monday_extra for c in ids}},
        })

    horizon = pd.date_range(start=start, periods=profile.action_horizon_days)
    base_acc, _ = _sum_effective(profile, crews, horizon, rates, params, S.Scenario(), ACTION_DRAWS, 101)
    for o in found:
        sc = S.Scenario(start=start, **o["scenario"])
        acc, sim_after = _sum_effective(profile, crews, horizon, rates, params, sc, ACTION_DRAWS, 101)
        # Priced on the groups the change touches: a roster change moves the
        # random draws for every group after it, and counting the others
        # would add their noise and nothing else.
        sc_ = o["scenario"]
        touched = sorted(set(sc_.get("pattern_swap", {})) | set(sc_.get("fatigue_shift", {}))
                         | set(sc_.get("monday_absence_scale", {})))
        mask = np.isin(crews["crew_id"].to_numpy(), touched)
        o["recoverable_hours_month"], o["recoverable_range"] = recovered_range(base_acc, acc, mask)
        o["start"] = start.isoformat()
        o["site_name"] = sites[o["site"]].name
        sc_ = o["scenario"]
        o["crew_ids"] = sorted(set(sc_.get("pattern_swap", {})) | set(sc_.get("fatigue_shift", {}))
                               | set(sc_.get("monday_absence_scale", {})))
        if o["key"] == "open-fatigue-pairings":
            mask = np.isin(crews["crew_id"].to_numpy(), o["crew_ids"])
            o["after_fatigue_share"] = float(acc["fatigue"][:, mask, :].sum() / acc["planned"][:, mask, :].sum())
            worked = sim_after["on"][mask]
            o["after_fatigue_score"] = float(sim_after["fatigue"][mask][worked].mean())
    return found


def strain_opportunities(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, rates: dict,
                         params: CapacityParams, end: pd.Timestamp, month_label: str) -> list:
    """Where an office tenant can recover capacity: the backlog function's
    Saturday overtime and stress, long night runs, and colds on the floors."""
    start = _next_monday(profile.as_of)
    horizon = pd.date_range(start=start, periods=profile.action_horizon_days)
    sites = {x.key: x for x in profile.sites}
    rep = crews[crews["size"] >= THRESHOLD]
    last28 = _period(cap, end, 28)
    found = []

    # Presenteeism: the function working the most backlog Saturdays. Its
    # Saturdays stop and the backlog's hours are shared as weekday overtime
    # across every team in its department, itself included, in the weeks that
    # carry a backlog. Stress in the pulse is taken to fall by a fifth.
    sats = last28[last28["backlog_saturday"].astype(bool)].groupby("site")["period_date"].nunique()
    if len(sats) and sats.max() >= 2:
        site_key = sats.idxmax()
        dept = sites[site_key].department
        ids = rep.loc[rep["site"] == site_key, "crew_id"].tolist()
        dept_ids = rep.loc[rep["department"] == dept, "crew_id"].tolist()
        weeks = pd.date_range(start=start, end=horizon[-1], freq="W-MON")
        share = float(np.mean([S.backlog_week(profile, sites[site_key], w) for w in weeks])) if len(weeks) else 0.0
        hours = (5 * S.BACKLOG_WEEKDAY_H + S.BACKLOG_SATURDAY_MIN / 60 * S.BACKLOG_SATURDAY_SHARE)
        people = rep.set_index("crew_id")["size"]
        spread = hours * people[ids].sum() / people[dept_ids].sum() * share
        stress = {k: (last28.loc[last28["site"] == k, "presenteeism_minutes"].sum()
                      / max(last28.loc[last28["site"] == k, "planned_minutes"].sum(), 1))
                  * profile.pulse_causes.get(k, {}).get("Stress", 0) for k in sites}
        most = "the most stress" if max(stress, key=stress.get) == site_key else "stress"
        name = sites[site_key].name
        found.append({
            "key": "open-presenteeism-backlog", "driver": "presenteeism", "site": site_key,
            "title": f"{name} teams report {most}, after {int(sats.max())} backlog weeks with Saturday overtime",
            "action": f"Cap Saturday overtime and rotate backlog work across {dept.lower()} teams",
            "crews": len(ids), "owner": f"{name} manager",
            "scenario": {"no_backlog": ids,
                         "overtime_shift": {c: round(spread, 2) for c in dept_ids},
                         "impairment_scale": {c: 0.75 for c in ids}},
        })

    # Strain: night teams on runs past the free run, moved to rotating 4 nights.
    long = rep[rep["pattern"] == "uk_nights7"]
    if len(long):
        site_key = long.groupby("site").size().idxmax()
        long = long[long["site"] == site_key]
        nights = rep[(rep["site"] == site_key) & rep["pattern"].map(lambda k: S.PATTERNS[k].night)]
        word = sites[site_key].department.split()[0].lower()
        found.append({
            "key": "open-strain-nights", "driver": "fatigue", "site": site_key,
            "title": f"{len(long)} of the {len(nights)} night {word} teams work more than "
                     f"{profile.night_free_run} nights in a row",
            "action": f"Move the {len(long)} night teams on long runs to a rotating 4-night pattern "
                      f"from {start.day} {start:%B}",
            "crews": int(len(long)), "owner": "Contact centre manager",
            "group_label": sites[site_key].name.replace(" \u00b7 ", ", ") + " teams",
            "scenario": {"pattern_swap": {cid: "nights4_rot" for cid in long["crew_id"]}},
        })

    # Absence: colds on an open-plan floor.
    if profile.wave:
        w = profile.wave
        name = sites[w["site"]].name
        hit = crews[(crews["site"] == w["site"]) & (crews["unit"] == w["unit"])]
        g = cap[cap["crew_id"].isin(hit["crew_id"])]
        recent = _period(g, end, 21)
        before = g[(g["period_date"] < end - pd.Timedelta(days=20)) & (g["period_date"] >= end - pd.Timedelta(days=76))]
        rise = ((recent["absence_minutes"].sum() / recent["planned_minutes"].sum())
                - (before["absence_minutes"].sum() / before["planned_minutes"].sum())) * 100
        found.append({
            "key": "open-absence-floor", "driver": "absence", "site": w["site"],
            "title": f"Sick leave among {name.replace(' \u00b7 ', ' ').lower()} teams on {w['unit'].lower()} is up "
                     f"{rise:.1f} points over 3 weeks, with colds and flu high in the {month_label} pulse",
            "action": "Let mildly ill staff work from home instead of coming in",
            "crews": int((hit["size"] >= THRESHOLD).sum()), "owner": "Contact centre manager",
            "crew_ids": hit.loc[hit["size"] >= THRESHOLD, "crew_id"].tolist(),
            "scenario": {"wave_relief": 0.5},
        })

    base_acc, _ = _sum_effective(profile, crews, horizon, rates, params, S.Scenario(), ACTION_DRAWS, 101)
    for o in found:
        sc = S.Scenario(start=start, **o["scenario"])
        acc, sim_after = _sum_effective(profile, crews, horizon, rates, params, sc, ACTION_DRAWS, 101)
        sc_ = o["scenario"]
        touched = sorted(set(sc_.get("pattern_swap", {})) | set(sc_.get("no_backlog", []))
                         | set(sc_.get("overtime_shift", {})) | set(sc_.get("impairment_scale", {}))
                         | set(o.get("crew_ids", [])))
        mask = np.isin(crews["crew_id"].to_numpy(), touched)
        o["recoverable_hours_month"], o["recoverable_range"] = recovered_range(base_acc, acc, mask)
        o["start"] = start.isoformat()
        o["site_name"] = sites[o["site"]].name
        o["crew_ids"] = touched
        if o["key"] == "open-strain-nights":
            m = np.isin(crews["crew_id"].to_numpy(), sorted(sc_["pattern_swap"]))
            o["after_fatigue_share"] = float(acc["fatigue"][:, m, :].sum() / acc["planned"][:, m, :].sum())
    return found


def recovered_hours(before: dict, after: dict, mask=None) -> int:
    """Capacity regained, in hours, on the planned hours before the change."""
    return recovered_range(before, after, mask)[0]


def recovered_range(before: dict, after: dict, mask=None) -> tuple[int, list]:
    """The mean recovery and its 10th to 90th percentile across paired draws.

    Both runs use the same seed, so draw k with the change is compared with
    draw k without it, and the range is the uncertainty in the change, not the
    noise between two unrelated runs."""
    sl = (slice(None), mask if mask is not None else slice(None), slice(None))
    p0, e0 = before["planned"][sl].sum(axis=(1, 2)), before["effective"][sl].sum(axis=(1, 2))
    p1, e1 = after["planned"][sl].sum(axis=(1, 2)), after["effective"][sl].sum(axis=(1, 2))
    if not p0.mean() or not p1.mean():
        return 0, [0, 0]
    mean = _h((e1.mean() / p1.mean() - e0.mean() / p0.mean()) * p0.mean())
    per = np.array([_h((e1[k] / p1[k] - e0[k] / p0[k]) * p0[k]) for k in range(len(p0))])
    lo, hi = np.percentile(per, RANGE)
    return int(round(mean, -1)), [int(round(lo, -1)), int(round(hi, -1))]


def price_past_actions(profile, crews, rates, params) -> dict:
    """What each past action was expected to return, priced at its start: the
    model run over the following 28 days with the action and without it."""
    out = {}
    for a in profile.past_actions:
        # Past actions are priced and measured over a month, whatever the
        # tenant's horizon for open proposals.
        horizon = pd.date_range(start=pd.Timestamp(a.start), periods=ACTION_HORIZON_DAYS)
        mask = np.isin(crews["crew_id"].to_numpy(), a.crew_ids(crews))
        sim_kw = dict(draws=ACTION_DRAWS)
        without = S.simulate(profile, crews, horizon, profile.as_of, rates, np.random.default_rng(303), None,
                             exclude=frozenset({a.key}), **sim_kw)
        with_ = S.simulate(profile, crews, horizon, profile.as_of, rates, np.random.default_rng(303), None, **sim_kw)
        hours_, rng_ = recovered_range(capacity_arrays(without, params), capacity_arrays(with_, params), mask)
        out[a.key] = {"hours": hours_, "range": rng_}
    return out


def _combined(found: list, as_of: date) -> S.Scenario:
    sc = S.Scenario(start=_next_monday(as_of))
    for o in found:
        s = o["scenario"]
        sc.pattern_swap.update(s.get("pattern_swap", {}))
        sc.wave_relief = max(sc.wave_relief, s.get("wave_relief", 0.0))
        sc.impairment_scale.update(s.get("impairment_scale", {}))
        sc.early_start.update(s.get("early_start", {}))
        sc.heat_scale.update(s.get("heat_scale", {}))
        sc.acclimatization_staged += s.get("acclimatization_staged", [])
        sc.fatigue_shift.update(s.get("fatigue_shift", {}))
        sc.monday_absence_scale.update(s.get("monday_absence_scale", {}))
        sc.no_backlog += s.get("no_backlog", [])
        for c, h in s.get("overtime_shift", {}).items():
            sc.overtime_shift[c] = sc.overtime_shift.get(c, 0.0) + h
    return sc


def _driver_text(loss: str, site_key: str, day: pd.Timestamp, sim: dict, j: int, crews: pd.DataFrame,
                 profile: S.TenantProfile) -> tuple[str, str]:
    why, response = _driver_text_any(loss, site_key, day, sim, j, crews, profile)
    if profile.variant == "strain":
        response = response.replace("Pre-book a relief crew", "Pre-book cover from another team")
    return why, response


def _driver_text_any(loss: str, site_key: str, day: pd.Timestamp, sim: dict, j: int, crews: pd.DataFrame,
                     profile: S.TenantProfile) -> tuple[str, str]:
    if loss == "heat":
        idx = np.flatnonzero((crews["site"] == site_key).to_numpy())
        peak_f = float(np.nanmax(sim["wbgt_max"][idx, j])) * 1.8 + 32
        return f"WBGT peaks near {peak_f:.0f}\u00b0F", "Early start and hourly breaks"
    if loss == "fatigue" and profile.variant == "strain":
        idx = np.flatnonzero((crews["site"] == site_key).to_numpy())
        if sim["backlog_saturday"][idx, j].any() or (sim["ot_week"][idx, j] > 6).any():
            return "Backlog week overtime", "Share the backlog across teams"
        runs = sim["run"][idx, j]
        if runs.max() > profile.night_free_run:
            return f"Night {int(runs.max())} in a row for {int((runs > profile.night_free_run).sum())} teams", \
                "Bring the 4-night rotation forward"
        return "Strain above the function's usual level", "Review overtime"
    if loss == "fatigue":
        idx = np.flatnonzero((crews["site"] == site_key).to_numpy())
        runs = sim["run"][idx, j]
        long = crews.iloc[idx][runs >= 7]
        if len(long):
            names = " and ".join(long["crew"].str.replace("Crew ", "", regex=False).tolist()[:3])
            n = int(runs.max())
            return f"Night {n} in a row for crews {names}", "Bring the roster change forward"
        return "Fatigue above the site's usual level", "Review the roster"
    if loss == "absence":
        w = profile.wave
        if w and w["site"] == site_key:
            return f"{profile.wave_reason} rising in {w['unit'].lower()} crews", "Occupational health check"
        if sim["returning"][j]:
            if day.month == 12 and day.day >= 27 or day.month == 1 and day.day <= 5:
                return "Post-festive return", "Pre-book a relief crew"
            return "Return after the public holiday", "Pre-book a relief crew"
        if day.weekday() == 0:
            return "Monday absence peak", "Pre-book a relief crew"
        return "Absence above the site's usual level", "Pre-book a relief crew"
    return "Fatigue above the site's usual level", "Review the roster"


def forecast(crews: pd.DataFrame, profile: S.TenantProfile, rates: dict, params: CapacityParams,
             found: list) -> dict:
    days = pd.date_range(start=pd.Timestamp(profile.as_of) + pd.Timedelta(days=1), periods=FORECAST_DAYS)
    plan_acc, plan_sim = _sum_effective(profile, crews, days, rates, params, S.Scenario(), FORECAST_DRAWS, 202)
    act_acc, _ = _sum_effective(profile, crews, days, rates, params, _combined(found, profile.as_of), FORECAST_DRAWS, 202)
    target = profile.target_ratio

    def series(acc, mask):
        eff = acc["effective"][:, mask, :].sum(axis=1)
        pln = acc["planned"][:, mask, :].sum(axis=1)
        out = []
        # A day with nothing rostered (a rest day for every crew) has no
        # capacity to forecast; it is carried as such rather than as zero.
        for j in range(pln.shape[1]):
            if pln[:, j].mean() <= 0:
                out.append({"ratio": None, "low": None, "high": None, "planned_hours": 0})
                continue
            r = np.where(pln[:, j] > 0, eff[:, j] / np.where(pln[:, j] > 0, pln[:, j], 1), np.nan)
            lo, hi = np.nanpercentile(r, RANGE)
            out.append({"ratio": round(float(eff[:, j].mean() / pln[:, j].mean()), 4),
                        "low": round(float(lo), 4), "high": round(float(hi), 4),
                        "planned_hours": round(_h(pln[:, j].mean()))})
        return out

    sites = {"all": {"name": "All sites", "mask": np.ones(len(crews), dtype=bool)}}
    for s in profile.sites:
        sites[s.key] = {"name": s.name, "mask": (crews["site"] == s.key).to_numpy()}
    # Before the actions start the two scenarios are the same forecast. A
    # roster change shifts the random draws, so the days before it are copied
    # rather than drawn twice, and the toggle moves nothing it should not.
    before = np.asarray(days < pd.Timestamp(_next_monday(profile.as_of)))
    out_sites = {}
    for k, v in sites.items():
        planned = series(plan_acc, v["mask"])
        acted = series(act_acc, v["mask"])
        out_sites[k] = {"name": v["name"], "planned": planned,
                        "with_actions": [p if b else a for p, a, b in zip(planned, acted, before, strict=True)]}

    # Pressure points: site-days forecast below target, as planned.
    points = []
    for s in profile.sites:
        mask = sites[s.key]["mask"]
        pln = plan_acc["planned"][:, mask, :].sum(axis=1).mean(axis=0)
        typical = {k: plan_acc[k][:, mask, :].sum(axis=1).mean(axis=0) / np.where(pln > 0, pln, 1)
                   for k in HEALTH}
        for j, day in enumerate(days):
            r = out_sites[s.key]["planned"][j]["ratio"]
            if r is None or r >= target or pln[j] <= 0:
                continue
            # What pushes this day down: a loss well above its level across the
            # fortnight. Presenteeism comes from a monthly pulse, so it cannot
            # spike on a day, and a driver the tenant does not measure is never
            # the reason. A day with no such spike is the site's usual level.
            excess = {k: typical[k][j] - typical[k].mean() for k in daily_drivers(profile)}
            loss = max(excess, key=excess.get)
            if excess[loss] < SPIKE:
                driver, response = "The site's usual level, no single spike", "Review standing cover for the site"
            else:
                driver, response = _driver_text(loss, s.key, day, plan_sim, j, crews, profile)
            points.append({
                "date": day.date().isoformat(),
                "site": s.name,
                "ratio": r,
                "short_hours": int(round((target - r) * pln[j] / 60)),
                "driver": driver,
                "response": response,
            })
    points.sort(key=lambda p: -p["short_hours"])
    return {
        "start": days[0].date().isoformat(),
        "end": days[-1].date().isoformat(),
        "target": target,
        "days": [{"date": d.date().isoformat(), "holiday": bool(h)}
                 for d, h in zip(days, plan_sim["holiday"], strict=True)],
        "sites": out_sites,
        "pressure_points": points[:6],
        "actions_from": _next_monday(profile.as_of).isoformat(),
        "draws": FORECAST_DRAWS,
        "range_percentiles": list(RANGE),
    }


# --- The feed -----------------------------------------------------------------

def build(tenant: str = "base") -> dict:
    profile = S.PROFILES[tenant]
    as_of = profile.as_of
    rates = S.department_rates(profile=profile)
    crews = S.build_crews(profile, THRESHOLD)
    days = pd.date_range(end=pd.Timestamp(as_of), periods=profile.history_days)
    sim = S.simulate(profile, crews, days, as_of, rates, np.random.default_rng(profile.seed))
    df = S.crew_days(profile, crews, days, sim, as_of)

    # The one driver whose cost is estimated from output: fatigue, or heat.
    driver = "heat" if profile.heat is not None else "fatigue"
    method = calibrate(df, driver, profile)
    est = method["estimated_per_point"] if method["applied"] else 0.0
    params = params_for(est, profile) if driver == "fatigue" else params_for(0.0, profile, heat_per_degree=est)
    true_params = (params_for(S.TRUE_FATIGUE_LOSS_PER_POINT, profile) if driver == "fatigue"
                   else params_for(0.0, profile, heat_per_degree=profile.heat.true_per_degree))
    cap = compute_capacity(df, params)
    cap["sick_absent"] = df["sick_absent"].to_numpy()
    cap["run_length"] = df["run_length"].to_numpy()
    for col in ("overtime_planned_h", "overtime_week_h", "backlog_saturday"):
        cap[col] = df[col].to_numpy()

    # The method check: the same history measured with the true slope.
    true_cap = compute_capacity(df, true_params)
    end = pd.Timestamp(as_of)
    est4, true4 = _totals(_period(cap, end, 28)), _totals(_period(true_cap, end, 28))
    method["capacity_ratio_estimated"] = est4["capacity_ratio"]
    method["capacity_ratio_true"] = true4["capacity_ratio"]

    month = pd.Timestamp(as_of) - pd.offsets.MonthBegin(1)
    month_label = month.strftime("%B")
    pulse = sim["pulse_response"].get(str(month.to_period("M")))

    windows = {k: window_summary(cap, crews, profile, end, n, profile.window_labels[k])
               for k, n in profile.windows.items()}
    if profile.heat is not None:
        found = heat_opportunities(cap, crews, profile, rates, params, end)
    elif profile.variant == "duty":
        found = duty_opportunities(cap, crews, profile, rates, params, end)
    elif profile.variant == "strain":
        found = strain_opportunities(cap, crews, profile, rates, params, end, month_label)
    else:
        found = opportunities(cap, crews, profile, rates, params, end, month_label)
    fc = forecast(crews, profile, rates, params, found)

    returning = set(days[sim["returning"]])
    measured = C.measure_actions(cap, crews, profile, end, price_past_actions(profile, crews, rates, params),
                                 profile.cost_per_hour_rand)
    drivers = {
        "absence": C.absence_section(cap, crews, profile, end, returning),
        "pulse": C.pulse_section(cap, crews, profile, end, sim, days),
    }
    if profile.heat is not None:
        drivers["heat"] = C.heat_section(cap, crews, profile, rates, params, found)
    elif profile.variant == "duty":
        drivers["fatigue"] = C.duty_section(cap, crews, profile, rates, params, end, found)
    elif profile.variant == "strain":
        drivers["fatigue"] = C.strain_section(cap, crews, profile, end, found)
    else:
        fatigue_opp = next((o for o in found if o["driver"] == "fatigue"), None)
        check = C.roster_check(cap, crews, end, fatigue_opp, fatigue_opp["after_fatigue_share"]) if fatigue_opp else None
        drivers["fatigue"] = C.fatigue_section(cap, crews, profile, end, found, check)
    queue = C.action_queue(found, measured, crews, C._groups_word(profile))
    for o in found:
        for k in ("scenario", "crew_ids", "after_fatigue_share", "after_fatigue_score", "group_label", "clinical"):
            o.pop(k, None)

    reportable = crews[crews["size"] >= THRESHOLD]
    notes = {
        "disruption": profile.disruption_note,
        "presenteeism": {"pulse_month": month_label, "response_rate": pulse,
                         "languages": profile.pulse_languages},
    }
    notes["heat" if profile.heat is not None else "fatigue"] = profile.fatigue_note
    if profile.absence_other_label:
        notes["absence_other"] = profile.absence_other_label
    return {
        "tenant": tenant,
        "name": profile.name,
        "synthetic": True,
        "as_of": as_of.isoformat(),
        "suppression_threshold": THRESHOLD,
        "cost_per_hour_rand": profile.cost_per_hour_rand,
        "cost_basis": profile.cost_basis,
        "output_label": profile.output_label,
        "target_ratio": profile.target_ratio,
        "sites": len(profile.sites),
        "crews": int(len(crews)),
        "crews_reportable": int(len(reportable)),
        "drivers_measured": measured_drivers(profile),
        "weather_source": ("modelled" if not (S.WEATHER_DIR / f"{profile.key}_wbgt.csv").exists() else "observed")
        if profile.heat is not None else None,
        "notes": notes,
        "windows": windows,
        "groups": groups(cap, crews, profile, end, month_label),
        "opportunities": found,
        "recoverable_hours_month": int(sum(o["recoverable_hours_month"] for o in found)),
        "action_horizon": profile.action_horizon_label,
        "forecast": fc,
        "drivers": drivers,
        "actions": queue,
        "recovered": measured,
        "method": method,
    }


def main(argv: list[str]) -> None:
    tenants = argv or list(S.PROFILES)
    for t in tenants:
        feed = build(t)
        path = OUT / f"capacity_feed.{t}.json"
        # allow_nan=False: a NaN in the feed is a bug, and it is not JSON.
        path.write_text(json.dumps(feed, indent=1, allow_nan=False) + "\n")
        w = feed["windows"]["four_weeks"]
        m = feed["method"]
        print(f"{t}: capacity {w['capacity_ratio']:.1%} over 4 weeks, {w['health_loss_hours']:,} h lost to health, "
              f"recoverable {feed['recoverable_hours_month']:,} h {feed['action_horizon']}. {m['driver'].capitalize()} slope true "
              f"{m['true_per_point']}, estimated {m['estimated_per_point']} {m['ci90']}"
              f"{'' if m['applied'] else ' (not applied)'}. Wrote {path.name}.")


if __name__ == "__main__":
    main(sys.argv[1:])
