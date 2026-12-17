"""The driver, action and recovered sections of the capacity feed.

Split from build_capacity_feeds.py, which assembles the feed. Everything here
reads the measured crew-day history (``cap``, from capacity.compute) and, where
a counterfactual is needed, runs the generator again with and without one
change. Crew and site level only, and nothing here describes a person.

- ``absence_section``, ``fatigue_section``, ``pulse_section``: the three driver
  pages.
- ``measure_actions``: what each past action returned, measured against
  comparison crews (a difference in differences, with crews frozen at the
  start), and confirmed only when its whole interval is above zero.
- ``action_queue``: the control centre's list, open proposals and past actions
  together, each with its expected recovery, how it will be measured and the
  checks it passed.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from capacity import synthetic as S

THRESHOLD = 5
FATIGUE_THRESHOLD = 0.025      # a crew losing more than this share to fatigue is flagged
MEASURE_DAYS = 90              # the window either side of an action's start
MIN_POST_DAYS = 28             # an action needs this long before its first read
N_BOOT = 300
# The owners whose actions sit with a clinical service, and that service.
CLINICAL_OWNERS = {"Occupational health": "occupational health", "Employee wellness": "the wellbeing service"}


def _h(minutes) -> float:
    return float(minutes) / 60.0


def _share(part, whole):
    return round(float(part) / float(whole), 4) if whole else None


def _window(cap: pd.DataFrame, end: pd.Timestamp, days: int) -> pd.DataFrame:
    start = end - pd.Timedelta(days=days - 1)
    return cap[(cap["period_date"] >= start) & (cap["period_date"] <= end)]


def _groups_word(profile) -> str:
    """What the tenant's groups are called, in a sentence: crews, route groups, teams."""
    return getattr(profile, "group_prefix", "Crew").lower() + "s"


def _reportable(crews: pd.DataFrame) -> pd.DataFrame:
    return crews[crews["size"] >= THRESHOLD]


# --- Absence -------------------------------------------------------------------

def absence_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, end: pd.Timestamp, returning) -> dict:
    last28 = _window(cap, end, 28)
    hist = _window(cap, end, 91)
    planned = last28["planned_minutes"].sum()
    absent = (last28["scheduled_headcount"] - last28["present_headcount"]).clip(lower=0).sum()

    # Weekly absence share by site, last 13 weeks.
    weeks = pd.date_range(end=end, periods=13, freq="7D")
    series = []
    for s in profile.sites:
        g = hist[hist["site"] == s.key]
        vals = []
        for w in weeks:
            wk = g[(g["period_date"] > w - pd.Timedelta(days=7)) & (g["period_date"] <= w)]
            vals.append(_share(wk["absence_minutes"].sum(), wk["planned_minutes"].sum()))
        series.append({"site": s.name, "values": vals})

    # Weekday pattern and the return after a public holiday, over the quarter.
    wd = hist.assign(weekday=hist["period_date"].dt.weekday)
    by_day = wd.groupby("weekday")[["absence_minutes", "planned_minutes"]].sum()
    weekday = [_share(by_day.loc[i, "absence_minutes"], by_day.loc[i, "planned_minutes"]) if i in by_day.index
               else None for i in range(7)]
    year = cap.assign(ret=cap["period_date"].isin(returning), weekday=cap["period_date"].dt.weekday)
    work = year[year["weekday"] < 5]
    ret = work[work["ret"]]
    usual = work[~work["ret"]]
    return_uplift = (_share(ret["absence_minutes"].sum(), ret["planned_minutes"].sum()) or 0) / \
        (_share(usual["absence_minutes"].sum(), usual["planned_minutes"].sum()) or 1) - 1

    # Groups whose absence rose most: site by unit where a site has units,
    # otherwise site by roster pattern. Reportable crews only.
    rep = _reportable(crews).copy()
    rep["group"] = np.where(rep["unit"].notna(), rep["site_name"] + " · " + rep["unit"].fillna("") + " " + _groups_word(profile),
                            rep["site_name"] + " · " + rep["pattern"].map(S.PATTERN_NAMES).str.lower())
    keyed = cap.merge(rep[["crew_id", "group"]], on="crew_id")
    recent = _window(keyed, end, 21)
    before = keyed[(keyed["period_date"] <= end - pd.Timedelta(days=21))
                   & (keyed["period_date"] > end - pd.Timedelta(days=77))]
    r = recent.groupby("group")[["absence_minutes", "planned_minutes"]].sum()
    b = before.groupby("group")[["absence_minutes", "planned_minutes"]].sum()
    crews_in = rep.groupby("group").size()
    rising = []
    for gname in r.index.intersection(b.index):
        now = r.loc[gname, "absence_minutes"] / r.loc[gname, "planned_minutes"]
        then = b.loc[gname, "absence_minutes"] / b.loc[gname, "planned_minutes"]
        rising.append({"group": gname, "crews": int(crews_in[gname]), "now": round(float(now), 4),
                       "before": round(float(then), 4), "rise_points": round(float(now - then) * 100, 1)})
    rising.sort(key=lambda x: -x["rise_points"])

    return {
        "hours": round(_h(last28["absence_minutes"].sum())),
        "share": _share(last28["absence_minutes"].sum(), planned),
        "sick_share": _share(last28["sick_absent"].sum(), absent),
        "monday_uplift": round(float(weekday[0] / np.mean([w for w in weekday[1:5] if w]) - 1), 3)
        if weekday[0] else None,
        "return_uplift": round(float(return_uplift), 3),
        "weeks": [w.date().isoformat() for w in weeks],
        "by_site": series,
        "weekday": weekday,
        "rising": [x for x in rising if x["rise_points"] > 0][:5],
    }


# --- Fatigue -------------------------------------------------------------------

def _runs(pattern: str) -> int:
    c = S.PATTERNS[pattern].cycle
    best = cur = 0
    for v in c + c:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return min(best, len(c))


def _on_share(pattern: str) -> float:
    c = S.PATTERNS[pattern].cycle
    return sum(c) / len(c)


def fatigue_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, end: pd.Timestamp, found: list,
                    roster_check: dict | None) -> dict:
    last28 = _window(cap, end, 28)
    rep = _reportable(crews)
    lr = last28[last28["crew_id"].isin(rep["crew_id"])]
    planned = last28["planned_minutes"].sum()

    per_crew = lr.groupby("crew_id")[["fatigue_minutes", "planned_minutes"]].sum()
    per_crew = per_crew["fatigue_minutes"] / per_crew["planned_minutes"]
    over = int((per_crew > FATIGUE_THRESHOLD).sum())

    # Loss per shift by consecutive night, from the quarter's night shifts.
    q = _window(cap, end, 91)
    nights = q[q["crew_id"].isin(crews.loc[crews["pattern"].map(lambda k: S.PATTERNS[k].night), "crew_id"])]
    nights = nights[nights["available_minutes"] > 0]
    curve = []
    for n, g in nights.groupby("run_length"):
        if n >= 1 and len(g) >= 10:
            curve.append({"night": int(n), "loss": round(float(g["fatigue_minutes"].sum() / g["available_minutes"].sum()), 4),
                          "shifts": int(len(g))})

    patterns = []
    for key, g in rep.groupby("pattern"):
        pat = S.PATTERNS[key]
        lp = lr[lr["crew_id"].isin(g["crew_id"])]
        patterns.append({
            "pattern": S.PATTERN_NAMES[key],
            "crews": int(len(g)),
            "short_rests": round(pat.short_rests_28d, 1),
            "late_finishes": 0.85 if pat.night else 0.10,
            "longest_run": _runs(key),
            "fatigue_loss": _share(lp["fatigue_minutes"].sum(), lp["planned_minutes"].sum()),
        })
    patterns.sort(key=lambda p: -(p["fatigue_loss"] or 0))

    longest = rep.assign(run=rep["pattern"].map(_runs))
    longest = longest[longest["pattern"].map(lambda k: S.PATTERNS[k].night)]
    top = longest[longest["run"] == longest["run"].max()]

    return {
        "hours": round(_h(last28["fatigue_minutes"].sum())),
        "share": _share(last28["fatigue_minutes"].sum(), planned),
        "planned_hours": round(_h(planned)),
        "crews_over_threshold": over,
        "crews_reportable": int(len(rep)),
        "threshold": FATIGUE_THRESHOLD,
        "short_rests_28d": int(round(rep["pattern"].map(lambda k: S.PATTERNS[k].short_rests_28d).sum())),
        "longest_night_run": int(top["run"].max()) if len(top) else 0,
        "longest_run_crews": f"{top['site_name'].iloc[0]} crews " + " and ".join(top["crew"].str.replace("Crew ", "", regex=False))
        if len(top) else None,
        "curve": curve,
        "patterns": patterns,
        "roster_check": roster_check,
    }


def roster_check(cap: pd.DataFrame, crews: pd.DataFrame, end: pd.Timestamp, opportunity: dict,
                 after_fatigue_share: float) -> dict:
    """Now against proposed, for the fatigue opportunity's crews."""
    ids = list(opportunity["scenario"]["pattern_swap"])
    target = crews[crews["crew_id"].isin(ids)]
    new = next(iter(opportunity["scenario"]["pattern_swap"].values()))
    lr = _window(cap, end, 28)
    lr = lr[lr["crew_id"].isin(ids)]
    now_key = target["pattern"].mode().iloc[0]
    # Keeping every night covered: crews needed rise with the share of nights each works less.
    need = len(target) * (np.mean([_on_share(k) for k in target["pattern"]]) / _on_share(new))
    extra = max(0, math.ceil(need - len(target) - 1e-9))
    return {
        "group": opportunity["group_label"],
        "crews": int(len(target)),
        "now": {"pattern": S.PATTERN_NAMES[now_key],
                "short_rests": round(float(target["pattern"].map(lambda k: S.PATTERNS[k].short_rests_28d).mean()), 1),
                "longest_run": int(target["pattern"].map(_runs).max()),
                "fatigue_loss": _share(lr["fatigue_minutes"].sum(), lr["planned_minutes"].sum())},
        "proposed": {"pattern": S.PATTERN_NAMES[new],
                     "short_rests": S.PATTERNS[new].short_rests_28d,
                     "longest_run": _runs(new),
                     "fatigue_loss": round(after_fatigue_share, 4)},
        "extra_crews_needed": extra,
        "recoverable_hours_month": opportunity["recoverable_hours_month"],
    }


# --- Pulse ---------------------------------------------------------------------

def pulse_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, end: pd.Timestamp, sim: dict,
                  days: pd.DatetimeIndex) -> dict:
    rep = _reportable(crews)
    months = pd.PeriodIndex(days, freq="M")
    latest = months[-1]
    month_list = sorted(set(months))[-6:]
    trend = []
    for m in month_list:
        g = cap[pd.PeriodIndex(cap["period_date"], freq="M") == m]
        trend.append({"month": m.strftime("%b"), "share": _share(g["presenteeism_minutes"].sum(), g["planned_minutes"].sum())})

    j = np.flatnonzero(months == latest)[0]
    rep_mask = np.isin(crews["crew_id"].to_numpy(), rep["crew_id"].to_numpy())
    reported = int(np.sum(~np.isnan(sim["impairment"][rep_mask, j])))
    people = int(rep["size"].sum())
    rate = sim["pulse_response"].get(str(latest))

    g = cap[pd.PeriodIndex(cap["period_date"], freq="M") == latest]
    by_site = []
    causes = None
    mix_minutes, planned_all = {}, 0.0
    for s in profile.sites:
        gs = g[(g["site"] == s.key) & g["crew_id"].isin(rep["crew_id"])]
        total = _share(gs["presenteeism_minutes"].sum(), gs["planned_minutes"].sum()) or 0
        mix = profile.pulse_causes.get(s.key, {})
        causes = causes or list(mix)
        by_site.append({"site": s.name, "total": round(total, 4),
                        "causes": {c: round(total * mix.get(c, 0), 4) for c in causes}})
        planned_all += float(gs["planned_minutes"].sum())
        for c in causes:
            mix_minutes[c] = mix_minutes.get(c, 0.0) + float(gs["presenteeism_minutes"].sum()) * mix.get(c, 0)
    by_site.sort(key=lambda r: -r["total"])
    weights = {s.key: int(rep.loc[rep["site"] == s.key, "size"].sum()) for s in profile.sites}
    unwell = sum(profile.worked_unwell.get(k, 0) * w for k, w in weights.items()) / max(sum(weights.values()), 1)
    # Where groups are too small for 5 answers each, the pulse is reported by site.
    sites_reported = None
    if profile.pulse_level == "site":
        site_codes = crews["site"].to_numpy()
        sites_reported = int(len({site_codes[i] for i in np.flatnonzero(rep_mask & ~np.isnan(sim["impairment"][:, j]))}))
    return {
        "level": profile.pulse_level,
        "sites_reported": sites_reported,
        "sites": len(profile.sites),
        "month": latest.strftime("%B"),
        "answered": int(round(people * (rate or 0))),
        "people": people,
        "response_rate": rate,
        "crews_reported": reported,
        "crews_reportable": int(len(rep)),
        "share": trend[-1]["share"],
        "trend": trend,
        "causes": causes or [],
        "by_site": by_site,
        # The whole tenant's mix: each cause's share of planned hours, largest first.
        "mix": sorted(({"cause": c, "share": _share(m, planned_all)} for c, m in mix_minutes.items()),
                      key=lambda r: -(r["share"] or 0)),
        "worked_unwell": round(unwell, 3),
    }


# --- Actions: measurement and the queue ----------------------------------------

def _did(cap: pd.DataFrame, target: list, comparison: list, start: pd.Timestamp, end: pd.Timestamp,
         rng: np.random.Generator, numerator: str = "effective_minutes") -> dict:
    pre = cap[(cap["period_date"] < start) & (cap["period_date"] >= start - pd.Timedelta(days=MEASURE_DAYS))]
    post_end = min(end, start + pd.Timedelta(days=MEASURE_DAYS))
    post = cap[(cap["period_date"] >= start) & (cap["period_date"] <= post_end)]

    def sums(frame, ids):
        g = frame[frame["crew_id"].isin(ids)].groupby("crew_id")[[numerator, "planned_minutes"]].sum()
        return g.reindex(ids).fillna(0.0).to_numpy()

    tp, tq, cp, cq = sums(pre, target), sums(post, target), sums(pre, comparison), sums(post, comparison)

    def est(ti, ci):
        r = lambda a: a[:, 0].sum() / a[:, 1].sum()  # noqa: E731
        return (r(tq[ti]) - r(tp[ti])) - (r(cq[ci]) - r(cp[ci]))

    point = est(np.arange(len(target)), np.arange(len(comparison)))
    boots = [est(rng.integers(0, len(target), len(target)), rng.integers(0, len(comparison), len(comparison)))
             for _ in range(N_BOOT)]
    lo, hi = np.quantile(boots, [0.05, 0.95])
    post_days = (post_end - start).days + 1
    planned_month = tq[:, 1].sum() / post_days * 30
    return {"points": point, "lo": lo, "hi": hi, "planned_month_minutes": planned_month, "post_days": post_days,
            "post_planned_minutes": tq[:, 1].sum()}


def _monthly(cap: pd.DataFrame, ids: list, months: list) -> list:
    g = cap[cap["crew_id"].isin(ids)]
    per = g.groupby(pd.PeriodIndex(g["period_date"], freq="M"))[["effective_minutes", "planned_minutes"]].sum()
    return [_share(per.loc[m, "effective_minutes"], per.loc[m, "planned_minutes"]) if m in per.index else None
            for m in months]


def measure_actions(cap: pd.DataFrame, crews: pd.DataFrame, profile, end: pd.Timestamp, expected: dict,
                    cost_per_hour: float, seed: int = 31) -> dict:
    rng = np.random.default_rng(seed)
    targeted = {cid for a in profile.past_actions for cid in a.crew_ids(crews)}
    rep = _reportable(crews)
    out, series = [], None
    for a in profile.past_actions:
        start = pd.Timestamp(a.start)
        target = [c for c in a.crew_ids(crews) if c in set(rep["crew_id"])]
        dept = crews.loc[crews["crew_id"].isin(target), "department"].iloc[0]
        comparison = rep[(rep["department"] == dept) & ~rep["crew_id"].isin(targeted)]["crew_id"].tolist()
        site = next(s.name for s in profile.sites if s.key == a.site)
        row = {"key": a.key, "title": a.title, "driver": a.driver, "site": site, "start": a.start,
               "crews": len(target), "comparison_crews": len(comparison), "change": a.change,
               "owner": a.owner, "expected_hours_month": expected[a.key]["hours"],
               "expected_range": expected[a.key]["range"]}
        if (end - start).days + 1 < MIN_POST_DAYS:
            row.update({"result": "Measuring",
                        "first_read": (start + pd.Timedelta(days=30)).date().isoformat()})
            out.append(row)
            continue
        # For a heat tenant, an action that does not target heat is measured
        # with the modelled heat loss added back: comparison crews often work
        # another ranch, and its weather would otherwise be read as the
        # action's effect. Heat loss comes from measured WBGT, so this removes
        # weather, not the action.
        numerator = "effective_minutes"
        if profile.heat is not None and a.driver != "heat":
            numerator = "effective_ex_heat"
            cap = cap.assign(effective_ex_heat=cap["effective_minutes"] + cap["heat_minutes"])
        d = _did(cap, target, comparison, start, end, rng, numerator)
        month = d["planned_month_minutes"]

        def h(x, month=month):
            return int(round(_h(x * month), -1))
        confirmed = d["lo"] > 0
        # Confirmed only when the whole interval is above zero; worse when the
        # whole interval is below it; inconclusive otherwise.
        row.update({
            "result": "Confirmed" if confirmed else ("Worse" if d["hi"] < 0 else "Inconclusive"),
            "difference_points": round(d["points"] * 100, 2),
            "measured_hours_month": h(d["points"]),
            "measured_range": [h(d["lo"]), h(d["hi"])],
            "recovered_hours": int(round(_h(d["points"] * d["post_planned_minutes"]), -1)) if confirmed else 0,
            "post_days": d["post_days"],
        })
        out.append(row)
        if confirmed and (series is None or d["points"] > series["difference"]):
            months = pd.period_range(start - pd.DateOffset(months=3), end, freq="M")
            # Leave out the months before any data, such as the months before a season.
            t_m, c_m = _monthly(cap, target, list(months)), _monthly(cap, comparison, list(months))
            first = next(i for i, (x, y) in enumerate(zip(t_m, c_m, strict=True)) if x is not None or y is not None)
            months = months[first:]
            series = {"key": a.key, "title": a.title, "difference": d["points"],
                      "months": [m.strftime("%b") for m in months],
                      "start_month": start.strftime("%b"),
                      "target": _monthly(cap, target, list(months)),
                      "comparison": _monthly(cap, comparison, list(months)),
                      "target_label": f"{site} ({len(target)} {_groups_word(profile)})",
                      "comparison_label": f"{len(comparison)} comparison {_groups_word(profile)} in the same department"}
    confirmed = [r for r in out if r["result"] == "Confirmed"]
    recovered = sum(r["recovered_hours"] for r in confirmed)
    measuring = [r for r in out if r["result"] == "Measuring"]
    if series:
        series.pop("difference")
    return {
        "since": profile.past_actions[0].start if profile.past_actions else None,
        "hours_recovered": recovered,
        "value_rand": round(recovered * cost_per_hour),
        "measured": len(out) - len(measuring),
        "confirmed": len(confirmed),
        "inconclusive": sum(r["result"] == "Inconclusive" for r in out),
        "worse": sum(r["result"] == "Worse" for r in out),
        "measuring": len(measuring),
        "first_read": measuring[0]["first_read"] if measuring else None,
        "actions": out,
        "series": series,
    }


def action_queue(found: list, measured: dict, crews: pd.DataFrame, groups: str = "crews") -> list:
    """The control centre's list: open proposals first, then past actions."""
    rep = set(_reportable(crews)["crew_id"])
    size = crews.set_index("crew_id")["size"]
    queue = []
    for o in found:
        ids = o["crew_ids"]
        queue.append({
            "key": o["key"], "status": "Waiting for approval", "driver": o["driver"], "site": o["site_name"],
            "title": o["action"], "why": o["title"], "change": o["action"],
            "crews": o["crews"], "owner": o["owner"],
            "expected_hours_month": o["recoverable_hours_month"], "expected_range": o["recoverable_range"],
            "measured_by": f"Capacity of these {groups} against comparison {groups} in the same department, "
                           f"with {groups} fixed at the start; first read 30 days after the change.",
            "checks": {"crews_only": True,
                       "min_group": bool(ids) and all(c in rep and size[c] >= THRESHOLD for c in ids),
                       "clinical": o.get("clinical", "none")},
        })
    for a in measured["actions"]:
        status = {"Measuring": "Measuring"}.get(a["result"], "Measured")
        queue.append({
            "key": a["key"], "status": status, "result": a["result"], "driver": a["driver"], "site": a["site"],
            "title": a["title"], "why": None, "change": a["change"], "crews": a["crews"], "owner": a["owner"],
            "start": a["start"], "expected_hours_month": a["expected_hours_month"],
            "expected_range": a["expected_range"],
            "measured_hours_month": a.get("measured_hours_month"), "measured_range": a.get("measured_range"),
            "first_read": a.get("first_read"),
            "measured_by": f"Capacity of these {groups} against {a['comparison_crews']} comparison {groups} in the same "
                           f"department, with {groups} fixed at the start.",
            "checks": {"crews_only": True, "min_group": True,
                       "clinical": CLINICAL_OWNERS.get(a["owner"], "none")},
        })
    return queue


# --- Heat ----------------------------------------------------------------------

def _ranch_name(key: str) -> str:
    return key.replace("ranch-", "Ranch ").title() if key else key


def _clock(h: float) -> str:
    return f"{int(h):02d}:{int(round((h % 1) * 60)):02d}"


def heat_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, rates: dict, params, found: list) -> dict:
    """The heat page: the week's outlook by ranch, the hottest day hour by
    hour with both shift windows, and the crews still acclimatizing."""
    H = profile.heat
    slope = params.heat_loss_per_degree
    as_of = pd.Timestamp(profile.as_of)
    week = pd.date_range(start=as_of + pd.Timedelta(days=1), periods=7)
    sim = S.simulate(profile, crews, week, profile.as_of, rates, np.random.default_rng(404))
    sites = {x.key: x for x in profile.sites}
    rep = crews["size"].to_numpy() >= THRESHOLD
    outdoor = crews["site"].map(lambda k: not sites[k].indoor).to_numpy()
    ranch_of = crews["site"].map(lambda k: sites[k].ranch).to_numpy()
    share = np.clip(sim["heat_excess"] * slope * sim["heat_sensitivity"], 0, H.cap)
    sched = sim["scheduled"]

    def loss(mask, j):
        w = sched[mask, j]
        return round(float((share[mask, j] * w).sum() / w.sum()), 4) if w.sum() else None

    outlook = {}
    for ranch, wx in sim["weather"].items():
        mask = rep & outdoor & (ranch_of == ranch)
        outlook[ranch] = [{"date": d.date().isoformat(), "max_c": round(float(wx["daily"][j]), 2), "loss": loss(mask, j)}
                          for j, d in enumerate(week)]
    focus = max(outlook, key=lambda r: sum(x["loss"] or 0 for x in outlook[r]))
    days = outlook[focus]
    j = int(np.argmax([x["max_c"] for x in days]))
    hourly = sim["weather"][focus]["hourly"][j:j + 1]
    mask = rep & outdoor & (ranch_of == focus) & (sched[:, j] > 0)

    # Early start on that day for the same crews, from the same weather.
    early_excess = H.shift_excess(hourly, H.early_start_h, H.early_hours)[0]
    sens = sim["heat_sensitivity"][mask, j]
    w = sched[mask, j]
    loss_early = float((np.clip(early_excess * slope * sens, 0, H.cap) * w).sum() / w.sum()) if w.sum() else None

    t = np.arange(H.standard_start_h, H.standard_start_h + H.standard_hours, 0.25)
    vals = np.interp(t, np.arange(24), hourly[0])
    hot = t[vals >= 29.44]
    days_in = sim["days_in_season"][:, 0]
    groups = [("Joined this week", "1 to 5", days_in <= 5, "Start at 20% of a full shift, adding 20% a day"),
              ("Weeks 2 and 3", "6 to 20", (days_in > 5) & (days_in <= 20), "Full shifts on the early start"),
              ("Seasoned", "Over 20", days_in > 20, "Full shifts on the early start")]
    started = sim["on"].any(axis=1) | (days_in >= 1)
    return {
        "focus_ranch": _ranch_name(focus),
        "threshold_c": H.threshold_c,
        "outlook": [{"ranch": _ranch_name(r), "days": v} for r, v in sorted(outlook.items())],
        "focus_days": days,
        "hottest": {
            "date": days[j]["date"],
            "max_c": days[j]["max_c"],
            "loss_standard": days[j]["loss"],
            "loss_early": round(loss_early, 4) if loss_early is not None else None,
            "hours_above_85": round(float(len(hot) * 0.25), 2),
            "above_from": _clock(hot.min()) if len(hot) else None,
            "above_to": _clock(hot.max() + 0.25) if len(hot) else None,
            "crews_acclimatizing": int(((sim["days_in_season"][:, j] <= 5) & rep & outdoor & (sched[:, j] > 0)).sum()),
            "hourly": [{"hour": h, "c": round(float(hourly[0][h]), 2)} for h in range(4, 18)],
        },
        "windows": {
            "standard": f"{_clock(H.standard_start_h)} to {_clock(H.standard_start_h + H.standard_hours)}",
            "early": f"{_clock(H.early_start_h)} to {_clock(H.early_start_h + H.early_hours)}",
            "standard_start": H.standard_start_h, "standard_hours": H.standard_hours,
            "early_start": H.early_start_h, "early_hours": H.early_hours,
        },
        "acclimatization": [
            {"group": g, "days": d, "crews": int((m & rep & started).sum()), "plan": plan,
             "breaks": "Rest, shade and water every hour"}
            for g, d, m, plan in groups
        ],
    }


# --- Hours of service (driving) ----------------------------------------------------

def _events(frame: pd.DataFrame) -> float | None:
    worked = frame[frame["planned_minutes"] > 0]
    if not len(worked):
        return None
    return round(float(S.events_per_1000km(worked["fatigue_score"]).mean()), 2)


def duty_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, rates: dict, params, end: pd.Timestamp,
                 found: list) -> dict:
    """The hours-of-service page: duty length, rest between duties, night
    duty and sleep apnoea screening, by depot and by duty pattern, with the
    pairing check for the night proposal. Route groups, never drivers."""
    last28 = _window(cap, end, 28)
    rep = _reportable(crews)
    lr = last28.merge(rep[["crew_id", "pattern", "site", "size"]], on="crew_id", suffixes=("", "_c"))
    planned = last28["planned_minutes"].sum()
    pat = lambda k: S.PATTERNS[k]  # noqa: E731
    night_share = lambda g: float((g.loc[g["pattern"].map(lambda k: pat(k).night), "planned_minutes"].sum() * 0.8)  # noqa: E731
                                  / g["planned_minutes"].sum()) if g["planned_minutes"].sum() else None
    long_share = lambda g: float(g.loc[g["pattern"].map(lambda k: (pat(k).duty_hours or 0) > 13), "scheduled_headcount"].sum()  # noqa: E731
                                 / g["scheduled_headcount"].sum()) if g["scheduled_headcount"].sum() else None
    rests = lambda c: int(round((c["size"] * c["pattern"].map(lambda k: pat(k).short_rests_28d)).sum()))  # noqa: E731
    sizes = {x.key: int(rep.loc[rep["site"] == x.key, "size"].sum()) for x in profile.sites}
    screened = 1 - sum(x.unscreened * sizes[x.key] for x in profile.sites) / max(sum(sizes.values()), 1)

    day = lr[lr["pattern"] == "day_route"]
    ref = float(day["fatigue_score"].mean()) if len(day) else S.FATIGUE_REFERENCE + 5
    curve = [{"hour": n, "events": round(float(S.events_per_1000km(ref + S.HOUR_POINTS * max(0, n - 10))), 2)}
             for n in range(1, 15)]

    by_depot = []
    for x in profile.sites:
        g = lr[lr["site"] == x.key]
        by_depot.append({
            "depot": x.name.split(" ·")[0], "drivers": sizes[x.key],
            "duties_over_13h": round(long_share(g), 3) if long_share(g) is not None else None,
            "short_rests": rests(rep[rep["site"] == x.key]),
            "night_duty": round(night_share(g), 3) if night_share(g) is not None else None,
            "screened": round(1 - x.unscreened, 2),
            "fatigue_loss": _share(g["fatigue_minutes"].sum(), g["planned_minutes"].sum()),
        })
    by_depot.sort(key=lambda r: -(r["fatigue_loss"] or 0))

    patterns = []
    for key, g in lr.groupby("pattern"):
        patterns.append({"pattern": S.PATTERN_NAMES.get(key, key), "crews": int(rep["pattern"].eq(key).sum()),
                         "fatigue_loss": _share(g["fatigue_minutes"].sum(), g["planned_minutes"].sum()),
                         "events": _events(g)})
    patterns.sort(key=lambda p: p["fatigue_loss"] or 0)

    check = None
    opp = next((o for o in found if o.get("key") == "open-fatigue-pairings"), None)
    if opp:
        ids = opp["crew_ids"]
        t = rep[rep["crew_id"].isin(ids)]
        g = lr[lr["crew_id"].isin(ids)]
        new = next(iter(opp["scenario"]["pattern_swap"].values()))
        on_now = np.mean([sum(pat(k).cycle) / len(pat(k).cycle) for k in t["pattern"]])
        on_new = sum(pat(new).cycle) / len(pat(new).cycle)
        extra_groups = len(t) * (on_now / on_new - 1)
        check = {
            "group": opp["group_label"],
            "crews": int(len(t)),
            "now": {"rests_week": round(float(t["pattern"].map(lambda k: pat(k).short_rests_28d).sum() / 4), 1),
                    "nights_in_a_row": max(_run(k) for k in t["pattern"]),
                    "events": _events(g),
                    "fatigue_loss": _share(g["fatigue_minutes"].sum(), g["planned_minutes"].sum())},
            "proposed": {"rests_week": round(pat(new).short_rests_28d * len(t) / 4, 1),
                         "nights_in_a_row": _run(new),
                         "events": round(float(S.events_per_1000km(opp["after_fatigue_score"])), 2),
                         "fatigue_loss": round(opp["after_fatigue_share"], 4)},
            "relief_drivers": int(math.ceil(extra_groups * float(t["size"].mean()) - 1e-9)),
            "recoverable_hours_month": opp["recoverable_hours_month"],
        }

    return {
        "variant": "duty-hours",
        "hours": round(_h(last28["fatigue_minutes"].sum())),
        "share": _share(last28["fatigue_minutes"].sum(), planned),
        "planned_hours": round(_h(planned)),
        "short_rests_28d": rests(rep),
        "night_duty": round(night_share(lr), 3),
        "screened": round(screened, 2),
        "curve": curve,
        "by_depot": by_depot,
        "patterns": patterns,
        "pairing_check": check,
    }


def _run(key: str) -> int:
    return _runs(key)


# --- Workload strain (office teams) ----------------------------------------------

STRAIN_BINS = [(0, 1.5, "Under 1.5 h"), (1.5, 2.5, "1.5 to 2.5 h"), (2.5, 4, "2.5 to 4 h"), (4, 6, "4 to 6 h"),
               (6, 99, "Over 6 h")]


def strain_section(cap: pd.DataFrame, crews: pd.DataFrame, profile, end: pd.Timestamp, found: list) -> dict:
    """The workload strain page: overtime, backlog Saturdays and long night
    runs, by function, from schedules and overtime records only. Teams, never
    people, and no keystroke, screen, email or calendar data."""
    last28 = _window(cap, end, 28)
    rep = _reportable(crews)
    lr = last28[last28["crew_id"].isin(rep["crew_id"])].merge(rep[["crew_id", "pattern", "size"]], on="crew_id")
    planned = last28["planned_minutes"].sum()
    night = lambda k: S.PATTERNS[k].night  # noqa: E731

    # Each team's weekly overtime per person, averaged over its worked days.
    team = lr.groupby("crew_id").agg(ot=("overtime_week_h", "mean"), strain=("fatigue_minutes", "sum"),
                                     planned=("planned_minutes", "sum"), run=("run_length", "max"))
    team = team.join(rep.set_index("crew_id")[["site", "size", "pattern"]])

    def weighted_ot(t: pd.DataFrame) -> float | None:
        return round(float((t["ot"] * t["size"]).sum() / t["size"].sum()), 1) if len(t) else None

    # The curve reads day teams only, so a night run's strain is not counted
    # as overtime's; night runs have their own check below.
    day_teams = team[~team["pattern"].map(night)]
    curve = []
    for lo, hi, label in STRAIN_BINS:
        t = day_teams[(day_teams["ot"] >= lo) & (day_teams["ot"] < hi)]
        curve.append({"label": label, "teams": int(len(t)),
                      "share": _share(t["strain"].sum(), t["planned"].sum()) if len(t) else None})

    sats = lr[lr["backlog_saturday"].astype(bool)].groupby("site")["period_date"].nunique()
    by_function = []
    for x in profile.sites:
        t = team[team["site"] == x.key]
        g = lr[lr["site"] == x.key]
        is_night = bool(len(t)) and bool(t["pattern"].map(night).all())
        by_function.append({
            "function": x.name,
            "teams": int(len(t)),
            "people": int(t["size"].sum()),
            "overtime_week_h": weighted_ot(t),
            "saturdays": int(sats.get(x.key, 0)),
            "longest_run": int(t["run"].max()) if len(t) else None,
            "run_unit": "nights" if is_night else "days",
            "strain_loss": _share(g["fatigue_minutes"].sum(), g["planned_minutes"].sum()),
        })
    by_function.sort(key=lambda r: -(r["strain_loss"] or 0))

    nights = team[team["pattern"].map(night)]
    over = nights[nights["run"] > profile.night_free_run]
    top_sats = (next(s.name for s in profile.sites if s.key == sats.idxmax()), int(sats.max())) if len(sats) else None

    check = None
    opp = next((o for o in found if o.get("key") == "open-strain-nights"), None)
    if opp:
        swap = opp["scenario"]["pattern_swap"]
        ids = sorted(swap)
        t = rep[rep["crew_id"].isin(ids)]
        g = lr[lr["crew_id"].isin(ids)]
        new = next(iter(swap.values()))
        on = lambda k: sum(S.PATTERNS[k].cycle) / len(S.PATTERNS[k].cycle)  # noqa: E731
        extra = len(t) * (float(np.mean([on(k) for k in t["pattern"]])) / on(new) - 1)
        site_teams = team[team["site"] == opp["site"]]
        dept = next(s.department for s in profile.sites if s.key == opp["site"])
        # cross-trained from the day function in the same department with the most teams
        day_sites = [s for s in profile.sites if s.department == dept and s.key != opp["site"]]
        source = max(day_sites, key=lambda s: s.crews).name if day_sites else None
        check = {
            "group": opp["group_label"],
            "crews": int(len(site_teams)),
            "now": {"pattern": S.PATTERN_NAMES[t["pattern"].iloc[0]],
                    "over_free_run": int((site_teams["run"] > profile.night_free_run).sum()),
                    "strain_loss": _share(lr.loc[lr["site"] == opp["site"], "fatigue_minutes"].sum(),
                                          lr.loc[lr["site"] == opp["site"], "planned_minutes"].sum()),
                    "moved_strain_loss": _share(g["fatigue_minutes"].sum(), g["planned_minutes"].sum())},
            "proposed": {"pattern": S.PATTERN_NAMES[new], "over_free_run": 0,
                         "moved_strain_loss": round(opp["after_fatigue_share"], 4)},
            "relief_teams": int(math.ceil(extra - 1e-9)) if extra > 0 else 0,
            "relief_from": source,
            "recoverable_hours_month": opp["recoverable_hours_month"],
        }

    return {
        "variant": "strain",
        "hours": round(_h(last28["fatigue_minutes"].sum())),
        "share": _share(last28["fatigue_minutes"].sum(), planned),
        "planned_hours": round(_h(planned)),
        "overtime_week_h": weighted_ot(team),
        "backlog_saturdays": {"function": top_sats[0], "count": top_sats[1]} if top_sats else None,
        "night_teams": {"over": int(len(over)), "total": int(len(nights)), "free_run": profile.night_free_run},
        "curve": curve,
        "by_function": by_function,
        "pattern_check": check,
    }
