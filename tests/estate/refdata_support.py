"""The test project `tests/fixtures/refdata/tel003` and what its marts must hold (SPEC 33).

The marts are recomputed here in Python from the rows of the demo estate and the text of a channel
map, so the before and after of an impact report have a second source. Used by the transform
conformance suite and by the tests of `harness refdata impact`.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import shutil
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from estate_project import Project, create
from estate_support import ROOT, UTC_PLUS_7, built

type Row = dict[str, Any]
type Key = tuple[Any, ...]
type Table = dict[Key, Row]

FIXTURE = ROOT / "tests" / "fixtures" / "refdata" / "tel003"
CHANNEL_MAP = "ref.telco.recharge_channel_map"
MAP_SPEC = "reference_data/telco/recharge_channel_map.refdata.yaml"
MAP_CSV = "reference_data/telco/recharge_channel_map.csv"
MAP_RECORD = "reference_data/telco/recharge_channel_map.approval.yaml"
MAP_CONTRACT = f"catalog/contracts/reference/{CHANNEL_MAP}.odcs.yaml"
HEADER = "source_code,channel,valid_from,valid_to\n"

STAGING = "tr.staging.telco.stg_bssdb__recharge"
CHANNELS = "tr.intermediate.telco.recharge_channels"
DAILY = "mart.telco.recharge_daily"
MONTHLY = "mart.telco.recharge_monthly"
DIRECTORY = "mart.telco.channel_directory"
BUILDS = {contract: f"tr.{contract}" for contract in (DAILY, MONTHLY, DIRECTORY)}
GRAIN: dict[str, tuple[str, ...]] = {
    DAILY: ("recharge_date", "channel"),
    MONTHLY: ("report_month", "channel"),
    DIRECTORY: ("channel",),
}
MEASURES: dict[str, tuple[str, ...]] = {
    DAILY: ("amount_vnd", "recharge_count"),
    MONTHLY: ("amount_vnd", "recharge_count"),
    DIRECTORY: (),
}
FIGURES = "reconciliations/control_figures/telco_recharge/2026-06.yaml"
METRIC = "core/gross_sales_amount"
REPORT = "rpt.telco.recharge_channels"

TARGET = ".local/target.duckdb"
LANDING_SCHEMA = "dev_landing_bssdb"
LANDING_TABLE = f"{LANDING_SCHEMA}.recharge"


# --- the project --------------------------------------------------------------------------------


def tel003(target: Path) -> Project:
    """A project copy with the test project on top, and nothing else of its domain."""
    project = create(target, estate=False)
    # The root has its own channel map, and will have its own TEL-003 one day.
    shutil.rmtree(target / "catalog" / "contracts" / "reference", ignore_errors=True)
    for folder in sorted((target / "transforms").glob("*/telco")):
        shutil.rmtree(folder)
    shutil.copytree(FIXTURE, target, dirs_exist_ok=True)
    return project


def land_recharges(project: Project, table: str = LANDING_TABLE) -> None:
    """Write the recharges of the demo estate into the target, as an ingestion run would."""
    rows = [
        (
            row["RechargeID"],
            row["SubscriberID"],
            row["RechargedAtUtc"],
            row["AmountVND"],
            row["SourceCode"],
        )
        for row in built().rows("BssDB", "Recharge")
    ]
    path = project.root / TARGET
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as connection:
        connection.execute(f"create schema if not exists {table.partition('.')[0]}")
        connection.execute(
            f"create or replace table {table} (recharge_id bigint, subscriber_id bigint, "
            "recharged_at_utc timestamp, amount_vnd decimal(18,2), source_code varchar)"
        )
        connection.execute("begin")
        connection.executemany(f"insert into {table} values (?, ?, ?, ?, ?)", rows)  # noqa: S608
        connection.execute("commit")


def target_state(project: Project) -> dict[str, list[str]]:
    """Every schema of the target, and every relation with its columns and rows, by name."""
    path = project.root / TARGET
    if not path.exists():
        return {}
    with duckdb.connect(str(path), read_only=True) as connection:
        schemas = connection.execute(
            "select schema_name from information_schema.schemata where catalog_name = "
            "current_database()"
        ).fetchall()
        found: dict[str, list[str]] = {schema: [] for (schema,) in sorted(set(schemas))}
        names = connection.execute(
            "select table_schema, table_name from information_schema.tables"
        ).fetchall()
        for schema, table in sorted(names):
            cursor = connection.execute(f'select * from "{schema}"."{table}"')  # noqa: S608
            columns = str([(item[0], str(item[1])) for item in cursor.description or []])
            found[f"{schema}.{table}"] = [columns, *sorted(map(repr, cursor.fetchall()))]
    return found


def base_map() -> str:
    """The channel map of the test project."""
    return (FIXTURE / MAP_CSV).read_text(encoding="utf-8")


def write_map(project: Project, text: str) -> None:
    """Replace the channel map."""
    (project.root / MAP_CSV).write_text(text, encoding="utf-8")


# --- the marts, in Python -----------------------------------------------------------------------


def channel_of(code: str, day: dt.date, channels: Sequence[Mapping[str, str]]) -> str:
    """The channel of a source code on a day. Both ends of a range belong to it."""
    found = [
        row["channel"]
        for row in channels
        if row["source_code"] == code
        and dt.date.fromisoformat(row["valid_from"]) <= day
        and (not row["valid_to"] or day <= dt.date.fromisoformat(row["valid_to"]))
    ]
    assert len(found) <= 1, f"{code} has {len(found)} channels on {day}"
    return found[0] if found else "OTHER"


def _sums(key: Callable[[dt.date], object], channels: Sequence[Mapping[str, str]]) -> Table:
    found: Table = defaultdict(lambda: {"amount_vnd": Decimal(0), "recharge_count": 0})
    for row in built().rows("BssDB", "Recharge"):
        day = (row["RechargedAtUtc"] + UTC_PLUS_7).date()
        sums = found[key(day), channel_of(row["SourceCode"], day, channels)]
        sums["amount_vnd"] += row["AmountVND"]
        sums["recharge_count"] += 1
    return dict(found)


def marts(text: str) -> dict[str, Table]:
    """Every mart of the test project for a channel map: the other columns by grain."""
    channels = list(csv.DictReader(io.StringIO(text)))
    return {
        DAILY: _sums(lambda day: day, channels),
        MONTHLY: _sums(lambda day: day.strftime("%Y-%m"), channels),
        DIRECTORY: {
            (row["channel"],): {"source_code": row["source_code"]}
            for row in channels
            if not row["valid_to"]
        },
    }


def total(rows: Iterable[Row], measure: str) -> Decimal:
    """The sum of a measure over rows of a mart."""
    return sum((Decimal(row[measure]) for row in rows), Decimal(0))
