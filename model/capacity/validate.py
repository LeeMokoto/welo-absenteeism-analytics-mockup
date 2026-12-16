"""Does capacity track output, and how much does each driver explain?

Three checks, each answering a different question.

1. **Driver effects.** Within each crew (so a strong crew is not compared with a
   weak one), how does per-worker efficiency move with staffing shortfall,
   overtime above the allowance, disruption and changeovers? Intervals come from
   resampling whole days, because crews on the same day share conditions.

2. **Calibration.** The fatigue slope is the one capacity parameter this data can
   estimate. It is set from the overtime effect in check 1 only when the whole
   interval shows a loss; otherwise it stays at zero and the report says why.
   Calibrating to noise would put a fatigue story into every dashboard.

3. **Forecast check.** Train on the earlier days, score the last
   ``HOLDOUT_DAYS``. A baseline that knows each crew's usual level and the day's
   target is compared with the same model plus the capacity drivers. If the
   drivers do not beat the baseline out of sample, they are not worth showing.

On delivered output: output_actual is an efficiency ratio here, so crew output
is reconstructed as efficiency x available minutes and compared with target x
scheduled minutes. Part of the link between that and capacity is arithmetic
(both use headcount), and the report labels the correlation as such. The
non-arithmetic evidence is in checks 1 and 3, which use per-worker efficiency.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error

from .compute import CapacityParams, compute_capacity

DRIVERS = ["shortfall_share", "excess_overtime_h", "disruption_share", "style_changes"]
HOLDOUT_DAYS = 12
N_BOOT = 400


def _driver_frame(cap: pd.DataFrame, allowance_h: float) -> pd.DataFrame:
    d = cap.copy()
    sched = d["scheduled_minutes"].replace(0, np.nan)
    d["shortfall_share"] = d["absence_minutes"] / sched
    d["excess_overtime_h"] = np.clip(d["overtime_per_worker_h"] - allowance_h, 0, None)
    d["disruption_share"] = d["disruption_minutes_applied"] / d["available_minutes"].replace(0, np.nan)
    d["style_changes"] = pd.to_numeric(d["style_changes"], errors="coerce").fillna(0.0)
    d["efficiency"] = pd.to_numeric(d["output_actual"], errors="coerce")
    d["target"] = pd.to_numeric(d["output_target"], errors="coerce")
    d["delivered_ratio"] = (d["efficiency"] * d["available_minutes"]) / (d["target"] * d["scheduled_minutes"])
    return d.dropna(subset=["efficiency", "target"])


def _within(d: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    return d[cols] - d.groupby("crew_id")[cols].transform("mean")


def _fit_effects(d: pd.DataFrame, drivers: list[str]) -> dict:
    """Within-crew OLS of efficiency on drivers; coefficients per unit of driver."""
    w = _within(d, drivers + ["efficiency"])
    X = w[drivers].to_numpy()
    y = w["efficiency"].to_numpy()
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return dict(zip(drivers, coef, strict=True))


def driver_effects(d: pd.DataFrame, seed: int = 7) -> dict:
    out = {}
    rng = np.random.default_rng(seed)
    for dept, g in d.groupby("department"):
        drivers = [c for c in DRIVERS if g[c].std() > 0]
        point = _fit_effects(g, drivers)
        dates = g["period_date"].unique()
        boots = {c: [] for c in drivers}
        for _ in range(N_BOOT):
            pick = rng.choice(dates, size=len(dates), replace=True)
            gb = pd.concat([g[g["period_date"] == t] for t in pick], ignore_index=True)
            # a resampled day is a new day for the crew means
            for c, v in _fit_effects(gb, drivers).items():
                boots[c].append(v)
        mean_eff = float(g["efficiency"].mean())
        out[dept] = {
            "rows": int(len(g)),
            "crews": int(g["crew_id"].nunique()),
            "mean_efficiency": round(mean_eff, 4),
            "effects": {
                c: {
                    "per_unit": round(float(point[c]), 4),
                    "ci90": [round(float(np.quantile(boots[c], 0.05)), 4),
                             round(float(np.quantile(boots[c], 0.95)), 4)],
                    "relative_per_unit": round(float(point[c]) / mean_eff, 4),
                }
                for c in drivers
            },
            "not_estimable": [c for c in DRIVERS if c not in drivers],
        }
    return out


def calibrate(effects: dict, base: CapacityParams) -> tuple[CapacityParams, dict]:
    """Set a fatigue slope per department, where that department's data supports one.

    Work differs by department (finishing crews here run up to 12 hours of
    overtime a day, sewing crews up to 8), so one pooled slope would either
    invent a loss where there is none or dilute one where there is. A
    department's slope is applied only if its whole 90% interval shows a loss.
    """
    by_dept, notes = {}, {}
    for dept, v in effects.items():
        e = v["effects"].get("excess_overtime_h")
        if e is None:
            notes[dept] = {"applied": False, "reason": "No variation in overtime to estimate from."}
            continue
        upper_rel = e["ci90"][1] / v["mean_efficiency"]
        applied = e["relative_per_unit"] < 0 and upper_rel < 0
        if applied:
            by_dept[dept] = round(-e["relative_per_unit"], 4)
        notes[dept] = {
            "relative_effect_per_excess_h": e["relative_per_unit"],
            "ci90_relative": [round(e["ci90"][0] / v["mean_efficiency"], 4), round(upper_rel, 4)],
            "applied": bool(applied),
            "reason": (
                "Overtime above the allowance reduced per-worker efficiency across the whole interval."
                if applied else
                "The interval includes no loss, so this department's fatigue slope stays at zero."
            ),
        }
    params = CapacityParams(**{**base.to_dict(), "fatigue_loss_by_department": by_dept})
    return params, {"applied": bool(by_dept), "by_department": notes}


HEALTH_DRIVERS = ["shortfall_share", "excess_overtime_h"]


def _design(d: pd.DataFrame, crews: list[str], drivers: list[str], scale: dict) -> np.ndarray:
    dummies = (d["crew_id"].to_numpy()[:, None] == np.array(crews)[None, :]).astype(float)
    cols = [dummies, d[["target"]].to_numpy()]
    for c in drivers:
        mu, sd = scale[c]
        cols.append(((d[c].to_numpy() - mu) / sd)[:, None])
    return np.hstack(cols)


def forecast_check(d: pd.DataFrame) -> dict:
    """Out-of-sample check on the last HOLDOUT_DAYS working days.

    Three models: the baseline (crew level and the day's target), the baseline
    plus the health drivers only, and the baseline plus every driver. Comparing
    the last two shows how much of any gain is health and how much is
    operational (changeovers, stoppages).
    """
    days = np.sort(d["period_date"].unique())
    cutoff = days[-HOLDOUT_DAYS]
    train, test = d[d["period_date"] < cutoff], d[d["period_date"] >= cutoff]
    test = test[test["crew_id"].isin(train["crew_id"].unique())]
    crews = sorted(train["crew_id"].unique())
    scale = {c: (train[c].mean(), train[c].std() or 1.0) for c in DRIVERS}
    res = {"train_rows": int(len(train)), "test_rows": int(len(test)),
           "holdout_from": str(pd.Timestamp(cutoff).date())}
    for name, drivers in (("baseline", []), ("health_drivers", HEALTH_DRIVERS), ("all_drivers", DRIVERS)):
        m = Ridge(alpha=1.0).fit(_design(train, crews, drivers, scale), train["efficiency"])
        pred = m.predict(_design(test, crews, drivers, scale))
        res[f"{name}_mae"] = round(float(mean_absolute_error(test["efficiency"], pred)), 4)
    for name in ("health_drivers", "all_drivers"):
        res[f"{name}_mae_change_pct"] = round(100 * (res[f"{name}_mae"] / res["baseline_mae"] - 1), 2)
    return res


def run(df: pd.DataFrame, base: CapacityParams | None = None, seed: int = 7) -> tuple[pd.DataFrame, dict]:
    base = base or CapacityParams()
    first = _driver_frame(compute_capacity(df, base), base.overtime_allowance_h)
    effects = driver_effects(first, seed=seed)
    params, calib = calibrate(effects, base)
    cap = compute_capacity(df, params)
    d = _driver_frame(cap, params.overtime_allowance_h)

    w = _within(d, ["capacity_ratio", "delivered_ratio"])
    share = cap[["absence_minutes", "fatigue_minutes", "heat_minutes", "presenteeism_minutes",
                 "disruption_minutes_applied"]].sum() / cap["planned_minutes"].sum()
    report = {
        "rows": int(len(cap)),
        "crews": int(cap["crew_id"].nunique()),
        "days": int(cap["period_date"].nunique()),
        "period": [str(cap["period_date"].min().date()), str(cap["period_date"].max().date())],
        "drivers_measured": sorted(set(",".join(cap["drivers_measured"]).split(","))),
        "params": params.to_dict(),
        "calibration": calib,
        "loss_share_of_planned_minutes": {k.replace("_applied", ""): round(float(v), 4) for k, v in share.items()},
        "mean_capacity_ratio": round(float(cap["capacity_ratio"].mean()), 4),
        "driver_effects": effects,
        "capacity_vs_delivered_output": {
            "within_crew_correlation": round(float(w["capacity_ratio"].corr(w["delivered_ratio"])), 4),
            "note": "Partly arithmetic: both measures scale with headcount. See driver_effects and forecast for the non-arithmetic evidence.",
        },
        "forecast": forecast_check(d),
    }
    return cap, report
