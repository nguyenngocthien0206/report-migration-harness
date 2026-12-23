"""Synthetic transforms, one or two per SPEC 32 pattern, over land tables that a test rewrites.

The specs, contracts and canonical SQL are here; the rows of the sources over time and the Python
model of what each run must leave are in `pattern_model.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
from estate_project import Project, create
from transform_fixtures import OWNER, column, contract, dump, write_files
from transform_support import TARGET

LANDING_SCHEMA = "landing_patterns"
REFERENCE_SCHEMA = "reference"

type Columns = list[dict[str, Any]]


def _id(name: str) -> str:
    return f"tr.intermediate.sales.{name}"


SCD0 = _id("item_first")
SCD1 = _id("item_latest")
SCD2 = _id("item_history")  # hard_deletes: close
SCD2_IGNORE = _id("item_history_open")  # hard_deletes: ignore, other column names and order
SCD2_PAIR = _id("pair_history")  # a key of two columns
SNAPSHOT_CHECK = _id("item_check_snapshot")
SNAPSHOT_TIME = _id("item_time_snapshot")
ACCUMULATING = _id("item_progress")
BRIDGE = _id("account_people")
CALENDAR = _id("calendar_full")  # every column, weeks from Sunday, fiscal year from April
CALENDAR_VIEW = _id("calendar_short")  # some columns, weeks from Monday, fiscal year from October
LATE = _id("event_facts")  # incremental fact with an unknown member

# Patterns that keep rows between runs, and those of them whose versions follow `--run-at`.
STATEFUL = (SCD0, SCD1, SCD2, SCD2_IGNORE, SCD2_PAIR, SNAPSHOT_CHECK, SNAPSHOT_TIME, ACCUMULATING)
RUN_AT_HISTORIES = (SCD2, SCD2_IGNORE, SCD2_PAIR, SNAPSHOT_CHECK)
HISTORIES = (*RUN_AT_HISTORIES, SNAPSHOT_TIME)
PATTERN_TRANSFORMS = (*STATEFUL, BRIDGE, CALENDAR, CALENDAR_VIEW, LATE)

UNKNOWN = -1
LOOKBACK_DAYS = 2
MONEY = "decimal(18,2)"
SHARE = "decimal(9,6)"

# --- sources: DuckDB types of the tables that a test writes straight into the target ------------

SOURCES: dict[str, dict[str, str]] = {
    "pattern_item": {
        "item_id": "BIGINT",
        "region": "VARCHAR",
        "grade": "VARCHAR",
        "note": "VARCHAR",
        "amount": "DECIMAL(18,2)",
        "changed_at": "TIMESTAMP",
        "ordered_at": "TIMESTAMP",
        "shipped_at": "TIMESTAMP",
        "delivered_on": "DATE",
    },
    "pattern_pair": {"part_a": "VARCHAR", "part_b": "VARCHAR", "label": "VARCHAR"},
    "pattern_share": {"account_id": "BIGINT", "person_id": "BIGINT", "share": "DECIMAL(9,6)"},
    "pattern_event": {
        "event_id": "BIGINT",
        "member_code": "VARCHAR",
        "event_at": "TIMESTAMP",
        "amount": "DECIMAL(18,2)",
    },
    "pattern_member": {"member_code": "VARCHAR", "member_key": "BIGINT"},
    "pattern_holiday": {"holiday_date": "DATE", "holiday_name": "VARCHAR"},
}
LOGICAL = {
    "BIGINT": "integer",
    "VARCHAR": "string",
    "TIMESTAMP": "timestamp",
    "DATE": "date",
    "BOOLEAN": "boolean",
}
HOLIDAYS = "ref.sales.pattern_holiday"


def _land(name: str) -> str:
    return f"land.sales.{name}"


def source_table(name: str) -> str:
    """Where a source is in the target of `dev`."""
    schema = REFERENCE_SCHEMA if name == "pattern_holiday" else LANDING_SCHEMA
    return f"dev_{schema}.{name}"


def write_source(project: Project, name: str, rows: Sequence[Mapping[str, Any]]) -> None:
    """Replace a source table with these rows, as an ingestion run would."""
    columns = SOURCES[name]
    table = source_table(name)
    body = ", ".join(f"{column} {kind}" for column, kind in columns.items())
    marks = ", ".join("?" for _ in columns)
    path = project.root / TARGET
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as connection:
        connection.execute(f"create schema if not exists {table.partition('.')[0]}")
        connection.execute(f"create or replace table {table} ({body})")
        for row in rows:
            assert set(row) == set(columns), f"{name}: {sorted(set(row) ^ set(columns))}"
            values = [row[column] for column in columns]
            connection.execute(f"insert into {table} values ({marks})", values)  # noqa: S608


def _source_contracts() -> dict[str, str]:
    files = {}
    for name, columns in SOURCES.items():
        properties = [
            column(c, "number", physicalType=kind.lower())
            if kind.startswith("DECIMAL")
            else column(c, LOGICAL[kind])
            for c, kind in columns.items()
        ]
        if name == "pattern_holiday":
            folder, contract_id, kind, schema = "reference", HOLIDAYS, "ref", REFERENCE_SCHEMA
        else:
            folder, contract_id, kind, schema = "landing", _land(name), "land", LANDING_SCHEMA
        files[f"catalog/contracts/{folder}/{contract_id}.odcs.yaml"] = contract(
            contract_id, name, kind, "", properties, f"Synthetic source {name}.", schema
        )
    return files


# --- transforms ---------------------------------------------------------------------------------


def pattern_files(
    transform_id: str,
    spec: Mapping[str, Any],
    properties: Columns,
    sql: str | None,
) -> dict[str, str]:
    """Spec, contract and SQL of one intermediate transform, by path."""
    name = transform_id.rsplit(".", 1)[1]
    folder = f"transforms/intermediate/sales/{name}"
    contract_id = f"in.sales.{name}"
    keys = spec["grain"]
    declared = [{**p, "primaryKey": True} if p["name"] in keys else p for p in properties]
    data: dict[str, Any] = {
        "id": transform_id,
        "layer": "intermediate",
        "description": f"Synthetic transform {name} of the pattern suite.",
        "output": {"contract": contract_id, "name": f"int_{name}"},
        "materialization": "table",
        "owner": OWNER,
        **spec,
    }
    files = {}
    if sql is not None:
        data["sql"] = f"{name}.sql"
        files[f"{folder}.sql"] = sql
    files[f"{folder}.transform.yaml"] = dump(data)
    files[f"catalog/contracts/input/{contract_id}.odcs.yaml"] = contract(
        contract_id, f"int_{name}", "in", transform_id, declared, f"Synthetic relation {name}."
    )
    return files


def select(columns: Sequence[str], alias: str) -> str:
    """Canonical SQL that takes columns as they are."""
    listed = ",\n    ".join(columns)
    return f"select\n    {listed}\nfrom {alias}\n"


ITEM: dict[str, dict[str, Any]] = {
    "item_id": column("item_id", "integer"),
    "region": column("region", "string"),
    "grade": column("grade", "string", required=False),
    "note": column("note", "string", required=False),
    "amount": column("amount", "number", physicalType=MONEY),
    "changed_at": column("changed_at", "timestamp"),
    "ordered_at": column("ordered_at", "timestamp"),
    "shipped_at": column("shipped_at", "timestamp", required=False),
    "delivered_on": column("delivered_on", "date", required=False),
}
ITEMS = {"items": _land("pattern_item")}


def validity(start: str = "valid_from", end: str = "valid_to", flag: str | None = None) -> Columns:
    """The columns that a history pattern writes itself."""
    found = [column(start, "timestamp"), column(end, "timestamp", required=False)]
    return [*found, column(flag, "boolean")] if flag else found


def item_columns(*names: str) -> Columns:
    return [ITEM[name] for name in names]


BUSINESS = ("item_id", "region", "grade", "note", "amount")


def _upserts() -> dict[str, str]:
    files = pattern_files(
        SCD0,
        {
            "pattern": "dimension_scd0",
            "natural_key": ["item_id"],
            "grain": ["item_id"],
            "inputs": ITEMS,
        },
        item_columns(*BUSINESS),
        select(BUSINESS, "items"),
    )
    files |= pattern_files(
        SCD1,
        {
            "pattern": "dimension_scd1",
            "natural_key": ["item_id"],
            "grain": ["item_id"],
            "inputs": ITEMS,
        },
        [column("item_key", "string"), *item_columns(*BUSINESS)],
        select(("surrogate_key(item_id, grade) as item_key", *BUSINESS), "items"),
    )
    names = ("item_id", "region", "ordered_at", "shipped_at", "delivered_on")
    return files | pattern_files(
        ACCUMULATING,
        {
            "pattern": "fact_accumulating_snapshot",
            "milestones": ["shipped_at", "delivered_on"],
            "grain": ["item_id"],
            "inputs": ITEMS,
        },
        item_columns(*names),
        select(names, "items"),
    )


def _histories() -> dict[str, str]:
    files = pattern_files(
        SCD2,
        {
            "pattern": "dimension_scd2",
            "natural_key": ["item_id"],
            "tracked_columns": ["region", "grade"],
            "valid_from": "valid_from",
            "valid_to": "valid_to",
            "is_current": "is_current",
            "hard_deletes": "close",
            "grain": ["item_id", "valid_from"],
            "inputs": ITEMS,
        },
        [*item_columns(*BUSINESS), *validity(flag="is_current")],
        select(BUSINESS, "items"),
    )
    files |= pattern_files(
        SCD2_IGNORE,
        {
            "pattern": "dimension_scd2",
            "natural_key": ["item_id"],
            "tracked_columns": ["region", "grade"],
            "valid_from": "effective_from",
            "valid_to": "effective_to",
            "is_current": "is_latest",
            "hard_deletes": "ignore",
            "grain": ["item_id", "effective_from"],
            "inputs": ITEMS,
        },
        [
            *item_columns("item_id"),
            *validity("effective_from", "effective_to", "is_latest"),
            *item_columns("region", "grade", "note", "amount"),
        ],
        select(BUSINESS, "items"),
    )
    pair = ("part_a", "part_b", "label")
    files |= pattern_files(
        SCD2_PAIR,
        {
            "pattern": "dimension_scd2",
            "natural_key": ["part_a", "part_b"],
            "tracked_columns": ["label"],
            "valid_from": "valid_from",
            "valid_to": "valid_to",
            "is_current": "is_current",
            "hard_deletes": "close",
            "grain": ["part_a", "part_b", "valid_from"],
            "inputs": {"pairs": _land("pattern_pair")},
        },
        [*(column(name, "string") for name in pair), *validity(flag="is_current")],
        select(pair, "pairs"),
    )
    files |= pattern_files(
        SNAPSHOT_CHECK,
        {
            "pattern": "snapshot",
            "unique_key": ["item_id"],
            "strategy": "check",
            "check_columns": ["region", "grade"],
            "grain": ["item_id", "valid_from"],
            "inputs": ITEMS,
        },
        [*item_columns(*BUSINESS), *validity()],
        select(BUSINESS, "items"),
    )
    stamped = (*BUSINESS, "changed_at")
    return files | pattern_files(
        SNAPSHOT_TIME,
        {
            "pattern": "snapshot",
            "unique_key": ["item_id"],
            "strategy": "timestamp",
            "updated_at": "changed_at",
            "grain": ["item_id", "valid_from"],
            "inputs": ITEMS,
        },
        [*item_columns(*stamped), *validity()],
        select(stamped, "items"),
    )


def _bridge() -> dict[str, str]:
    names = ("account_id", "person_id", "share")
    return pattern_files(
        BRIDGE,
        {
            "pattern": "bridge",
            "keys": ["account_id", "person_id"],
            "weight": "share",
            "grain": ["account_id", "person_id"],
            "inputs": {"shares": _land("pattern_share")},
        },
        [
            column("account_id", "integer"),
            column("person_id", "integer"),
            column("share", "number", physicalType=SHARE),
        ],
        select(names, "shares"),
    )


# Columns of the core pack's calendar, in its order: logical type by name.
CALENDAR_COLUMNS = {
    "calendar_date": "date",
    "calendar_year": "integer",
    "calendar_quarter": "integer",
    "calendar_month": "integer",
    "month_start_date": "date",
    "month_end_date": "date",
    "quarter_start_date": "date",
    "quarter_end_date": "date",
    "week_start_date": "date",
    "iso_year": "integer",
    "iso_week": "integer",
    "day_of_week": "integer",
    "is_weekend": "boolean",
    "fiscal_year": "integer",
    "fiscal_quarter": "integer",
    "fiscal_month": "integer",
    "is_holiday": "boolean",
    "holiday_name": "string",
}
# Not in the order of the pack, and without some of its columns.
SHORT_CALENDAR = (
    "holiday_name",
    "calendar_date",
    "fiscal_month",
    "week_start_date",
    "fiscal_year",
    "iso_year",
    "iso_week",
)
CALENDAR_FIELDS: dict[str, dict[str, Any]] = {
    # ISO year edges of 2026/2027 (week 53) and 2027/2028, and the leap day of 2028.
    CALENDAR: {
        "start": "2026-12-25",
        "end": "2028-03-05",
        "fiscal_year_start_month": 4,
        "week_start": "sunday",
    },
    CALENDAR_VIEW: {
        "start": "2025-09-28",
        "end": "2026-01-04",
        "fiscal_year_start_month": 10,
        "week_start": "monday",
    },
}


def calendar_files(
    transform_id: str,
    fields: Mapping[str, Any],
    names: Sequence[str],
    materialization: str = "table",
) -> dict[str, str]:
    """A calendar with some columns. It has no SQL and no inputs."""
    spec = {
        "pattern": "calendar",
        "holidays_ref": HOLIDAYS,
        "grain": ["calendar_date"],
        "materialization": materialization,
        **fields,
    }
    properties = [
        column(name, CALENDAR_COLUMNS.get(name, "string"), required=name != "holiday_name")
        for name in names
    ]
    return pattern_files(transform_id, spec, properties, None)


def _late_facts() -> dict[str, str]:
    return pattern_files(
        LATE,
        {
            "pattern": "fact_transaction",
            "keys": ["member_key"],
            "unknown_member": UNKNOWN,
            "materialization": "incremental",
            "incremental": {
                "strategy": "merge",
                "unique_key": ["event_id"],
                "cursor": {
                    "column": "event_at",
                    "lookback": {"value": LOOKBACK_DAYS, "unit": "day"},
                },
            },
            "grain": ["event_id"],
            "inputs": {"events": _land("pattern_event"), "members": _land("pattern_member")},
        },
        [
            column("event_id", "integer"),
            column("member_key", "integer"),
            column("event_at", "timestamp"),
            column("amount", "number", physicalType=MONEY),
        ],
        "select\n"
        "    e.event_id,\n"
        "    coalesce(m.member_key, :unknown_member) as member_key,\n"
        "    e.event_at,\n"
        "    e.amount\n"
        "from events as e\n"
        "left join members as m on m.member_code = e.member_code\n",
    )


BANDS = {name: _id(f"share_band_{name}") for name in ("latest", "history")}


def add_bands(project: Project) -> None:
    """Dimensions whose key is a number that the contract rounds to two decimals."""
    base = {"natural_key": ["share"], "inputs": {"shares": _land("pattern_share")}}
    latest = {"pattern": "dimension_scd1", "grain": ["share"], **base}
    history = {
        "pattern": "dimension_scd2",
        "tracked_columns": ["account_id"],
        "valid_from": "valid_from",
        "valid_to": "valid_to",
        "is_current": "is_current",
        "hard_deletes": "ignore",
        "grain": ["share", "valid_from"],
        **base,
    }
    columns = [column("share", "number", physicalType=MONEY), column("account_id", "integer")]
    sql = select(("share", "account_id"), "shares")
    files = pattern_files(BANDS["latest"], latest, columns, sql)
    versions = [*columns, *validity(flag="is_current")]
    write_files(project, files | pattern_files(BANDS["history"], history, versions, sql))


def every_pattern_file() -> dict[str, str]:
    """Every file of the suite's transforms and sources."""
    files = _source_contracts() | _upserts() | _histories() | _bridge() | _late_facts()
    files |= calendar_files(CALENDAR, CALENDAR_FIELDS[CALENDAR], tuple(CALENDAR_COLUMNS))
    return files | calendar_files(
        CALENDAR_VIEW, CALENDAR_FIELDS[CALENDAR_VIEW], SHORT_CALENDAR, "view"
    )


def pattern_project(target: Path) -> Project:
    """A project copy with the pattern transforms, and empty sources."""
    project = create(target, estate=False)
    write_files(project, every_pattern_file())
    for name in SOURCES:
        write_source(project, name, [])
    return project
