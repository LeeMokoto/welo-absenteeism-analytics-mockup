"""Crew-day adapters.

One for the public garment dataset, which is the only public data with crew
targets, actual output and lost time in one place. A client adapter follows the
same pattern: read the source, rename to the crew-day schema, state every
assumption the source forces.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .schema import coerce

GARMENT_SOURCE = "uci_garment_2015"

# The dataset does not state shift length. An 8-hour standard day is the
# assumption; overtime is recorded separately in minutes per team.
GARMENT_SHIFT_MINUTES = 480


def load_garment(path: str | Path) -> pd.DataFrame:
    """Load the UCI garment productivity data as crew-day rows.

    What the source has, and what had to be assumed:

    - A crew is a department and team pair (sewing 1 to 12, finishing 1 to 12).
    - ``no_of_workers`` is the headcount that worked. The dataset has no roster,
      so the scheduled headcount is taken as the crew's median over the period.
      A day below that median is treated as a staffing shortfall, the closest
      thing to absence the data holds. A day above it (a third of days; finishing
      crews are often topped up) is treated as fully staffed at the larger size,
      because extra people moved onto a crew were planned for that day, not a
      gain against a plan. Fractional headcounts (half days) are kept.
    - ``idle_time`` (minutes a stoppage lasted) times ``idle_men`` (workers idled)
      is the crew's disruption minutes. Only sewing records any.
    - ``actual_productivity`` and ``targeted_productivity`` are efficiency ratios
      (output per available minute), not volumes. They become output_actual and
      output_target as they stand.
    - The department label "sweing" is the source's spelling; it is corrected.
    """
    raw = pd.read_csv(path)
    raw["department"] = raw["department"].str.strip().replace({"sweing": "sewing"})
    raw["period_date"] = pd.to_datetime(raw["date"], format="%m/%d/%Y")

    df = pd.DataFrame(
        {
            "period_date": raw["period_date"],
            "data_as_of": raw["period_date"].max(),
            "site": "garment_factory",
            "department": raw["department"],
            "crew_id": raw["department"] + "-" + raw["team"].astype(str).str.zfill(2),
            "present_headcount": raw["no_of_workers"].astype(float),
            "shift_minutes": float(GARMENT_SHIFT_MINUTES),
            "overtime_minutes": raw["over_time"].astype(float),
            "disruption_minutes": raw["idle_time"].astype(float) * raw["idle_men"].astype(float),
            "style_changes": raw["no_of_style_change"].astype(float),
            "output_actual": raw["actual_productivity"].astype(float),
            "output_target": raw["targeted_productivity"].astype(float),
            "source_dataset": GARMENT_SOURCE,
        }
    )
    crew_median = df.groupby("crew_id")["present_headcount"].transform("median")
    df["scheduled_headcount"] = np.maximum(crew_median, df["present_headcount"])
    return coerce(df, GARMENT_SOURCE)


ADAPTERS = {"garment": load_garment}
