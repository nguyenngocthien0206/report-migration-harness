"""Helpers of the transform conformance suite (SPEC 12 `conformance/transform`).

Relations are read straight from `.local/target.duckdb`, and expected rows are computed here from
landing or from the demo estate, so nothing in this suite trusts what the harness says about itself.
The synthetic test transforms are in `transform_fixtures.py`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
from estate_project import Done, Project, create, keep_transforms
from estate_support import ROOT
from ruamel.yaml import YAML
from transform_fixtures import (
    APPEND,
    EVERY_TRANSFORM,
    LARGE,
    MERGE,
    OVERWRITE,
    STAGING,
    TABLE,
    extra_files,
    write_files,
)

from harness.core.registry import discover_bindings

type Row = dict[str, Any]

SALES = "ing.salesdb.sales_order"
RET_001 = (
    "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml",
    "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml",
)
TARGET = ".local/target.duckdb"
LANDING = "dev_landing_salesdb.sales_order"
UTC_OFFSET = dt.timedelta(hours=7)  # Asia/Ho_Chi_Minh has no daylight saving time

# --- bindings -----------------------------------------------------------------------------------


def full_bindings() -> list[str]:
    """Every registered full transform binding. A new one joins the suite by registering."""
    found = [info.name for info in discover_bindings("transform") if info.target_status == "full"]
    assert len(found) >= 2, f"D-023 asks for two transform bindings, found {found}"
    return found


def first_choice() -> str:
    """The transform binding that the project prefers: it builds into the `dev_` schemas."""
    config = YAML(typ="safe").load((ROOT / "harness.yaml").read_text(encoding="utf-8"))
    name: str = config["bindings"]["transform"]["default"][0]
    return name


def prefix(binding: str) -> str:
    """Schema prefix of a binding in `dev`: the first one is real, the others are sandboxes."""
    return "dev_" if binding == first_choice() else f"sbx_{binding}_"


# --- project copies -----------------------------------------------------------------------------


def setup(target: Path, extras: bool = True) -> Project:
    """A copy of the repository with the demo estate, the transforms, and landing loaded once."""
    project = create(target)
    keep_transforms(target, RET_001)  # the other migrations have their own root tests
    shutil.copytree(ROOT / "evals", target / "evals", ignore=shutil.ignore_patterns("__pycache__"))
    if extras:
        write_files(project, extra_files())
    project.json("ingest", "run", SALES).ok()
    return project


def workspace(factory: pytest.TempPathFactory, name: str, extras: bool = True) -> Iterator[Project]:
    """A loaded project for one module; its folder, copies included, goes when the module ends.

    Copies of a module are made next to its project, and `/tmp` may be small (a tmpfs), so a full
    run must not keep the copies of every module until pytest ends.
    """
    folder = factory.mktemp(name)
    try:
        yield setup(folder / "pristine", extras)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def build(
    project: Project,
    *ids: str,
    binding: str | None = None,
    full_refresh: bool = False,
    env: str | None = None,
    extra_env: Mapping[str, str] | None = None,
    run_at: str | None = None,
) -> Done:
    """Run `harness transform build` with `--json`."""
    args = ["transform", "build", *ids]
    args += ["--binding", binding] if binding else []
    args += ["--env", env] if env else []
    args += ["--full-refresh"] if full_refresh else []
    args += ["--run-at", run_at] if run_at else []
    return project.json(*args, env=extra_env)


def transform_file(project: Project, transform_id: str) -> str:
    """Path of a transform spec by id."""
    for path in sorted((project.root / "transforms").rglob("*.transform.yaml")):
        data = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("id") == transform_id:
            return path.relative_to(project.root).as_posix()
    raise AssertionError(f"no transform {transform_id} in {project.root}")


def contract_file(project: Project, contract_id: str) -> str:
    """Path of a contract by id."""
    for path in sorted((project.root / "catalog" / "contracts").rglob("*.odcs.yaml")):
        if path.name == f"{contract_id}.odcs.yaml":
            return path.relative_to(project.root).as_posix()
    raise AssertionError(f"no contract {contract_id} in {project.root}")


def edit_transform(project: Project, transform_id: str, change: Callable[[Any], None]) -> None:
    """Change a transform spec."""
    project.edit(transform_file(project, transform_id), change)


def sql_file(project: Project, transform_id: str) -> Path:
    """The canonical SQL file of a transform."""
    spec = transform_file(project, transform_id)
    name = project.read(spec)["sql"]
    return project.root / spec.rpartition("/")[0] / name


def relation(project: Project, transform_id: str, binding: str) -> str:
    """Where a binding builds a transform in `dev`, written from the rules, not from the harness.

    The schema is that of the DuckDB server of the output contract, else the layer name.
    """
    spec = project.read(transform_file(project, transform_id))
    schema = spec["layer"]
    contract = spec["output"].get("contract")
    if contract:
        servers = project.read(contract_file(project, contract)).get("servers") or []
        schema = next((s["schema"] for s in servers if s.get("type") == "duckdb"), schema)
    return f"{prefix(binding)}{schema}.{spec['output']['name']}"


# --- reading the target -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Relation:
    """A relation as it is in the DuckDB file."""

    columns: list[tuple[str, str]]
    rows: list[Row]

    @property
    def names(self) -> list[str]:
        """Column names in order."""
        return [name for name, _ in self.columns]

    def hashes(self) -> list[str]:
        """One hash per row over all columns, sorted. Equal lists mean equal relations."""
        return sorted(row_hash(row) for row in self.rows)

    def only(self, *names: str) -> list[Row]:
        """The rows with some columns, sorted."""
        return ordered([{name: row[name] for name in names} for row in self.rows])


def row_hash(row: Row) -> str:
    """Hash of every value of a row, in column order. Decimals compare by value."""

    def plain(value: Any) -> str:
        if isinstance(value, Decimal):
            return format(value.normalize(), "f") if value else "0"
        return repr(value)

    text = json.dumps([[name, plain(value)] for name, value in row.items()])
    return hashlib.sha256(text.encode()).hexdigest()


def read(project: Project, name: str) -> Relation | None:
    """Read a table or view of the target, or None when it does not exist."""
    path = project.root / TARGET
    if not path.exists():
        return None
    schema, _, table = name.partition(".")
    with duckdb.connect(str(path), read_only=True) as connection:
        described = connection.execute(
            "select column_name, data_type from information_schema.columns"
            " where table_schema = ? and table_name = ? order by ordinal_position",
            [schema, table],
        ).fetchall()
        if not described:
            return None
        rows = connection.execute(f'select * from "{schema}"."{table}"').fetchall()  # noqa: S608
    columns = [(str(n), str(t)) for n, t in described]
    names = [n for n, _ in columns]
    return Relation(columns, [dict(zip(names, row, strict=True)) for row in rows])


def must_read(project: Project, name: str) -> Relation:
    """Read a relation that must exist."""
    found = read(project, name)
    assert found is not None, f"{name} is not in {project.root / TARGET}"
    return found


def schemas(project: Project) -> set[str]:
    """Every schema of the target."""
    path = project.root / TARGET
    if not path.exists():
        return set()
    with duckdb.connect(str(path), read_only=True) as connection:
        found = connection.execute("select schema_name from information_schema.schemata").fetchall()
    return {str(row[0]) for row in found}


type Snapshot = dict[str, Relation | None]


def snapshot(project: Project, binding: str, ids: Iterable[str] = EVERY_TRANSFORM) -> Snapshot:
    """Every relation of some transforms by transform id."""
    return {name: read(project, relation(project, name, binding)) for name in ids}


def ordered(rows: Iterable[Row]) -> list[Row]:
    """Sort rows by all values, nulls first."""
    return sorted(rows, key=lambda row: [(v is not None, str(v)) for v in row.values()])


# --- what a contract asks for -------------------------------------------------------------------

DECIMAL = re.compile(r"^\s*(?:decimal|numeric)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*$", re.IGNORECASE)
PLAIN_TYPES = {
    "string": "VARCHAR",
    "integer": "BIGINT",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
}


def duckdb_type(column: Mapping[str, Any]) -> str:
    """DuckDB type of a contract property, by the rule of the typemap, written apart from it.

    A number takes precision and scale from `physicalType` when it reads as a decimal, else 38,6.
    """
    logical = column["logicalType"]
    if logical == "number":
        found = DECIMAL.match(str(column.get("physicalType") or ""))
        precision, scale = found.groups() if found else ("38", "6")
        return f"DECIMAL({precision},{scale})"
    return PLAIN_TYPES[logical]


def contract_columns(project: Project, contract_id: str) -> list[tuple[str, str, bool]]:
    """Name, DuckDB type and `required` of every property, in order."""
    data = project.read(contract_file(project, contract_id))
    return [
        (item["name"], duckdb_type(item), bool(item.get("required", False)))
        for item in data["schema"][0]["properties"]
    ]


def output_contract(project: Project, transform_id: str) -> str:
    """The output contract of a transform."""
    contract: str = project.read(transform_file(project, transform_id))["output"]["contract"]
    return contract


def grain(project: Project, transform_id: str) -> list[str]:
    """The grain of a transform."""
    found: list[str] = project.read(transform_file(project, transform_id))["grain"]
    return found


def contract_problems(project: Project, transform_id: str, found: Relation) -> list[str]:
    """What a relation does wrong against its output contract: names, order, types, nulls, grain."""
    expected = contract_columns(project, output_contract(project, transform_id))
    problems = []
    wanted = [(name, kind) for name, kind, _ in expected]
    shown = [(name, kind.replace(" ", "").upper()) for name, kind in found.columns]
    if shown != wanted:
        problems.append(f"columns {shown} instead of {wanted}")
    for name, _, required in expected:
        nulls = sum(1 for row in found.rows if row.get(name) is None)
        if required and nulls:
            problems.append(f"{nulls} nulls in required {name}")
    keys = grain(project, transform_id)
    seen = [tuple(row.get(key) for key in keys) for row in found.rows]
    if len(seen) != len(set(seen)):
        problems.append(f"{len(seen) - len(set(seen))} duplicate rows of grain {keys}")
    if not found.rows:
        problems.append("no rows")
    return problems


# --- expected rows, computed from landing -------------------------------------------------------

STATUS = {"F": "fulfilled", "P": "pending", "C": "cancelled"}


def landing_rows(project: Project) -> list[Row]:
    """Landing as it is in the file."""
    return must_read(project, LANDING).rows


def staged(order: Row) -> Row:
    """One landing row as `in.sales.orders` describes it."""
    local: dt.datetime = order["order_date"]
    return {
        "order_id": order["order_id"],
        "ordered_at": local - UTC_OFFSET,
        "order_date": local.date(),
        "region_code": order["region_code"].strip(),
        "customer_id": order["customer_id"],
        "gross_amount": order["amount_vnd"],
        "order_status": STATUS[order["status"]],
        "is_deleted": order["is_deleted"],
    }


def expected_rows(project: Project, transform_id: str) -> list[Row]:
    """Rows that a transform must give for the landing of a project, by its own definition."""
    orders = [staged(order) for order in landing_rows(project)]
    if transform_id == STAGING:
        return ordered(orders)
    if transform_id == MERGE:
        return ordered(
            {
                "order_id": order["order_id"],
                "order_status": STATUS[order["status"]],
                "is_deleted": order["is_deleted"],
                "modified_at": order["modified_at"],
            }
            for order in landing_rows(project)
        )
    if transform_id == APPEND:
        names: tuple[str, ...] = (
            "order_id",
            "ordered_at",
            "region_code",
            "customer_id",
            "gross_amount",
        )
        return ordered({name: order[name] for name in names} for order in orders)
    if transform_id == TABLE:
        names = ("order_id", "region_code", "gross_amount")
        return ordered(
            {name: order[name] for name in names}
            for order in orders
            if order["gross_amount"] >= LARGE
        )
    if transform_id == OVERWRITE:
        days: dict[tuple[dt.date, str], list[Decimal]] = {}
        for order in orders:
            days.setdefault((order["order_date"], order["region_code"]), []).append(
                order["gross_amount"]
            )
        return ordered(
            {
                "order_date": day,
                "region": region,
                "order_count": len(amounts),
                "gross_amount": sum(amounts, Decimal(0)),
            }
            for (day, region), amounts in days.items()
        )
    raise AssertionError(f"no expected rows for {transform_id}")


def same_rows(found: Iterable[Row], expected: Iterable[Row]) -> list[str]:
    """First differences of two sorted row lists, by value. Empty when equal."""
    left = sorted(found, key=row_hash)
    right = sorted(expected, key=row_hash)
    if len(left) != len(right):
        return [f"{len(left)} rows instead of {len(right)}"]
    missing = sorted(set(map(row_hash, right)) - set(map(row_hash, left)))
    by_hash = {row_hash(row): row for row in right}
    return [f"missing {by_hash[key]}" for key in missing[:5]]


def without_physical(project: Project) -> None:
    """Remove every `physical` block of the transforms of a project."""
    for path in sorted((project.root / "transforms").rglob("*.transform.yaml")):
        name = path.relative_to(project.root).as_posix()
        if "physical" in project.read(name):
            project.edit(name, lambda data: data.pop("physical"))


def failed(done: Done, code: int, *words: str) -> None:
    """A command stopped with this exit code, said why in one JSON document, without a trace."""
    assert done.code == code, f"exit {done.code} instead of {code}: {done.text}"
    json.loads(done.out)
    assert "Traceback" not in done.text, done.text
    for word in words:
        assert word.lower() in done.text.lower(), f"{word!r} is not in: {done.text}"
