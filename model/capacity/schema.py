"""Canonical crew-day schema.

One row per crew per working day. Every adapter returns these columns and the
rest of the package never sees a source-specific name.

The required columns are the ones without which a row cannot be placed or
measured: the day, the crew, who turned up, and what they produced against
what was planned. Everything else is optional. A missing driver is treated as
no loss from that driver, and the computed frame says which drivers were
present, so a capacity figure built without heat or presenteeism data never
reads as if those were measured and found to be zero.
"""

from __future__ import annotations

import pandas as pd

CREW_DAY_COLUMNS = [
    # Placement
    "period_date",            # the working day
    "data_as_of",             # when the extract was taken
    "site",                   # site, plant, farm or depot
    "department",
    "crew_id",                # unique across the tenant
    # Scheduled time
    "scheduled_headcount",    # rostered for the day
    "present_headcount",      # actually worked
    "shift_minutes",          # standard shift length per person
    "overtime_minutes",       # crew total, on top of standard shifts
    # Health drivers (all optional)
    "fatigue_score",          # 0 to 100, from welo_pipeline features, crew mean
    "wbgt_max_c",             # daily maximum wet bulb globe temperature
    "wbgt_shift_c",           # optional: heat across the crew's own shift window, as an equivalent
                              # WBGT (the threshold plus the mean excess); used in place of the maximum
    "heat_sensitivity",       # optional: heat loss multiplier from days worked this season (acclimatization)
    "presenteeism_impairment",  # 0 to 1, aggregated survey score for the crew
    # Operational loss (optional, not health)
    "disruption_minutes",     # crew minutes lost to stoppages, breakdowns, waiting
    "style_changes",          # changeovers; a non-health control
    # Output
    "output_actual",          # what the crew delivered, in the tenant's unit
    "output_target",          # what was planned, same unit
    "source_dataset",
]

REQUIRED_COLUMNS = [
    "period_date",
    "crew_id",
    "present_headcount",
    "output_actual",
]

OPTIONAL_DRIVERS = ["fatigue_score", "wbgt_max_c", "presenteeism_impairment", "disruption_minutes"]


def coerce(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Check the required columns and fill the optional ones with NA."""
    absent = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if absent:
        raise ValueError(f"{source}: crew-day extract is missing required columns {absent}.")
    empty = [c for c in REQUIRED_COLUMNS if df[c].isna().all()]
    if empty:
        raise ValueError(f"{source}: required columns {empty} are entirely empty.")
    out = df.copy()
    for col in CREW_DAY_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA
    out["period_date"] = pd.to_datetime(out["period_date"])
    return out[CREW_DAY_COLUMNS].sort_values(["crew_id", "period_date"]).reset_index(drop=True)
