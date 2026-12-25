"""The marketing migrations go from `inventoried` to `implemented` through G1 and G2.

Solved when (`marketing-pack`): "MKT-001 and MKT-002 are `implemented`, with valid G1 and G2
records". `rehearsal_support.py` has the story and its checks.
"""

from __future__ import annotations

from rehearsal_support import RehearsalChecks
from root_migrations import MARKETING


class TestMarketing(RehearsalChecks):
    """One story per migration, each on a copy of its own."""

    migrations = tuple(sorted(MARKETING))
