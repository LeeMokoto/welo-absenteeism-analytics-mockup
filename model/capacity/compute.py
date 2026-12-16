"""Capacity accounting for crew-days.

All quantities are crew minutes for the day.

    scheduled  = scheduled_headcount x shift_minutes
    absence    = max(scheduled_headcount - present_headcount, 0) x shift_minutes
    available  = present_headcount x shift_minutes + overtime_minutes
    fatigue    = available x fatigue share
    heat       = available x heat share (shift-window WBGT and acclimatization, where supplied)
    present    = (available - fatigue - heat) x presenteeism_impairment
    disruption = disruption_minutes, capped at what is left
    effective  = available - fatigue - heat - present - disruption

    planned    = scheduled + overtime_minutes
    capacity_ratio = effective / planned

Overtime counts as planned time, because in shift work it usually is (the
garment crews work about 2 hours a day on top of an 8-hour shift as a matter of
routine). Measuring against standard hours alone would put most crews above
100% and hide the losses. A crew with more people present than scheduled can
still sit slightly above 1.

Absence, fatigue, heat and presenteeism are health losses. Disruption is an
operational loss and is kept apart, so a stoppage on the line is never counted
as a health finding. Overtime adds available minutes, which is how crews recover
absence in practice; it can also push the fatigue share up, which is the cost of
that recovery.

The loss shares are parameters. Fatigue's slope is meant to be estimated from
the tenant's own data (``validate.calibrate``); heat's defaults are directional
placeholders until a tenant's piece-rate or output data calibrates them. A
driver with no data contributes nothing, and ``drivers_measured`` says which
drivers each row actually had, so a capacity figure never implies a driver was
measured when it was not.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd


@dataclass
class CapacityParams:
    # Fatigue from overtime: share of available minutes lost per hour of
    # overtime per worker above the allowance, capped. A department-specific
    # slope, where calibration found one, overrides the default.
    overtime_allowance_h: float = 2.0
    fatigue_loss_per_excess_h: float = 0.0
    fatigue_loss_by_department: dict = field(default_factory=dict)
    fatigue_loss_cap: float = 0.25
    # Fatigue from the welo_pipeline composite score, when a tenant supplies it:
    # share lost per point above the reference score.
    fatigue_score_reference: float = 50.0
    fatigue_loss_per_score_point: float = 0.0
    # Heat: share lost per degree of WBGT above the threshold. Directional
    # placeholders, not sourced effect sizes. 26.6 C is where piece-rate effort
    # stopped rising in the UC Davis farmworker study; replace the slope with a
    # tenant-calibrated one.
    heat_threshold_c: float = 26.6
    heat_loss_per_degree: float = 0.02
    heat_loss_cap: float = 0.30

    def to_dict(self) -> dict:
        return asdict(self)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").astype(float)


def compute_capacity(df: pd.DataFrame, params: CapacityParams | None = None) -> pd.DataFrame:
    """Add capacity components to a canonical crew-day frame."""
    p = params or CapacityParams()
    out = df.copy()

    sched_hc = _num(out["scheduled_headcount"]).fillna(_num(out["present_headcount"]))
    present_hc = _num(out["present_headcount"])
    shift = _num(out["shift_minutes"])
    overtime = _num(out["overtime_minutes"]).fillna(0.0)

    scheduled = sched_hc * shift
    absence = (sched_hc - present_hc).clip(lower=0) * shift
    available = present_hc * shift + overtime

    ot_per_worker_h = np.where(present_hc > 0, overtime / present_hc / 60.0, 0.0)
    excess_h = np.clip(ot_per_worker_h - p.overtime_allowance_h, 0, None)
    slope = out["department"].map(p.fatigue_loss_by_department).astype(float).fillna(p.fatigue_loss_per_excess_h)
    fatigue_share = excess_h * slope.to_numpy()

    score = _num(out["fatigue_score"])
    score_share = ((score - p.fatigue_score_reference).clip(lower=0) * p.fatigue_loss_per_score_point).fillna(0.0)
    fatigue_share = np.clip(fatigue_share + score_share, 0, p.fatigue_loss_cap)
    fatigue = available * fatigue_share

    # Heat across the crew's own shift where the tenant supplies it, else the
    # day's maximum; and an acclimatization multiplier where it supplies one.
    wbgt = _num(out["wbgt_max_c"])
    exposure = _num(out["wbgt_shift_c"]).fillna(wbgt) if "wbgt_shift_c" in out else wbgt
    sens = _num(out["heat_sensitivity"]).fillna(1.0) if "heat_sensitivity" in out else 1.0
    heat_share = ((exposure - p.heat_threshold_c).clip(lower=0) * p.heat_loss_per_degree * sens).clip(upper=p.heat_loss_cap)
    heat = available * heat_share.fillna(0.0)

    impairment = _num(out["presenteeism_impairment"]).clip(0, 1)
    presenteeism = (available - fatigue - heat) * impairment.fillna(0.0)

    remaining = available - fatigue - heat - presenteeism
    disruption = np.minimum(_num(out["disruption_minutes"]).fillna(0.0), remaining.clip(lower=0))
    effective = remaining - disruption

    out["overtime_per_worker_h"] = ot_per_worker_h
    out["scheduled_minutes"] = scheduled
    out["absence_minutes"] = absence
    out["available_minutes"] = available
    out["fatigue_minutes"] = fatigue
    out["heat_minutes"] = heat
    out["presenteeism_minutes"] = presenteeism
    out["disruption_minutes_applied"] = disruption
    out["health_loss_minutes"] = absence + fatigue + heat + presenteeism
    out["effective_minutes"] = effective
    planned = scheduled + overtime
    out["planned_minutes"] = planned
    out["capacity_ratio"] = np.where(planned > 0, effective / planned, np.nan)

    measured = {
        "absence": out["scheduled_headcount"].notna(),
        "fatigue": out["fatigue_score"].notna() | out["overtime_minutes"].notna(),
        "heat": wbgt.notna(),
        "presenteeism": impairment.notna(),
        "disruption": out["disruption_minutes"].notna(),
    }
    flags = pd.DataFrame(measured)
    out["drivers_measured"] = flags.apply(lambda r: ",".join(k for k, v in r.items() if v), axis=1)
    return out
