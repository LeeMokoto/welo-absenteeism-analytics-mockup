"""Productive capacity at crew-day grain.

The absence pipeline (``welo_pipeline``) works per employee per month. This
package works per crew per day: how many of a crew's scheduled minutes turned
into effective work once absence, fatigue or heat, presenteeism and operational
disruption are taken out, checked against what the crew actually produced.

Stages, one module each:

- ``schema``: the canonical crew-day columns, required and optional.
- ``adapters``: source-specific loaders that return that schema.
- ``compute``: the capacity accounting, minutes in and minutes lost.
- ``validate``: does capacity track output, and how much does each driver explain.

Nothing here is keyed by person. A crew is the smallest unit.
"""

from .compute import CapacityParams, compute_capacity  # noqa: F401
from .schema import CREW_DAY_COLUMNS, REQUIRED_COLUMNS  # noqa: F401
