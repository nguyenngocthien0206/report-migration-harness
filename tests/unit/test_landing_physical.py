"""Physical design of a landing contract is the property `harness.physical` (SPEC 31, D-051)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.lint import lint

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

LAND = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
PARTITION = "partition_by: [{column: order_date, transform: month}]"
COLUMN = "{name: order_date, logicalType: timestamp,"


@pytest.mark.parametrize(
    "block",
    [
        PARTITION,
        "partition_by: [{column: order_id, transform: bucket(16)}]\n      sort_by: [order_date]",
        "table_format: iceberg\n      file_format: parquet\n      compression: zstd",
    ],
)
def test_a_physical_design_passes(project: Path, edit: Edit, block: str) -> None:
    edit(LAND, PARTITION, block)
    assert not lint(project).findings


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        ("transform: month", "transform: week", "transform"),
        (PARTITION, "table_format: parquet", "table_format"),
        (PARTITION, "retention_class: landing_90d", "retention_class"),
        (PARTITION, "partitions: [order_date]", "partitions"),
    ],
)
def test_a_wrong_value_is_reported(
    edit: Edit, expect_finding: Expect, old: str, new: str, text: str
) -> None:
    edit(LAND, old, new)
    expect_finding(LAND, "CON-001", "harness.physical", text)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("{column: order_date, transform", "{column: order_dat, transform"),
        ("cluster_by: [order_id]", "cluster_by: [order_dat]"),
        ("cluster_by: [order_id]", "sort_by: [order_dat]"),
    ],
)
def test_an_unknown_column_is_reported(
    edit: Edit, expect_finding: Expect, old: str, new: str
) -> None:
    edit(LAND, old, new)
    expect_finding(LAND, "CON-001", "unknown column `order_dat`", "Did you mean `order_date`?")


@pytest.mark.parametrize("field", ["partitioned: true", "partitionKeyPosition: 1"])
def test_the_partition_fields_of_odcs_are_refused(
    edit: Edit, expect_finding: Expect, field: str
) -> None:
    edit(LAND, COLUMN, f"{COLUMN} {field},")
    expect_finding(LAND, "CON-001", field.partition(":")[0], "harness.physical")


def test_a_physical_key_of_its_own_is_no_odcs(edit: Edit, expect_finding: Expect) -> None:
    edit(LAND, "slaProperties:\n", "physical: {cluster_by: [order_id]}\nslaProperties:\n")
    expect_finding(LAND, "CON-001", "physical")
