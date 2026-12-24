"""`harness verify RET-003` is green at the root, with committed evidence (`industry-packs`).

Inventory turnover by store: the oracle is the snapshot that the procedure gave for the second
quarter of 2026. A snapshot answers one call only (Q-078), so V9 has one case. The first quarter is
compared here, straight from the mart that verify built, with the golden answer of the demo estate.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any

import duckdb
import pytest
from root_migrations import RET_003, ROOT, golden_file
from root_support import Fresh, RootChecks, manifest_of
from verify_support import TARGET, TRANSFORM_BINDINGS

SOURCE = "inventory/sources/snapshots/ret_003_inventory_turnover_2026Q2.csv"
SECOND, FIRST = "2026-04-01", "2026-01-01"
# Rounded in both: money to 2 decimals, the ratio to 4.
DECIMALS = {"CogsVND": 2, "AvgInventoryVND": 2, "Turnover": 4}


class TestRet003(RootChecks):
    """V1 to V9 and V13, V8 with cost of goods sold, average inventory and turnover."""

    root = RET_003

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    @pytest.mark.parametrize(("quarter", "golden"), [(FIRST, "2026q1"), (SECOND, "2026q2")])
    def test_the_mart_equals_the_report_of_both_quarters(
        self, fresh: Fresh, binding: str, quarter: str, golden: str
    ) -> None:
        """The second quarter is the control: it shows that this reads the mart as V9 does."""
        rows = mart_rows(fresh, binding, quarter)
        wanted = {
            row["StoreCode"]: {name: Decimal(row[name]) for name in DECIMALS}
            for row in golden_file("RET-003", golden)
        }
        assert wanted
        assert rows == wanted


def mart_rows(fresh: Fresh, binding: str, quarter: str) -> dict[str, dict[str, Decimal]]:
    """The measures by store of one quarter of the mart in the sandbox, as the case filters it.

    The names of the columns and the filter come from the parity block of the manifest.
    """
    project, manifest = manifest_of(RET_003)
    parity = manifest.data["parity"]
    (case,) = parity["cases"]
    where = str(case["target_filter"])
    assert where.count(SECOND) == 1, f"the case filters no quarter {SECOND}: {where}"
    (spec,) = [
        artifact.data
        for artifact in (project.artifacts[path] for path in manifest.data["transforms"])
        if artifact.data["output"]["contract"] == RET_003.contract
    ]
    table = f'sbx_ret_003_{binding}_marts."{spec["output"]["name"]}"'
    columns = [parity["keys"]["StoreCode"], *(parity["measures"][m]["column"] for m in DECIMALS)]
    query = f"select {', '.join(columns)} from {table} where {where.replace(SECOND, quarter)}"  # noqa: S608
    assert fresh.done.code in (0, 1), fresh.done.text[:3000]
    with duckdb.connect(str(fresh.project.root / TARGET), read_only=True) as connection:
        found: list[tuple[Any, ...]] = connection.execute(query).fetchall()
    rows = {
        str(store): {
            name: round(Decimal(str(value)), DECIMALS[name])
            for name, value in zip(DECIMALS, values, strict=True)
        }
        for store, *values in found
    }
    assert len(rows) == len(found), "a store has two rows"
    return rows


def test_the_oracle_is_the_exported_snapshot() -> None:
    """The protected copy of the migration has the bytes that the inventory recorded."""
    _, manifest = manifest_of(RET_003)
    path = ROOT / RET_003.folder / str(manifest.data["legacy"]["oracle"]["snapshot"])
    assert path.is_file(), path
    content = path.read_bytes()
    assert content == (ROOT / SOURCE).read_bytes()
    recorded = (ROOT / f"{SOURCE}.sha256").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256(content).hexdigest() == recorded
