"""The retail migrations go from `inventoried` to `implemented` through G1 and G2.

Solved when (`industry-packs`): "RET-001 to RET-003 are `implemented`, with valid G1 and G2
records". `rehearsal_support.py` has the story and its checks.
"""

from __future__ import annotations

from rehearsal_support import RehearsalChecks
from root_migrations import RETAIL


class TestRetail(RehearsalChecks):
    """One story per migration, each on a copy of its own."""

    migrations = tuple(sorted(RETAIL))
