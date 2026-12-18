"""Rows of every legacy table, built from a fixed seed."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from estate import data_marketing, data_retail, data_telco

type Row = dict[str, Any]
type Tables = dict[str, list[Row]]

SEED = 20260703


@dataclass(frozen=True, slots=True)
class Estate:
    """Rows per database and table."""

    tables: dict[str, Tables]

    def rows(self, database: str, table: str) -> list[Row]:
        """Return the rows of a table. A table that is not given is empty."""
        return self.tables.get(database, {}).get(table, [])


def build(scale: int = 1, seed: int = SEED) -> Estate:
    """Build the whole estate. The same arguments always give the same rows."""

    def source(name: str) -> random.Random:
        # One generator per database, so that a change in one does not move the others.
        return random.Random(f"{seed}:{name}")  # noqa: S311 - synthetic data, not security

    return Estate(
        {
            "SalesDB": data_retail.build(source("SalesDB"), scale),
            "BssDB": data_telco.build(source("BssDB"), scale),
            "MktDB": data_marketing.build(source("MktDB"), scale),
        }
    )
