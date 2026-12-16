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

AS_OF = date(2026, 12, 16)
HISTORY_DAYS = 350
FORECAST_DAYS = 14
HEATMAP_DAYS = 14
THRESHOLD = 5
FORECAST_DRAWS = 300
ACTION_DRAWS = 150
ACTION_HORIZON_DAYS = 28
N_BOOT = 200
RANGE = (10, 90)

WINDOWS = {"week": 7, "four_weeks": 28, "quarter": 91}
# Losses that can move from one day to the next, and how far above its
# fortnight level one must be (as a share of planned time) to explain a day.
DAILY_DRIVERS = ["absence", "fatigue"]
SPIKE = 0.004
WINDOW_LABELS = {"week": "This week", "four_weeks": "4 weeks", "quarter": "Quarter"}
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
    impairment = np.nan_to_num(np.clip(sim["impairment"], 0, 1))[None]
    presenteeism = (available - fatigue) * impairment
    remaining = available - fatigue - presenteeism
    disruption = np.minimum(sim["disruption"], np.clip(remaining, 0, None))
    effective = remaining - disruption
    planned = scheduled * shift + overtime
    zero = np.zeros_like(effective)
    return {"planned": planned, "effective": effective, "absence": absence, "fatigue": fatigue,
            "heat": zero, "presenteeism": presenteeism, "disruption": disruption}


# --- Calibration ---------------------------------------------------------------

def _fatigue_fit(d: pd.DataFrame) -> float:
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
        r = r - (np.bincount(codes, r, n) / counts)[codes]
        return float(r @ r)

    return float(minimize_scalar(sse, bounds=(0.0, 0.02), method="bounded",
                                 options={"xatol": 1e-7}).x)


def calibrate_fatigue(df: pd.DataFrame, seed: int = 7) -> dict:
    """Estimate the fatigue loss per score point from output.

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
        "excess": (df["fatigue_score"] - S.FATIGUE_REFERENCE).clip(lower=0),
    })
    d = d[(d["impaired"] - d["stop"] > 0) & (d["out"] > 0)].reset_index(drop=True)
    point = _fatigue_fit(d)

    rng = np.random.default_rng(seed)
    day_codes, _ = pd.factorize(d["period_date"])
    rows_by_day = [np.flatnonzero(day_codes == k) for k in range(day_codes.max() + 1)]
    boots = []
    for _ in range(N_BOOT):
        pick = rng.integers(0, len(rows_by_day), len(rows_by_day))
        boots.append(_fatigue_fit(d.iloc[np.concatenate([rows_by_day[k] for k in pick])]))
    lo, hi = np.quantile(boots, [0.05, 0.95])
    applied = bool(lo > 0)
    return {
        "true_per_point": S.TRUE_FATIGUE_LOSS_PER_POINT,
        "estimated_per_point": round(point, 5),
        "ci90": [round(float(lo), 5), round(float(hi), 5)],
        "applied": applied,
        "reference_score": S.FATIGUE_REFERENCE,
        "rows": int(len(d)),
    }


def params_for(per_point: float) -> CapacityParams:
    return CapacityParams(
        fatigue_loss_per_excess_h=0.0,
        fatigue_score_reference=S.FATIGUE_REFERENCE,
        fatigue_loss_per_score_point=per_point,
        fatigue_loss_cap=S.FATIGUE_LOSS_CAP,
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
            "disruption": st["losses"]["disruption"]["share"],
            "output_vs_plan": _share(g["output_actual"].sum(), g["output_target"].sum()),
            "output_unit": site.output_unit,
            "trend_points": round((st["capacity_ratio"] - sp["capacity_ratio"]) * 100, 1)
            if st["capacity_ratio"] is not None and sp["capacity_ratio"] is not None else None,
        })
    sites.sort(key=lambda s: s["capacity_ratio"] if s["capacity_ratio"] is not None else 1)
    return {
        "label": label,
        "start": (end - pd.Timedelta(days=days - 1)).date().isoformat(),
        "end": end.date().isoformat(),
        **t,
        "previous_capacity_ratio": p["capacity_ratio"],
        "trend_points": round((t["capacity_ratio"] - p["capacity_ratio"]) * 100, 1),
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


def _crew_story(c: dict, site_avg: dict, month_label: str) -> tuple[str, str]:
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
            rows.append({
                **base,
                "suppressed": False,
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
    sim = S.simulate(profile, crews, days, AS_OF, rates, np.random.default_rng(seed), scenario, draws)
    acc = capacity_arrays(sim, params)
    return acc, sim


def opportunities(cap: pd.DataFrame, crews: pd.DataFrame, profile: S.TenantProfile, rates: dict,
                  params: CapacityParams, end: pd.Timestamp, month_label: str) -> list:
    start = _next_monday(AS_OF)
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
    next_pulse = (pd.Timestamp(AS_OF) + pd.offsets.MonthBegin(2)).strftime("%B")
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
    horizon = pd.date_range(start=start, periods=ACTION_HORIZON_DAYS)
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
        horizon = pd.date_range(start=pd.Timestamp(a.start), periods=ACTION_HORIZON_DAYS)
        mask = np.isin(crews["crew_id"].to_numpy(), a.crew_ids(crews))
        sim_kw = dict(draws=ACTION_DRAWS)
        without = S.simulate(profile, crews, horizon, AS_OF, rates, np.random.default_rng(303), None,
                             exclude=frozenset({a.key}), **sim_kw)
        with_ = S.simulate(profile, crews, horizon, AS_OF, rates, np.random.default_rng(303), None, **sim_kw)
        hours_, rng_ = recovered_range(capacity_arrays(without, params), capacity_arrays(with_, params), mask)
        out[a.key] = {"hours": hours_, "range": rng_}
    return out


def _combined(found: list) -> S.Scenario:
    sc = S.Scenario(start=_next_monday(AS_OF))
    for o in found:
        s = o["scenario"]
        sc.pattern_swap.update(s.get("pattern_swap", {}))
        sc.wave_relief = max(sc.wave_relief, s.get("wave_relief", 0.0))
        sc.impairment_scale.update(s.get("impairment_scale", {}))
    return sc


def _driver_text(loss: str, site_key: str, day: pd.Timestamp, sim: dict, j: int, crews: pd.DataFrame,
                 profile: S.TenantProfile) -> tuple[str, str]:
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
    days = pd.date_range(start=pd.Timestamp(AS_OF) + pd.Timedelta(days=1), periods=FORECAST_DAYS)
    plan_acc, plan_sim = _sum_effective(profile, crews, days, rates, params, S.Scenario(), FORECAST_DRAWS, 202)
    act_acc, _ = _sum_effective(profile, crews, days, rates, params, _combined(found), FORECAST_DRAWS, 202)
    target = profile.target_ratio

    def series(acc, mask):
        eff = acc["effective"][:, mask, :].sum(axis=1)
        pln = acc["planned"][:, mask, :].sum(axis=1)
        ratio = np.where(pln > 0, eff / np.where(pln > 0, pln, 1), np.nan)
        lo, hi = np.nanpercentile(ratio, RANGE, axis=0)
        mean = eff.mean(axis=0) / pln.mean(axis=0)
        return [{"ratio": round(float(m), 4), "low": round(float(a), 4), "high": round(float(b), 4),
                 "planned_hours": round(_h(p))}
                for m, a, b, p in zip(mean, lo, hi, pln.mean(axis=0), strict=True)]

    sites = {"all": {"name": "All sites", "mask": np.ones(len(crews), dtype=bool)}}
    for s in profile.sites:
        sites[s.key] = {"name": s.name, "mask": (crews["site"] == s.key).to_numpy()}
    # Before the actions start the two scenarios are the same forecast. A
    # roster change shifts the random draws, so the days before it are copied
    # rather than drawn twice, and the toggle moves nothing it should not.
    before = np.asarray(days < pd.Timestamp(_next_monday(AS_OF)))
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
            if r >= target or pln[j] <= 0:
                continue
            # What pushes this day down: a loss well above its level across the
            # fortnight. Presenteeism comes from a monthly pulse, so it cannot
            # spike on a day, and a driver the tenant does not measure is never
            # the reason. A day with no such spike is the site's usual level.
            excess = {k: typical[k][j] - typical[k].mean() for k in DAILY_DRIVERS}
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
        "actions_from": _next_monday(AS_OF).isoformat(),
        "draws": FORECAST_DRAWS,
        "range_percentiles": list(RANGE),
    }


# --- The feed -----------------------------------------------------------------

def build(tenant: str = "base") -> dict:
    profile = S.PROFILES[tenant]
    rates = S.department_rates()
    crews = S.build_crews(profile, THRESHOLD)
    days = pd.date_range(end=pd.Timestamp(AS_OF), periods=HISTORY_DAYS)
    sim = S.simulate(profile, crews, days, AS_OF, rates, np.random.default_rng(profile.seed))
    df = S.crew_days(profile, crews, days, sim, AS_OF)

    method = calibrate_fatigue(df)
    params = params_for(method["estimated_per_point"] if method["applied"] else 0.0)
    cap = compute_capacity(df, params)
    cap["sick_absent"] = df["sick_absent"].to_numpy()
    cap["run_length"] = df["run_length"].to_numpy()

    # The method check: the same history measured with the true slope.
    true_cap = compute_capacity(df, params_for(S.TRUE_FATIGUE_LOSS_PER_POINT))
    end = pd.Timestamp(AS_OF)
    est4, true4 = _totals(_period(cap, end, 28)), _totals(_period(true_cap, end, 28))
    method["capacity_ratio_estimated"] = est4["capacity_ratio"]
    method["capacity_ratio_true"] = true4["capacity_ratio"]

    month = pd.Timestamp(AS_OF) - pd.offsets.MonthBegin(1)
    month_label = month.strftime("%B")
    pulse = sim["pulse_response"].get(str(month.to_period("M")))

    windows = {k: window_summary(cap, crews, profile, end, n, WINDOW_LABELS[k]) for k, n in WINDOWS.items()}
    found = opportunities(cap, crews, profile, rates, params, end, month_label)
    fc = forecast(crews, profile, rates, params, found)

    returning = set(days[sim["returning"]])
    fatigue_opp = next((o for o in found if o["driver"] == "fatigue"), None)
    check = C.roster_check(cap, crews, end, fatigue_opp, fatigue_opp["after_fatigue_share"]) if fatigue_opp else None
    measured = C.measure_actions(cap, crews, profile, end, price_past_actions(profile, crews, rates, params),
                                 profile.cost_per_hour_rand)
    drivers = {
        "absence": C.absence_section(cap, crews, profile, end, returning),
        "fatigue": C.fatigue_section(cap, crews, profile, end, found, check),
        "pulse": C.pulse_section(cap, crews, profile, end, sim, days),
    }
    queue = C.action_queue(found, measured, crews)
    for o in found:
        for k in ("scenario", "crew_ids", "after_fatigue_share", "group_label", "clinical"):
            o.pop(k, None)

    reportable = crews[crews["size"] >= THRESHOLD]
    return {
        "tenant": tenant,
        "name": profile.name,
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "suppression_threshold": THRESHOLD,
        "cost_per_hour_rand": profile.cost_per_hour_rand,
        "target_ratio": profile.target_ratio,
        "sites": len(profile.sites),
        "crews": int(len(crews)),
        "crews_reportable": int(len(reportable)),
        "drivers_measured": ["absence", "fatigue", "presenteeism", "disruption"],
        "notes": {
            "fatigue": profile.fatigue_note,
            "disruption": profile.disruption_note,
            "presenteeism": {"pulse_month": month_label, "response_rate": pulse},
        },
        "windows": windows,
        "groups": groups(cap, crews, profile, end, month_label),
        "opportunities": found,
        "recoverable_hours_month": int(sum(o["recoverable_hours_month"] for o in found)),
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
              f"recoverable {feed['recoverable_hours_month']:,} h a month. Fatigue slope true "
              f"{m['true_per_point']}, estimated {m['estimated_per_point']} {m['ci90']}"
              f"{'' if m['applied'] else ' (not applied)'}. Wrote {path.name}.")


if __name__ == "__main__":
    main(sys.argv[1:])
