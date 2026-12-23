"""Synthetic transforms of the transform conformance suite, with their SQL and output contracts.

Each one exercises one materialization or pattern on top of the committed RET-001 transforms. The
negative tests add a dependency cycle and a history whose contract does not fit its pattern. The
transforms of the other SPEC 32 patterns are in `pattern_fixtures.py`.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from io import StringIO
from typing import Any

from estate_project import Project
from ruamel.yaml import YAML

# Committed by the problem (RET-001).
STAGING = "tr.staging.sales.stg_salesdb__sales_order"
MART = "tr.mart.retail.monthly_net_revenue"

# Written by this suite into a project copy.
MERGE = "tr.staging.sales.orders_current"
APPEND = "tr.intermediate.sales.order_events"
TABLE = "tr.intermediate.sales.large_orders"
OVERWRITE = "tr.mart.sales.daily_orders"
TEST_TRANSFORMS = (MERGE, APPEND, TABLE, OVERWRITE)
EVERY_TRANSFORM = (STAGING, MART, *TEST_TRANSFORMS)
# Upstream first. Several orders are right; these pairs must hold in every one.
DEPENDS_ON = {
    MART: {STAGING},
    APPEND: {STAGING},
    TABLE: {STAGING},
    OVERWRITE: {STAGING},
    MERGE: set(),
    STAGING: set(),
}
LARGE = Decimal(5_000_000)
# Written only by negative tests.
SPEC_FOLDER = "transforms/intermediate/sales"
CYCLE_A = "tr.intermediate.sales.cycle_a"
CYCLE_B = "tr.intermediate.sales.cycle_b"
SCD2 = "tr.intermediate.sales.customer_history"


def write_files(project: Project, files: Mapping[str, str]) -> None:
    """Write text files into a project."""
    for name, text in files.items():
        path = project.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


OWNER = "retail-owner@example.com"


def contract(
    contract_id: str,
    name: str,
    kind: str,
    transform_id: str,
    properties: list[dict[str, Any]],
    purpose: str,
    schema: str | None = None,
) -> str:
    """YAML of an ODCS contract. `schema` gives it a DuckDB server with that schema."""
    domain = contract_id.split(".")[1]
    data: dict[str, Any] = {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": contract_id,
        "name": name,
        "version": "1.0.0",
        "status": "draft",
        "domain": domain,
        "description": {
            "purpose": purpose,
            "usage": "Synthetic relation of the conformance suite.",
        },
        "team": {"name": "retail-data", "members": [{"username": OWNER, "role": "owner"}]},
        "schema": [
            {
                "name": name,
                "physicalName": name,
                "physicalType": "table",
                "properties": [
                    {"classification": "internal", "description": f"Column {p['name']}.", **p}
                    for p in properties
                ],
            }
        ],
        "customProperties": [
            {"property": "harness.kind", "value": kind},
            {"property": "harness.transform", "value": transform_id},
        ],
    }
    if schema is not None:
        data["servers"] = [
            {
                "server": "duckdb-local",
                "type": "duckdb",
                "database": ".local/target.duckdb",
                "schema": schema,
            }
        ]
    return dump(data)


def dump(data: Any) -> str:
    """YAML text of plain data."""

    yaml = YAML()
    yaml.width = 4096
    stream = StringIO()
    yaml.dump(data, stream)
    return stream.getvalue()


def column(name: str, logical: str, **more: Any) -> dict[str, Any]:
    """A contract property, required unless `more` says otherwise."""
    return {"name": name, "logicalType": logical, "required": True, **more}


def extra_files() -> dict[str, str]:
    """Spec, SQL and output contract of every test transform, by path."""
    files: dict[str, str] = {}

    # Incremental merge on the latest state of an order. Every change moves `modified_at`.
    files["transforms/staging/sales/orders_current.transform.yaml"] = dump(
        {
            "id": MERGE,
            "layer": "staging",
            "pattern": "select",
            "description": "Latest state of every order, merged on order_id.",
            "output": {"contract": "in.sales.orders_current", "name": "stg_orders_current"},
            "inputs": {"sales_order": "land.sales.sales_order"},
            "sql": "orders_current.sql",
            "materialization": "incremental",
            "incremental": {
                "strategy": "merge",
                "unique_key": ["order_id"],
                "cursor": {"column": "modified_at", "lookback": {"value": 1, "unit": "hour"}},
            },
            "grain": ["order_id"],
            "owner": OWNER,
        }
    )
    files["transforms/staging/sales/orders_current.sql"] = (
        "select\n"
        "    order_id,\n"
        "    case status\n"
        "        when 'F' then 'fulfilled'\n"
        "        when 'P' then 'pending'\n"
        "        when 'C' then 'cancelled'\n"
        "    end as order_status,\n"
        "    is_deleted,\n"
        "    modified_at\n"
        "from sales_order\n"
    )
    files["catalog/contracts/input/in.sales.orders_current.odcs.yaml"] = contract(
        "in.sales.orders_current",
        "stg_orders_current",
        "in",
        MERGE,
        [
            column("order_id", "integer", primaryKey=True),
            column("order_status", "string"),
            column("is_deleted", "boolean"),
            column("modified_at", "timestamp"),
        ],
        "Latest state of every order.",
    )

    # Incremental append of order events: only columns that never change after an order is made.
    # Rows of the lookback whose key is already there are not added again (Q-042).
    files["transforms/intermediate/sales/order_events.transform.yaml"] = dump(
        {
            "id": APPEND,
            "layer": "intermediate",
            "pattern": "fact_transaction",
            "keys": ["order_id"],
            "description": "One row per order event, appended by order time.",
            "output": {"contract": "in.sales.order_events", "name": "int_order_events"},
            "inputs": {"orders": STAGING},
            "sql": "order_events.sql",
            "materialization": "incremental",
            "incremental": {
                "strategy": "append",
                "unique_key": ["order_id"],
                "cursor": {"column": "ordered_at", "lookback": {"value": 1, "unit": "day"}},
            },
            "grain": ["order_id"],
            "owner": OWNER,
        }
    )
    files["transforms/intermediate/sales/order_events.sql"] = (
        "select order_id, ordered_at, region_code, customer_id, gross_amount\nfrom orders\n"
    )
    files["catalog/contracts/input/in.sales.order_events.odcs.yaml"] = contract(
        "in.sales.order_events",
        "int_order_events",
        "in",
        APPEND,
        [
            column("order_id", "integer", primaryKey=True),
            column("ordered_at", "timestamp"),
            column("region_code", "string"),
            column("customer_id", "integer"),
            column("gross_amount", "number", physicalType="decimal(18,2)"),
        ],
        "Order events.",
    )

    # A table with a parameter that has a default.
    files["transforms/intermediate/sales/large_orders.transform.yaml"] = dump(
        {
            "id": TABLE,
            "layer": "intermediate",
            "pattern": "select",
            "description": "Orders of at least a minimum amount.",
            "output": {"contract": "in.sales.large_orders", "name": "int_large_orders"},
            "inputs": {"orders": "in.sales.orders"},
            "sql": "large_orders.sql",
            "materialization": "table",
            "grain": ["order_id"],
            "parameters": {"min_amount": {"type": "number", "default": int(LARGE)}},
            "owner": OWNER,
        }
    )
    files["transforms/intermediate/sales/large_orders.sql"] = (
        "select order_id, region_code, gross_amount\nfrom orders\n"
        "where gross_amount >= :min_amount\n"
    )
    files["catalog/contracts/input/in.sales.large_orders.odcs.yaml"] = contract(
        "in.sales.large_orders",
        "int_large_orders",
        "in",
        TABLE,
        [
            column("order_id", "integer", primaryKey=True),
            column("region_code", "string"),
            column("gross_amount", "number", physicalType="decimal(18,2)"),
        ],
        "Large orders.",
    )

    # Daily snapshot, overwritten by day. Its rows depend only on columns that never change.
    files["transforms/mart/sales/daily_orders.transform.yaml"] = dump(
        {
            "id": OVERWRITE,
            "layer": "mart",
            "pattern": "fact_periodic_snapshot",
            "snapshot_period": "day",
            "description": "Orders and gross amount by day and region.",
            "output": {"contract": "mart.sales.daily_orders", "name": "mart_daily_orders"},
            "inputs": {"orders": "in.sales.orders"},
            "sql": "daily_orders.sql",
            "materialization": "incremental",
            "incremental": {
                "strategy": "insert_overwrite",
                "unique_key": ["order_date"],
                "cursor": {"column": "order_date", "lookback": {"value": 1, "unit": "day"}},
            },
            "grain": ["order_date", "region"],
            "physical": {
                "table_format": "native",
                "partition_by": [{"column": "order_date", "transform": "month"}],
                "cluster_by": ["region"],
                "optional": True,
            },
            "owner": OWNER,
        }
    )
    files["transforms/mart/sales/daily_orders.sql"] = (
        "select\n"
        "    order_date,\n"
        "    region_code as region,\n"
        "    count(*) as order_count,\n"
        "    sum(gross_amount) as gross_amount\n"
        "from orders\n"
        "group by order_date, region_code\n"
    )
    files["catalog/contracts/target/mart.sales.daily_orders.odcs.yaml"] = contract(
        "mart.sales.daily_orders",
        "mart_daily_orders",
        "mart",
        OVERWRITE,
        [
            column("order_date", "date", primaryKey=True),
            column("region", "string", primaryKey=True),
            column("order_count", "integer"),
            column("gross_amount", "number"),
        ],
        "Orders and gross amount by day and region.",
    )
    return files


# --- transforms of negative tests ---------------------------------------------------------------


def _intermediate(
    transform_id: str, alias: str, source: str, sql: str | None = None, **more: Any
) -> dict[str, str]:
    """Spec and SQL of a small table built from one input, without an output contract."""
    name = transform_id.rsplit(".", 1)[1]
    spec = {
        "id": transform_id,
        "layer": "intermediate",
        "description": "Synthetic transform of a negative test.",
        "output": {"name": name},
        "inputs": {alias: source},
        "sql": f"{name}.sql",
        "materialization": "table",
        "grain": ["order_id"],
        "owner": OWNER,
        **more,
    }
    text = sql or f"select order_id, customer_id, region_code from {alias}\n"  # noqa: S608
    return {f"{SPEC_FOLDER}/{name}.transform.yaml": dump(spec), f"{SPEC_FOLDER}/{name}.sql": text}


def add_cycle(project: Project) -> None:
    """Two transforms that read each other."""
    write_files(project, _intermediate(CYCLE_A, "b", CYCLE_B))
    write_files(project, _intermediate(CYCLE_B, "a", CYCLE_A))


def add_scd2(project: Project) -> None:
    """A customer history that writes its own validity, with a contract where no version is open.

    `dimension_scd2` writes these columns itself, and `valid_to` is null in an open version.
    """
    files = _intermediate(
        SCD2,
        "orders",
        "in.sales.orders",
        sql="select customer_id, region_code, ordered_at as valid_from, ordered_at as valid_to,\n"
        "    is_deleted as is_current\nfrom orders\n",
        output={"contract": "in.sales.customer_history", "name": "customer_history"},
        grain=["customer_id", "valid_from"],
        pattern="dimension_scd2",
        natural_key=["customer_id"],
        tracked_columns=["region_code"],
        valid_from="valid_from",
        valid_to="valid_to",
        is_current="is_current",
        hard_deletes="ignore",
    )
    files["catalog/contracts/input/in.sales.customer_history.odcs.yaml"] = contract(
        "in.sales.customer_history",
        "customer_history",
        "in",
        SCD2,
        [
            column("customer_id", "integer", primaryKey=True),
            column("region_code", "string"),
            column("valid_from", "timestamp", primaryKey=True),
            column("valid_to", "timestamp"),
            column("is_current", "boolean"),
        ],
        "History of the region of every customer.",
    )
    write_files(project, files)
