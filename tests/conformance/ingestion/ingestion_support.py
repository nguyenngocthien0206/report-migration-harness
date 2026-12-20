"""Helpers of the ingestion conformance suite.

Expected rows come from the demo estate or from the source itself, never from a binding. Landing is
read straight from the DuckDB file, so nothing here trusts what the harness says about itself.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from estate_project import Done, Project
from estate_support import ROOT
from ruamel.yaml import YAML

from estate import sources
from harness.core.registry import discover_bindings

type Row = dict[str, Any]

SALES = "ing.salesdb.sales_order"
SPEND = "ing.adspend_drop.ad_spend"
TOUCH = "ing.web_analytics_api.touchpoint"

SYSTEM = "catalog/contracts/system/{}.odcs.yaml"
LANDING = "catalog/contracts/landing/{}.odcs.yaml"
TARGET = ".local/target.duckdb"

SALES_NAMES = {
    "OrderID": "order_id",
    "OrderDate": "order_date",
    "RegionCode": "region_code",
    "CustomerID": "customer_id",
    "AmountVND": "amount_vnd",
    "Status": "status",
    "ModifiedAt": "modified_at",
    "IsDeleted": "is_deleted",
}
# Name -> DuckDB type and whether null is allowed. Written by hand from the legacy tables.
COLUMNS: dict[str, dict[str, tuple[str, bool]]] = {
    SALES: {
        "order_id": ("BIGINT", False),
        "order_date": ("TIMESTAMP", False),
        "region_code": ("VARCHAR", False),
        "customer_id": ("BIGINT", False),
        "amount_vnd": ("DECIMAL(18,2)", False),
        "status": ("VARCHAR", False),
        "modified_at": ("TIMESTAMP", False),
        "is_deleted": ("BOOLEAN", False),
    },
    SPEND: {
        "spend_date": ("DATE", False),
        "campaign_code": ("VARCHAR", False),
        "spend_usd": ("DECIMAL(18,2)", False),
        "impressions": ("BIGINT", False),
        "clicks": ("BIGINT", False),
    },
    TOUCH: {
        "touchpoint_id": ("BIGINT", False),
        "visitor_id": ("BIGINT", False),
        "campaign_id": ("BIGINT", True),
        "channel_code": ("VARCHAR", False),
        "touched_at": ("TIMESTAMP", False),
    },
}


def full_bindings(source_type: str) -> list[str]:
    """Every registered binding that must pass the suite. A new one joins by being registered."""
    found = [
        info.name
        for info in discover_bindings("ingestion")
        if info.target_status == "full" and source_type in info.source_types
    ]
    assert len(found) >= 2, f"D-023 asks for two bindings for {source_type}, found {found}"
    return found


def own_columns(binding: str) -> set[str]:
    """Columns that a binding says it adds."""
    (info,) = [info for info in discover_bindings("ingestion") if info.name == binding]
    return set(info.landing_columns)


def first_choice(source_type: str) -> str:
    """The binding that the project prefers."""
    config = YAML(typ="safe").load((ROOT / "harness.yaml").read_text(encoding="utf-8"))
    name: str = config["bindings"]["ingestion"][source_type]["default"][0]
    return name


# --- running ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Table:
    """A landing table as it is in the file."""

    columns: dict[str, tuple[str, bool]]
    rows: list[Row]

    def only(self, names: Iterable[str]) -> list[Row]:
        """The rows with these columns, sorted."""
        wanted = list(names)
        return ordered([{name: row[name] for name in wanted} for row in self.rows])


@dataclass(frozen=True, slots=True)
class Load:
    """One `harness ingest run` and the landing table after it."""

    done: Done
    landing: Table | None

    @property
    def rows(self) -> int:
        """The rows that the command says it loaded. Only for a run that worked."""
        loaded: int = self.done.ok()["rows"]["loaded"]
        return loaded

    @property
    def table(self) -> Table:
        """The landing table of a run that worked."""
        assert self.done.code == 0, self.done.text
        assert self.landing is not None, "the run worked, but there is no landing table"
        return self.landing


def relation(project: Project, spec: str, binding: str, source_type: str) -> str:
    """Where a binding lands in `dev`."""
    naming = project.read(spec_file(spec))["landing"]["naming"]
    prefix = "dev_" if binding == first_choice(source_type) else f"sbx_{binding}_"
    return f"{prefix}{naming['schema']}.{naming['table']}"


def ingest(project: Project, spec: str, binding: str, **env: str) -> Load:
    """Load with one binding, and read what is in landing after it."""
    done = project.json("ingest", "run", spec, "--binding", binding, env=env)
    kinds = {SALES: "database", SPEND: "file", TOUCH: "api"}
    where = relation(project, spec, binding, kinds.get(spec, "database"))
    if done.code == 0:
        assert done.data["relation"] == where
    return Load(done, read_table(project, where))


def read_table(project: Project, name: str) -> Table | None:
    """Read a table of the target, or None when it does not exist."""
    path = project.root / TARGET
    if not path.exists():
        return None
    schema, _, table = name.partition(".")
    with duckdb.connect(str(path), read_only=True) as connection:
        described = connection.execute(
            "select column_name, data_type, is_nullable from information_schema.columns"
            " where table_schema = ? and table_name = ? order by ordinal_position",
            [schema, table],
        ).fetchall()
        if not described:
            return None
        rows = connection.execute(f'select * from "{schema}"."{table}"').fetchall()  # noqa: S608
    columns = {str(n): (str(t), nullable == "YES") for n, t, nullable in described}
    return Table(columns, [dict(zip(columns, row, strict=True)) for row in rows])


def write_target(project: Project, *statements: str) -> None:
    """Change landing behind the back of the harness."""
    with duckdb.connect(str(project.root / TARGET)) as connection:
        for statement in statements:
            changed = connection.execute(statement).fetchall()
            assert changed[0][0], f"this changes nothing: {statement}"


# --- expectations -------------------------------------------------------------------------------


def ordered(rows: Iterable[Row]) -> list[Row]:
    """Sort rows by all values, nulls first."""
    return sorted(rows, key=lambda row: [(v is not None, str(v)) for v in row.values()])


def sales_rows(project: Project, *columns: str) -> list[Row]:
    """Orders as they are in the source now, under their landing names."""
    names = {k: v for k, v in SALES_NAMES.items() if not columns or k in columns}
    found = project.sql(f"select {', '.join(names)} from dbo.SalesOrder")  # noqa: S608
    return ordered([dict(zip(names.values(), row, strict=True)) for row in found])


def drops(project: Project) -> dict[str, Path]:
    """The ad spend files by name."""
    return {path.name: path for path in sorted((project.root / sources.DROPS).glob("*"))}


def spend_row(fields: dict[str, str]) -> Row:
    """One line of a drop, typed by hand."""
    return {
        "spend_date": dt.date.fromisoformat(fields["spend_date"]),
        "campaign_code": fields["campaign_code"],
        "spend_usd": Decimal(fields["spend_usd"]),
        "impressions": int(fields["impressions"]),
        "clicks": int(fields["clicks"]),
    }


def spend_rows(project: Project) -> list[Row]:
    """Ad spend as it is in the files now."""
    texts = [path.read_text(encoding="utf-8") for path in drops(project).values()]
    return ordered([spend_row(line) for text in texts for line in csv.DictReader(text.split("\n"))])


def touch_row(record: Row) -> Row:
    """One API record in landing: the local time with its offset becomes UTC."""
    at = dt.datetime.fromisoformat(record["touched_at"])
    return record | {"touched_at": at.astimezone(dt.UTC).replace(tzinfo=None)}


def touch_rows(project: Project) -> list[Row]:
    """Touchpoints as the API shows them now."""
    return ordered([touch_row(row) for row in sources.read_api_rows(project.root)])


def sha256(path: Path) -> str:
    """Checksum of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- changing specs and contracts ---------------------------------------------------------------


def spec_file(spec: str) -> str:
    """Path of a spec."""
    _, system, name = spec.split(".")
    return f"ingestion/{system}/{name}.ingest.yaml"


def set_load(project: Project, spec: str, **fields: Any) -> None:
    """Change the `load` block. `None` removes a field."""

    def change(data: Any) -> None:
        for name, value in fields.items():
            if value is None:
                data["load"].pop(name, None)
            else:
                data["load"][name] = value

    project.edit(spec_file(spec), change)


def set_source(project: Project, spec: str, **fields: Any) -> None:
    """Change the `source` block. `None` removes a field."""

    def change(data: Any) -> None:
        for name, value in fields.items():
            if value is None:
                data["source"].pop(name, None)
            else:
                data["source"][name] = value

    project.edit(spec_file(spec), change)


def set_policy(project: Project, spec: str, **policy: str) -> None:
    """Set `schema_evolution`. What is not given is `fail`."""
    every = dict.fromkeys(("add_columns", "type_change", "drop_columns"), "fail") | policy
    project.edit(spec_file(spec), lambda data: data.update(schema_evolution=every))


def edit_column(
    project: Project, contract: str, name: str, change: Callable[[Any], None] | None
) -> None:
    """Change one column of a contract, or remove it when `change` is None."""

    def apply(data: Any) -> None:
        properties = data["schema"][0]["properties"]
        (index,) = [i for i, item in enumerate(properties) if item["name"] == name]
        if change is None:
            del properties[index]
        else:
            change(properties[index])

    folder = SYSTEM if contract.startswith("sys.") else LANDING
    project.edit(folder.format(contract), apply)


def make_optional(project: Project, spec: str, source: str, landing: str) -> None:
    """Say in both contracts that a column may be null."""
    data = project.read(spec_file(spec))
    for contract, name in ((data["source"], source), (data["landing"], landing)):
        edit_column(project, contract["contract"], name, lambda c: c.update(required=False))


def error_text(load: Load, *words: str, code: int | tuple[int, ...] = 1) -> None:
    """The run stopped with this exit code and said why, without a stack trace."""
    codes = code if isinstance(code, tuple) else (code,)
    assert load.done.code in codes, f"exit {load.done.code}: {load.done.text}"
    json.loads(load.done.out)  # `--json` stays one document, also when it fails
    assert "Traceback" not in load.done.text, load.done.text
    # A column may go by its source name or by its landing name: `OrderID` or `order_id`.
    plain = load.done.text.lower().replace("_", "")
    for word in words:
        assert word.lower().replace("_", "") in plain, f"{word!r} is not in: {load.done.text}"


def unchanged(before: Load, after: Load) -> None:
    """A failed run left landing exactly as it was, columns included."""
    assert before.landing is not None
    assert after.landing is not None, "the landing table is gone"
    assert after.landing.columns == before.landing.columns
    names = list(before.landing.columns)
    assert after.landing.only(names) == before.landing.only(names)


def failed_checks(load: Load) -> list[tuple[str, str]]:
    """Check and scope of every red line of L0."""
    checks = load.done.data["reconciliation"]["checks"]
    return [(item["check"], item["scope"]) for item in checks if not item["passed"]]
