"""Sector-calibrated synthetic cohorts.

Same data-generating process as the base industrial cohort (so the model's learned
relationships between risk factors and absence are preserved) but with the
INPUT distributions re-calibrated to each sector's workforce norms. Only the
population changes, not the model.

The calibrations are illustrative, anchored to plausible South African
sector norms (sedentary line/driving work carries higher BMI; logistics runs
longer hours and worse sleep; manufacturing is lighter and more stable than
deep-level heavy industry; hospitality is younger, more female, short-tenure
and works late closes and long runs of shifts). They stay illustrative until
real client data lands, and
every row is tagged with its sector source_dataset so it can be filtered out.

Hospitality is the first profile outside heavy industry. Its knobs are
directional, not sourced: the agreed calibration sources are an open decision
(phase 0 of the hospitality plan), and the values here should be replaced, not
defended, once they are agreed.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from welo_pipeline import roster

# The roster knobs, which roster.draw reads. Departments carry additive shifts
# under the same names.
ROSTER_KNOBS = tuple(roster.BASE_PROFILE)

# Baseline knobs match welo_pipeline.adapters.synthetic (the base cohort).
_BASE = dict(
    age_mean=38.0, age_std=9.0, gender_m=0.82,
    smoking_p=[0.42, 0.20, 0.13, 0.25],      # Never/Former/Occasional/Daily
    alcohol_p=[0.30, 0.40, 0.22, 0.08],      # Never/Occasionally/Regularly/Heavy
    activity_mean=2.1, workload_mean=220.0, workload_std=45.0,
    sleep_mean=6.4, overtime_scale=12.0, consec_lambda=7,
    bmi_mean=27.4, distance_scale=8.0, tenure_shape=2.2, tenure_scale=3.4,
    **roster.BASE_PROFILE,
)

SECTOR_PROFILES = {
    "manufacturing": {**_BASE, **dict(
        label="manufacturing_sa", emp_base=200_000,
        age_mean=39.0, gender_m=0.72,
        smoking_p=[0.48, 0.20, 0.14, 0.18],
        alcohol_p=[0.34, 0.42, 0.18, 0.06],
        activity_mean=2.4, workload_mean=200.0, workload_std=40.0,
        sleep_mean=6.6, overtime_scale=10.0, consec_lambda=6,
        bmi_mean=28.2, distance_scale=7.0, tenure_shape=2.6, tenure_scale=3.6,
        # Fixed shift cycles, planned well ahead: few short rests or changes.
        short_rest_base=0.7, late_share_mean=0.15, split_rate=0.3, short_notice_rate=0.8,
    )},
    "logistics": {**_BASE, **dict(
        label="logistics_sa", emp_base=300_000,
        age_mean=41.0, gender_m=0.86,
        smoking_p=[0.40, 0.18, 0.14, 0.28],
        alcohol_p=[0.28, 0.40, 0.22, 0.10],
        activity_mean=1.8, workload_mean=210.0, workload_std=50.0,
        sleep_mean=6.1, overtime_scale=14.0, consec_lambda=8,
        bmi_mean=28.8, distance_scale=10.0, tenure_shape=2.0, tenure_scale=3.2,
        # Night runs and routes that change with the load.
        short_rest_base=1.3, late_share_mean=0.30, split_rate=0.3, short_notice_rate=1.4,
    )},
    # Hotels, restaurants and contract catering. Younger and more evenly split
    # by gender than heavy industry; tenure is short because churn is high;
    # late closes cut sleep; six-day weeks lengthen runs of consecutive shifts;
    # drinking runs heavier. Commutes are long because staff travel home late
    # when transport is thin. Directional only: see the module docstring.
    "hospitality": {**_BASE, **dict(
        label="hospitality_sa", emp_base=400_000,
        age_mean=31.0, age_std=8.5, gender_m=0.48,
        smoking_p=[0.45, 0.15, 0.17, 0.23],
        alcohol_p=[0.22, 0.38, 0.28, 0.12],
        activity_mean=2.3, workload_mean=215.0, workload_std=55.0,
        sleep_mean=6.0, overtime_scale=11.0, consec_lambda=8,
        bmi_mean=26.4, distance_scale=9.0, tenure_shape=1.4, tenure_scale=2.0,
        # Rosters built week to week around bookings: late closes followed by
        # early opens, split shifts across lunch and dinner service, and
        # changes when the bookings move.
        short_rest_base=1.4, late_share_mean=0.38, split_rate=1.2, short_notice_rate=1.8,
        # Where each person works, and how that shifts their working pattern.
        # Kitchens run hot, long and short of sleep; the floor closes late;
        # housekeeping is heavy but ends earlier; support works office hours.
        # Directional, like every hospitality knob here.
        departments=[
            {"label": "Kitchen", "share": 0.26, "workload": 25.0, "sleep": -0.3, "overtime": 1.3, "consec": 1,
             "short_rest_base": 0.5, "late_share_mean": 0.12, "split_rate": 0.8, "short_notice_rate": 0.2},
            {"label": "Front of house", "share": 0.30, "workload": 5.0, "sleep": -0.4, "overtime": 1.1, "consec": 0,
             "short_rest_base": 0.3, "late_share_mean": 0.15, "split_rate": 0.6, "short_notice_rate": 0.4},
            {"label": "Housekeeping", "share": 0.22, "workload": 15.0, "sleep": 0.1, "overtime": 0.8, "consec": 0,
             "short_rest_base": -0.4, "late_share_mean": -0.25, "split_rate": -0.4, "short_notice_rate": 0.0},
            {"label": "Front office", "share": 0.10, "workload": -10.0, "sleep": -0.1, "overtime": 0.9, "consec": 0,
             "short_rest_base": 0.0, "late_share_mean": 0.02, "split_rate": -0.6, "short_notice_rate": -0.3},
            {"label": "Maintenance", "share": 0.05, "workload": 0.0, "sleep": 0.0, "overtime": 1.0, "consec": 0,
             "short_rest_base": -0.2, "late_share_mean": -0.15, "split_rate": -0.8, "short_notice_rate": 0.2},
            {"label": "Support and admin", "share": 0.07, "workload": -30.0, "sleep": 0.3, "overtime": 0.6, "consec": -2,
             "short_rest_base": -0.8, "late_share_mean": -0.33, "split_rate": -1.0, "short_notice_rate": -1.0},
        ],
    )},
    # An electricity distributor's field and substation workforce. Older, more
    # male and longer-tenured than the other sectors; long drives between
    # depots and sites; an after-hours standby roster whose call-outs break
    # sleep and leave short rests before the next day's work, and faults that
    # change the plan at short notice. Directional only, like hospitality:
    # see the module docstring.
    "utilities": {**_BASE, **dict(
        label="utilities_sa", emp_base=500_000,
        age_mean=41.0, age_std=9.5, gender_m=0.84,
        smoking_p=[0.44, 0.22, 0.12, 0.22],
        alcohol_p=[0.30, 0.42, 0.21, 0.07],
        activity_mean=2.2, workload_mean=215.0, workload_std=45.0,
        sleep_mean=6.4, overtime_scale=12.0, consec_lambda=7,
        bmi_mean=28.0, distance_scale=12.0, tenure_shape=2.8, tenure_scale=4.0,
        # Standby call-outs at night, then a normal day: short rests and
        # changes at short notice when faults come in.
        short_rest_base=1.2, late_share_mean=0.22, split_rate=0.2, short_notice_rate=1.5,
        # Where each person works. Field services carries the standby roster
        # and the faults; line maintenance and substations work planned jobs
        # with storm call-outs; network control runs round the clock in a
        # control room; metering and support keep office hours.
        departments=[
            {"label": "Field services", "share": 0.34, "workload": 15.0, "sleep": -0.4, "overtime": 1.35, "consec": 1,
             "short_rest_base": 0.6, "late_share_mean": 0.08, "split_rate": 0.0, "short_notice_rate": 0.6},
            {"label": "Line maintenance", "share": 0.22, "workload": 20.0, "sleep": -0.1, "overtime": 1.1, "consec": 0,
             "short_rest_base": 0.1, "late_share_mean": -0.05, "split_rate": -0.1, "short_notice_rate": 0.2},
            {"label": "Substations and protection", "share": 0.16, "workload": 5.0, "sleep": -0.2, "overtime": 1.1, "consec": 0,
             "short_rest_base": 0.2, "late_share_mean": 0.0, "split_rate": -0.1, "short_notice_rate": 0.3},
            {"label": "Network control", "share": 0.08, "workload": 0.0, "sleep": -0.3, "overtime": 0.9, "consec": 1,
             "short_rest_base": 0.3, "late_share_mean": 0.15, "split_rate": -0.2, "short_notice_rate": -0.3},
            {"label": "Metering and customer", "share": 0.12, "workload": -5.0, "sleep": 0.1, "overtime": 0.8, "consec": 0,
             "short_rest_base": -0.5, "late_share_mean": -0.12, "split_rate": -0.2, "short_notice_rate": -0.5},
            {"label": "Support and admin", "share": 0.08, "workload": -30.0, "sleep": 0.3, "overtime": 0.6, "consec": -2,
             "short_rest_base": -0.9, "late_share_mean": -0.2, "split_rate": -0.2, "short_notice_rate": -1.2},
        ],
    )},
}


def generate_cohort(sector: str, n_rows: int = 6000, random_seed: int = 7) -> pd.DataFrame:
    p = SECTOR_PROFILES[sector]
    rng = np.random.default_rng(random_seed)
    n = int(n_rows)

    age = np.clip(rng.normal(p["age_mean"], p["age_std"], n), 19, 62).round().astype(int)
    gender = rng.choice(["M", "F"], size=n, p=[p["gender_m"], 1 - p["gender_m"]])
    marital = rng.choice(["Single", "Married", "Divorced", "Widowed"], size=n, p=[0.30, 0.55, 0.12, 0.03])
    deps = rng.poisson(lam=1.6, size=n).clip(0, 8)
    kids = np.minimum(deps, rng.poisson(lam=1.2, size=n)).clip(0, 6)
    education = rng.choice(["Primary", "Secondary", "Diploma", "Tertiary"], size=n, p=[0.18, 0.55, 0.20, 0.07])
    tenure = np.clip(rng.gamma(shape=p["tenure_shape"], scale=p["tenure_scale"], size=n), 0, 35).round(1)
    distance = np.clip(rng.gamma(shape=2.0, scale=p["distance_scale"], size=n), 0.5, 80).round(1)

    height_cm = np.where(gender == "M", rng.normal(170, 7, n), rng.normal(159, 6, n)).clip(145, 200)
    bmi = np.clip(rng.normal(p["bmi_mean"], 4.6, n), 16, 47)
    weight_kg = (bmi * (height_cm / 100) ** 2).round(1)
    height_cm = height_cm.round(1)
    bmi = bmi.round(1)

    smoking = rng.choice(["Never", "Former", "Occasional", "Daily"], size=n, p=p["smoking_p"])
    alcohol = rng.choice(["Never", "Occasionally", "Regularly", "Heavy"], size=n, p=p["alcohol_p"])
    activity = np.clip(rng.normal(p["activity_mean"], 1.6, n), 0, 7).round().astype(int)
    workload = np.clip(rng.normal(p["workload_mean"], p["workload_std"], n), 80, 380).round(2)

    sleep_hours = np.clip(rng.normal(p["sleep_mean"], 1.1, n), 3.5, 10.0).round(2)
    overtime_14d = np.clip(rng.gamma(shape=1.6, scale=p["overtime_scale"], size=n), 0, 90).round(1)
    consecutive_shifts = rng.poisson(lam=p["consec_lambda"], size=n).clip(0, 21).astype(int)
    days_since_leave = np.clip(rng.gamma(shape=2.0, scale=55, size=n), 0, 365).round().astype(int)

    # Departments, for a sector that has them. Drawn from their own random
    # stream after every base draw, so a sector without departments produces
    # exactly the cohort it did before this existed.
    department = None
    if p.get("departments"):
        spec = p["departments"]
        drng = np.random.default_rng(random_seed + 1009)
        idx = drng.choice(len(spec), size=n, p=[d["share"] for d in spec])
        department = np.array([spec[i]["label"] for i in idx])

        def shift(key, default):
            return np.array([spec[i].get(key, default) for i in idx])

        workload = np.clip(workload + shift("workload", 0.0), 80, 380).round(2)
        sleep_hours = np.clip(sleep_hours + shift("sleep", 0.0), 3.5, 10.0).round(2)
        overtime_14d = np.clip(overtime_14d * shift("overtime", 1.0), 0, 90).round(1)
        consecutive_shifts = np.clip(consecutive_shifts + shift("consec", 0), 0, 21).astype(int)
        roster_shifts = {k: shift(k, 0.0) for k in ROSTER_KNOBS}
    else:
        roster_shifts = {}

    # Roster patterns: their own stream again, drawn after departments, so
    # nothing above moves.
    rostered = roster.draw(
        random_seed, overtime_14d, profile={k: p[k] for k in ROSTER_KNOBS}, shifts=roster_shifts
    )
    roster_contrib = roster.fatigue_contribution(*(rostered[k] for k in roster.ROSTER_FEATURES))

    # Fatigue composite and absence DGP: identical to the base generator.
    sleep_deficit = np.clip(6.5 - sleep_hours, 0, None)
    overtime_contrib = np.minimum(overtime_14d / 40.0 * 25.0, 25.0)
    shift_contrib = np.minimum(consecutive_shifts / 14.0 * 15.0, 15.0)
    leave_contrib = np.minimum(days_since_leave / 180.0 * 15.0, 15.0)
    workload_contrib = np.clip((workload - 240) / 5.0, 0, 20)
    fatigue_noise = rng.normal(0, 6.0, n)
    fatigue = np.clip(18.0 + sleep_deficit * 6.5 + overtime_contrib + shift_contrib
                      + leave_contrib + workload_contrib + roster_contrib + fatigue_noise, 0, 100).round(1)

    pss_noise = rng.normal(0, 4.0, n)
    perceived_stress = np.clip(8 + 0.28 * fatigue + pss_noise, 0, 40).round().astype(int)

    bmi_z = (bmi - 27.4) / 4.6
    age_z = (age - 38) / 9.0
    workload_z = (workload - 220) / 45.0
    fatigue_z = (fatigue - 50) / 18.0
    smoke_eff = pd.Series(smoking).map({"Never": 0.0, "Former": 0.4, "Occasional": 1.0, "Daily": 2.1}).to_numpy()
    alcohol_eff = pd.Series(alcohol).map({"Never": 0.0, "Occasionally": 0.1, "Regularly": 0.7, "Heavy": 1.9}).to_numpy()
    activity_eff = -0.25 * activity
    distance_eff = 0.025 * distance

    latent = (1.2 + 0.7 * bmi_z + 0.5 * age_z + 0.5 * workload_z + 1.1 * fatigue_z
              + smoke_eff + alcohol_eff + activity_eff + distance_eff + 0.1 * deps)
    noise = rng.normal(0, 0.55, n)
    mu = np.exp(latent / 1.5 + noise)
    absence_hours = np.clip(mu, 0, 120).round().astype(float)
    zero_mask = rng.random(n) < 0.18
    absence_hours = np.where(zero_mask, 0.0, absence_hours)

    df = pd.DataFrame({
        "employee_id": np.arange(p["emp_base"], p["emp_base"] + n),
        "age": age, "gender": gender, "marital_status": marital,
        "number_of_dependents": deps, "number_of_children": kids,
        "education_level": education, "tenure_years": tenure,
        "distance_from_work_km": distance, "bmi": bmi, "height_cm": height_cm, "weight_kg": weight_kg,
        "smoking_status": smoking, "alcohol_frequency": alcohol,
        "physical_activity_days_per_week": activity, "workload_index_current": workload,
        "sleep_hours_avg_7d": sleep_hours, "overtime_hours_14d": overtime_14d,
        "consecutive_shifts_worked": consecutive_shifts, "days_since_last_leave": days_since_leave,
        **rostered,
        "perceived_stress_score": perceived_stress, "absence_duration_hours": absence_hours,
        "source_dataset": f"synthetic_{p['label']}",
    })
    if department is not None:
        df["department"] = department
    return df
