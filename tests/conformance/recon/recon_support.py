"""Helpers of the reconciliation suite (`reconciliation`, SPEC 25).

Expected numbers are worked out here in Python from the rows of the demo estate, never by the
harness. Landing, staging and marts are changed straight in the DuckDB file, behind its back.

`recon_project` is a copy of this repository with the test project `tests/fixtures/recon/ret001`
on top: the mart of RET-001 names pack metrics (`harness.metricRef`) and its input contract maps
the reference entity, so that the L2 recon can be generated. A hand-written L2 stands beside it.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import duckdb
from estate_project import Done, Project, create, keep_transforms
from estate_support import ROOT, built

# `ingestion_support` lives in the suite next to this one; pytest adds only its own folder.
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "ingestion"))

from ingestion_support import (  # noqa: F401 - used by the tests of this suite
    SPEND,
    TOUCH,
    full_bindings,
    relation,
    touch_rows,
)

type Row = dict[str, Any]
type Line = dict[str, Any]
type Partition = dict[str, str]

FIXTURE = ROOT / "tests" / "fixtures" / "recon" / "ret001"
EXAMPLES = ROOT / "tests" / "fixtures" / "examples"
TARGET = ".local/target.duckdb"
STORE = ".harness/breaks/dev.jsonl"
GENERATED = "build/recon"
RESULTS = "build/recon/results/dev"
MASK = "***"

SALES = "ing.salesdb.sales_order"
L0_SALES = "rec.l0.salesdb.sales_order"
L0_SPEND = "rec.l0.adspend_drop.ad_spend"
L0_TOUCH = "rec.l0.web_analytics_api.touchpoint"
L1 = "rec.l1.sales.stg_salesdb__sales_order"
L2 = "rec.l2.retail.monthly_net_revenue"
BY_HAND = "rec.l2.retail.monthly_net_revenue_by_hand"
L4 = "rec.l4.retail.finance_close"
BY_HAND_FILE = "reconciliations/retail/l2_by_hand.recon.yaml"
L4_FILE = "reconciliations/retail/finance_close.recon.yaml"
FIGURES_FOLDER = "reconciliations/control_figures"
FIGURES = f"{FIGURES_FOLDER}/finance_close/2026-02.yaml"

LANDING = "dev_landing_salesdb.sales_order"
STAGING = "dev_staging.stg_salesdb__sales_order"
QUARANTINE = f"{STAGING}__quarantine"
MART = "dev_marts.mart_monthly_net_revenue"
INPUT_CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
MART_CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
MART_SPEC = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
STAGING_SPEC = "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml"

VAT = Fraction(11, 10)
# `/` divides doubles on every platform (platforms/_canonical/functions.yaml), so a total of net
# amounts is exact only to the last digits of a double. A thousandth of a dong is far above that
# noise and far below any order.
NOISE = Fraction(1, 1000)
PLAIN_NUMBER = re.compile(r"^(0|-?(0\.\d*[1-9]|[1-9]\d*(\.\d*[1-9])?))$")


# --- projects -----------------------------------------------------------------------------------


def recon_project(target: Path, *, estate: bool = True) -> Project:
    """A project whose RET-001 mart names its metrics. Nothing is loaded into the target yet."""
    project = create(target, estate=estate)
    only_ret001(target)
    shutil.copytree(FIXTURE, target, dirs_exist_ok=True)
    return project


# The specs that this suite is about: RET-001, and two more sources for L0.
SPECS = (
    "ingestion/salesdb/sales_order.ingest.yaml",
    "ingestion/adspend_drop/ad_spend.ingest.yaml",
    "ingestion/web_analytics_api/touchpoint.ingest.yaml",
    STAGING_SPEC,
    MART_SPEC,
)


def only_ret001(target: Path) -> None:
    """Drop the retail pack and what the other migrations of the repository add.

    The test project has a retail pack of its own with two metrics, so contracts and transforms
    that name others would point to nothing. The tests also list every recon that is generated.
    """
    shutil.rmtree(target / "packs" / "retail-ecommerce", ignore_errors=True)
    kept = "\n".join((target / name).read_text(encoding="utf-8") for name in SPECS)
    for path in sorted((target / "ingestion").rglob("*.ingest.yaml")):
        if path.relative_to(target).as_posix() not in SPECS:
            path.unlink()
    keep_transforms(target, SPECS)
    gone: set[str] = set()
    for folder in ("landing", "input", "intermediate", "target"):
        for path in sorted((target / "catalog" / "contracts" / folder).glob("*.odcs.yaml")):
            if not re.search(rf"{re.escape(path.name.removesuffix('.odcs.yaml'))}\b", kept):
                path.unlink()
                gone.add(path.name.removesuffix(".odcs.yaml"))
    # What points at the contracts that are gone goes too, or `harness lint` is red.
    (target / "catalog" / "conformed_dimensions.yaml").unlink(missing_ok=True)
    for path in sorted((target / "catalog" / "products" / "target").glob("*.odps.yaml")):
        name = path.relative_to(target).as_posix()
        Project(target).edit(name, lambda data: drop_ports(data, gone))
    Project(target).edit("standards/waivers.yaml", lambda data: drop_waivers(data, gone))


def drop_ports(product: Any, gone: set[str]) -> None:
    """Remove the ports of a data product whose contract is gone."""
    for side in ("inputPorts", "outputPorts"):
        product[side] = [port for port in product.get(side, []) if port["contractId"] not in gone]


def drop_waivers(data: Any, gone: set[str]) -> None:
    """Remove the waivers of contracts that are gone and of migrations, which are not copied."""
    targets = [str(waiver["target"]).partition("#")[0] for waiver in data["waivers"]]
    data["waivers"] = [
        waiver
        for waiver, target in zip(data["waivers"], targets, strict=True)
        if target not in gone and not re.fullmatch(r"[A-Z]{2,5}-\d{3}", target)
    ]


def loaded(project: Project) -> Project:
    """Load the orders and build staging and mart into `dev`."""
    project.json("ingest", "run", SALES).ok()
    project.json("transform", "build").ok()
    return project


def copy_of(project: Project, name: str) -> Project:
    """A copy next to a project."""
    return project.copy(project.root.with_name(name))


def query(project: Project, statement: str) -> list[tuple[Any, ...]]:
    """Read from the target file."""
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        return connection.execute(statement).fetchall()


def execute(project: Project, *statements: str) -> None:
    """Change the target behind the back of the harness."""
    path = project.root / TARGET
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as connection:
        for statement in statements:
            connection.execute(statement)


def replace_staging(project: Project, select: str) -> None:
    """Replace the staging view with a table. `{old}` is what the view showed."""
    old = "old_staging"
    execute(
        project,
        f"create temp table {old} as select * from {STAGING}",  # noqa: S608
        f"drop view {STAGING}",
        f"create table {STAGING} as {select.format(old=old)}",
    )


# --- running ------------------------------------------------------------------------------------


def recon(project: Project, *args: str) -> Done:
    """`harness recon run ... --json`."""
    return project.json("recon", "run", *args)


def ran(done: Done, code: int) -> dict[str, Any]:
    """The document of a finished run, checked for what every run must hold."""
    assert "Traceback" not in done.text, done.text
    assert done.code == code, f"exit {done.code}, not {code}: {done.text[:3000]}"
    data = done.data
    assert set(data) >= {"env", "status", "recons", "breaks", "skipped", "errors"}, sorted(data)
    assert data["errors"] == []
    assert data["env"] == "dev"
    failed = [item["id"] for item in data["recons"] if not item["passed"]]
    assert data["status"] == ("failed" if failed else "ok"), failed
    assert code == (1 if failed else 0), failed
    assert set(data["breaks"]) == {"opened", "reopened", "seen", "resolved"}
    for item in data["recons"]:
        assert set(item) >= {"id", "level", "severity", "passed", "compared", "lines"}, item
        assert item["compared"] > 0, f"{item['id']} compared nothing"
        assert len(item["lines"]) <= item["compared"], item
        assert item["passed"] == all(line["passed"] for line in item["lines"]), item
        for line in item["lines"]:
            check_line(line)
    return data


def check_line(line: Line) -> None:
    """A line adds up, and its numbers are plain decimal text."""
    keys = {"partition", "measure", "left", "right", "diff", "unexplained", "tolerance"}
    keys |= {"passed", "root_cause", "detail", "bridge"}
    assert set(line) >= keys, sorted(line)
    if line["measure"].startswith(("checksum.", "file_checksum", "max_cursor")):
        return
    shown = [line[key] for key in ("left", "right", "diff", "unexplained")]
    shown += [item["contribution"] for item in line["bridge"]]
    if MASK in shown:
        return
    for value in shown:
        assert value is None or PLAIN_NUMBER.match(value), f"{value!r} in {line}"
    if line["left"] is None or line["right"] is None:
        assert not line["passed"], "a partition on one side only never passes"
        if line["diff"] is not None:  # then the side that is not there counts as nothing
            assert Decimal(line["diff"]) == Decimal(line["right"] or 0) - Decimal(line["left"] or 0)
        return
    left, right = Decimal(line["left"]), Decimal(line["right"])
    bridged = sum((Decimal(item["contribution"]) for item in line["bridge"]), Decimal(0))
    assert Decimal(line["diff"]) == right - left, line
    assert Decimal(line["unexplained"]) == right - (left + bridged), line


def one_recon(data: Mapping[str, Any], name: str) -> dict[str, Any]:
    """One recon of a run."""
    found = [item for item in data["recons"] if item["id"] == name]
    assert len(found) == 1, f"{name}: {[item['id'] for item in data['recons']]}"
    result: dict[str, Any] = found[0]
    return result


def ids(data: Mapping[str, Any]) -> list[str]:
    """The recons that ran, sorted."""
    return sorted(item["id"] for item in data["recons"])


def failing(data: Mapping[str, Any], name: str) -> dict[tuple[str, str], Line]:
    """The failing lines of a recon by partition (as JSON text) and measure."""
    lines = [line for line in one_recon(data, name)["lines"] if not line["passed"]]
    return by_key(lines)


def by_key(lines: Iterable[Line]) -> dict[tuple[str, str], Line]:
    """Lines by partition (as JSON text) and measure. Each may be there once."""
    found: dict[tuple[str, str], Line] = {}
    for line in lines:
        key = (key_of(line["partition"]), line["measure"])
        assert key not in found, f"two lines for {key}"
        found[key] = line
    return found


def key_of(partition: Mapping[str, Any]) -> str:
    """A partition as text."""
    return json.dumps(partition, sort_keys=True)


def number(text: str | None) -> Fraction:
    """A number of a line."""
    assert text is not None
    return Fraction(Decimal(text))


def unit(line: Line) -> Fraction:
    """The last digit that a total of doubles keeps: the twelfth of the largest value of the line,
    and never more than eight decimals."""
    shown = [line["left"], line["right"], *(item["contribution"] for item in line["bridge"])]
    largest = max((abs(Decimal(value)) for value in shown if value is not None), default=Decimal(0))
    digits = largest.adjusted() - 11 if largest else -8
    return Fraction(10) ** min(max(digits, -8), 0)


def near(text: str | None, value: Fraction, *lines: Line) -> bool:
    """Tell whether a number is a value, apart from the noise of doubles and from rounding.

    Give the lines whose rounded totals are in the number, one for each time: half a unit is
    allowed for each. A contribution is the difference of two totals, so its line comes twice.
    """
    allowed = NOISE + sum((unit(line) / 2 for line in lines), Fraction(0))
    return abs(number(text) - value) <= allowed


def no_breaks(data: Mapping[str, Any]) -> bool:
    """Tell whether a run changed nothing in the break store."""
    return not any(data["breaks"].values())


# --- the break store ----------------------------------------------------------------------------


def store_records(project: Project) -> list[dict[str, Any]]:
    """Every line of the break store of `dev`, oldest first."""
    path = project.root / STORE
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def breaks(project: Project) -> dict[str, dict[str, Any]]:
    """The current record of every break by id: the last line wins."""
    return {record["id"]: record for record in store_records(project)}


def broken(project: Project) -> dict[tuple[str, str], dict[str, Any]]:
    """The current records by partition (as JSON text) and measure."""
    return {(key_of(r["partition"]), r["measure"]): r for r in breaks(project).values()}


# --- the orders, in Python ----------------------------------------------------------------------

BOTH = ("cancelled", "deleted")


def orders() -> list[Row]:
    """The orders of the demo estate under short names."""
    return [
        {
            "id": row["OrderID"],
            "day": row["OrderDate"].date().isoformat(),
            "report_month": row["OrderDate"].strftime("%Y-%m"),
            "region": row["RegionCode"].strip(),
            "gross": Fraction(row["AmountVND"]),
            "net": Fraction(row["AmountVND"]) / VAT,
            "cancelled": row["Status"] == "C",
            "deleted": bool(row["IsDeleted"]),
        }
        for row in built().rows("SalesDB", "SalesOrder")
    ]


def of_partition(rows: Iterable[Row], partition: Partition) -> list[Row]:
    """The orders of one partition, whatever its grain is."""
    return [row for row in rows if all(row[key] == value for key, value in partition.items())]


def total(rows: Iterable[Row], measure: str) -> Fraction:
    """What a measure of the recon adds up over orders."""
    if measure == "order_count":
        return Fraction(sum(1 for _ in rows))
    assert measure == "net_revenue", measure
    return sum((row["net"] for row in rows), Fraction(0))


def waterfall(
    rows: Iterable[Row], measure: str, order: tuple[str, ...] = BOTH
) -> tuple[Fraction, list[Fraction]]:
    """The left total, then what each bridge item takes away. An order counts for the first only."""
    rest = list(rows)
    left, taken = total(rest, measure), []
    for item in order:
        taken.append(-total([row for row in rest if row[item]], measure))
        rest = [row for row in rest if not row[item]]
    return left, taken


def months() -> list[str]:
    """Every month of the estate."""
    return sorted({row["report_month"] for row in orders()})


# --- edits --------------------------------------------------------------------------------------


def column(data: Any, name: str) -> Any:
    """One column of a contract."""
    (found,) = [item for item in data["schema"][0]["properties"] if item["name"] == name]
    return found


def set_property(owner: Any, name: str, value: Any) -> None:
    """Set a custom property, or remove it with None."""
    entries = owner.setdefault("customProperties", [])
    kept = [item for item in entries if item["property"] != name]
    if value is not None:
        kept.append({"property": name, "value": value})
    entries.clear()
    entries.extend(kept)


def edit_by_hand(project: Project, change: Callable[[Any], None]) -> None:
    """Change the hand-written recon."""
    project.edit(BY_HAND_FILE, change)


def with_migration(project: Project, *, l4: bool) -> Project:
    """Add the example migration RET-001, its wave and, when asked, its L4 with control figures."""
    folder = "migrations/RET-001-monthly-net-revenue"
    shutil.copytree(EXAMPLES / folder, project.root / folder)
    shutil.copytree(EXAMPLES / "waves", project.root / "waves")
    if l4:
        shutil.copy(EXAMPLES / L4_FILE, project.root / L4_FILE)
        shutil.copytree(EXAMPLES / FIGURES_FOLDER, project.root / FIGURES_FOLDER)
        return project
    # Edited as text: the helpers for sign-offs read the layout of this file.
    manifest = project.root / folder / "migration.yaml"
    text = manifest.read_text(encoding="utf-8")
    assert text.count(f"  - {L4}\n") == 1
    manifest.write_text(text.replace(f"  - {L4}\n", ""), encoding="utf-8")
    return project
