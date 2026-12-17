"""Productive capacity at crew-day grain.

These pin the accounting (minutes in, minutes lost), the rule that a driver
with no data adds nothing and is reported as unmeasured, the separation of
operational loss from health loss, and the calibration rule that a fatigue
slope is only set when the data shows a loss across its whole interval.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from capacity.adapters import load_garment  # noqa: E402
from capacity.compute import CapacityParams, compute_capacity  # noqa: E402
from capacity.schema import CREW_DAY_COLUMNS, coerce  # noqa: E402
from capacity.validate import calibrate  # noqa: E402

GARMENT = ROOT / "data/public/garment/garments_worker_productivity.csv"


def _row(**kw):
    base = {
        "period_date": "2026-01-05",
        "crew_id": "c1",
        "department": "plant",
        "scheduled_headcount": 10,
        "present_headcount": 8,
        "shift_minutes": 480,
        "overtime_minutes": 600,
        "output_actual": 0.8,
        "output_target": 0.8,
    }
    base.update(kw)
    return coerce(pd.DataFrame([base]), "test")


def test_accounting_without_optional_drivers():
    out = compute_capacity(_row()).iloc[0]
    assert out["scheduled_minutes"] == 4800
    assert out["absence_minutes"] == 960
    assert out["available_minutes"] == 8 * 480 + 600
    assert out["planned_minutes"] == 4800 + 600
    # 1.25 h overtime per worker is under the 2 h allowance: no fatigue loss
    assert out["fatigue_minutes"] == 0
    assert out["effective_minutes"] == out["available_minutes"]
    assert out["capacity_ratio"] == pytest.approx(4440 / 5400)
    assert out["drivers_measured"] == "absence,fatigue"


def test_heat_and_presenteeism_apply_in_order():
    out = compute_capacity(_row(wbgt_max_c=30.6, presenteeism_impairment=0.1)).iloc[0]
    available = 4440
    heat = available * 0.08  # 4 degrees above 26.6 at 0.02 per degree
    assert out["heat_minutes"] == pytest.approx(heat)
    assert out["presenteeism_minutes"] == pytest.approx((available - heat) * 0.1)
    assert "heat" in out["drivers_measured"] and "presenteeism" in out["drivers_measured"]


def test_fatigue_uses_department_slope_and_cap():
    df = _row(overtime_minutes=8 * 60 * 6, department="finishing")  # 6 h per worker
    p = CapacityParams(fatigue_loss_by_department={"finishing": 0.02})
    out = compute_capacity(df, p).iloc[0]
    assert out["fatigue_minutes"] == pytest.approx(out["available_minutes"] * 4 * 0.02)
    capped = compute_capacity(df, CapacityParams(fatigue_loss_by_department={"finishing": 0.5})).iloc[0]
    assert capped["fatigue_minutes"] == pytest.approx(capped["available_minutes"] * 0.25)


def test_disruption_is_operational_not_health():
    out = compute_capacity(_row(disruption_minutes=100)).iloc[0]
    assert out["disruption_minutes_applied"] == 100
    assert out["health_loss_minutes"] == out["absence_minutes"]
    assert out["effective_minutes"] == out["available_minutes"] - 100


def test_coerce_refuses_missing_required():
    with pytest.raises(ValueError, match="missing required"):
        coerce(pd.DataFrame([{"crew_id": "c1", "present_headcount": 5}]), "test")


def test_calibration_needs_whole_interval_below_zero():
    effects = {
        "a": {"rows": 10, "mean_efficiency": 0.8,
              "effects": {"excess_overtime_h": {"relative_per_unit": -0.02, "ci90": [-0.03, -0.005]}}},
        "b": {"rows": 10, "mean_efficiency": 0.8,
              "effects": {"excess_overtime_h": {"relative_per_unit": -0.02, "ci90": [-0.04, 0.01]}}},
    }
    params, note = calibrate(effects, CapacityParams())
    assert params.fatigue_loss_by_department == {"a": 0.02}
    assert note["by_department"]["b"]["applied"] is False


@pytest.mark.skipif(not GARMENT.exists(), reason="garment dataset not present")
def test_garment_adapter_shape():
    df = load_garment(GARMENT)
    assert list(df.columns) == CREW_DAY_COLUMNS
    assert len(df) == 1197
    assert df["crew_id"].nunique() == 24
    assert (df["scheduled_headcount"] >= df["present_headcount"]).all()
    assert set(df["department"]) == {"sewing", "finishing"}
    cap = compute_capacity(df)
    assert (cap["capacity_ratio"] <= 1.0 + 1e-9).all()
