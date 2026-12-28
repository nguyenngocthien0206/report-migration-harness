"""SPEC 24 criterion 27, the report layer (problem `report-layer`), at the repository root.

Solved when: SPEC 24 criterion 27 passes, `harness verify RET-001` includes a green V14, and the
Excel report opens without errors with the numbers that the harness computed.

Every report is judged on the golden answers of `tests/golden/legacy/<ID>/`, what people saw in the
old workbooks. The marts below the reports are not built here: they are filled with rows worked out
from the demo estate without SQL (`tests/estate/*_answers.py`), so nothing in the chain of a wrong
number can hide it. Workbooks are read with openpyxl by the keys next to a number, whatever the
layout is. Nothing is written at the root.
"""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "tests" / "conformance" / folder) for folder in ("verify", "report", "ingestion")
]

from criterion_27_support import Sheets, golden, sheets_of  # noqa: E402
from estate_support import built  # noqa: E402
from marketing_answers import campaign_rows, channel_rows, order_rows  # noqa: E402
from office_support import converted, needs_soffice  # noqa: E402
from report_support import (  # noqa: E402
    DATABASE,
    Rendered,
    full_bindings,
    render,
    rendering_bindings,
)
from retail_answers import product_rows, revenue_rows, sales_rows, turnover_rows  # noqa: E402
from telco_answers import arpu_rows, churn_rows, recharge_rows  # noqa: E402
from verify_support import folder_of  # noqa: E402

from harness.core.artifacts.reporting import ReportSpec  # noqa: E402
from harness.core.config import load_config  # noqa: E402
from harness.core.oracle import find_migration  # noqa: E402
from harness.core.project import Artifact, Project, find  # noqa: E402
from harness.core.report.compute import compute  # noqa: E402
from harness.core.report.conformance import check_outputs  # noqa: E402
from harness.core.report.job import compile_report  # noqa: E402
from harness.core.report.models import DatasetJob, ReportJob, Results  # noqa: E402
from harness.interfaces import QueryResult  # noqa: E402

type Row = dict[str, Any]

MARTS: dict[str, Callable[[], list[Row]]] = {
    "mart.retail.monthly_net_revenue": revenue_rows,
    "mart.retail.top_products": product_rows,
    "mart.retail.product_sales_monthly": sales_rows,
    "mart.retail.inventory_turnover": turnover_rows,
    "mart.telco.arpu_monthly": arpu_rows,
    "mart.telco.churn_monthly": churn_rows,
    "mart.telco.recharge_hourly": recharge_rows,
    "mart.marketing.campaign_roas_monthly": campaign_rows,
    "mart.marketing.channel_conversions_daily": channel_rows,
    "mart.marketing.order_channels": order_rows,
}
TYPES = {"string": "varchar", "integer": "bigint", "number": "decimal(38,6)"}


@dataclass(frozen=True)
class Old:
    """What people saw in an old workbook: a golden answer, its keys and its numbers."""

    case: str
    keys: tuple[str, ...]
    # The distance that is allowed: half of the last decimal of a golden value that was rounded.
    numbers: dict[str, float]
    absent: Callable[[], set[str]] = field(default=set)  # what the old workbook hid


def gifts() -> set[str]:
    """The products that the filter of the pivot hid."""
    products = built().rows("SalesDB", "Product")
    return {row["ProductCode"] for row in products if row["CategoryCode"] == "GIFT"}


HALF = 0.00005
OLD = {
    "RET-001": Old("h1_2026", ("ReportMonth", "Region"), {"NetRevenue": 0, "OrderCount": 0}),
    "RET-002": Old("q2_2026", ("ProductCode",), {"QuantityNet": 0, "RevenueNetVND": 0}, gifts),
    "RET-003": Old(
        "2026q2",
        ("StoreCode",),
        {"CogsVND": 0, "AvgInventoryVND": 0, "Turnover": 0},
        lambda: {"CH03"},  # closed in the quarter; the macro deleted the row
    ),
    "TEL-001": Old(
        "h1_2026",
        ("ReportMonth",),
        {"RevenueKVND": 0, "AvgDailyActives": 0, "ARPU": HALF},
        lambda: {"840098", "840099"},  # the test SIMs
    ),
    "TEL-002": Old(
        "jun_2026",
        ("MonthEnd", "SubscriptionType"),
        {"ActiveAtStart": 0, "ChurnedCount": 0, "ChurnRate": 0},
    ),
    "TEL-003": Old("h1_2026", ("RechargeDate", "Channel"), {"AmountVND": 0}),
    "MKT-001": Old(
        "jun_2026",
        ("CampaignCode",),
        {"SpendUSD": 0, "RevenueVND": 0, "SpendVND": 0, "ROAS": 0},
    ),
    "MKT-002": Old("h1_2026", ("Channel",), {"OrderCount": 0, "RevenueVND": 0}),
}
IDS = sorted(OLD)


# --- the project, the marts and the reports -------------------------------------------------------


@functools.cache
def project() -> Project:
    return Project.load(ROOT)


def manifest(migration: str) -> Artifact:
    return find_migration(project(), migration)


def reports(migration: str) -> dict[str, Mapping[str, Any]]:
    """The report specs that the manifest lists, by id."""
    paths = manifest(migration).data.get("reports") or []
    assert paths, f"the manifest of {migration} lists no report"
    missing = [path for path in paths if path not in project().artifacts]
    assert not missing, f"no such report: {missing}"
    return {
        str(project().artifacts[path].data["id"]): project().artifacts[path].data for path in paths
    }


@pytest.fixture(scope="module")
def home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty folder with the database that the reports read."""
    root = tmp_path_factory.mktemp("criterion-27")
    (root / DATABASE).parent.mkdir()
    return root


def fill(connection: duckdb.DuckDBPyConnection, data: DatasetJob) -> None:
    """Create the relation of a dataset with the rows worked out from the estate."""
    source = data.source
    contract = project().by_id("contract")[source.contract].data
    columns = {
        str(item["name"]): str(item.get("physicalType") or item["logicalType"])
        for _, item in find(contract, "schema.*.properties.*")
    }
    name = f'"{source.schema_name}"."{source.name}"'
    declared = ", ".join(f"{n} {TYPES.get(t, t)}" for n, t in columns.items())
    connection.execute(f'create schema if not exists "{source.schema_name}"')
    connection.execute(f"create or replace table {name} ({declared})")
    marks = ", ".join("?" * len(columns))
    rows = [[row[column] for column in columns] for row in MARTS[source.contract]()]
    assert rows
    connection.executemany(f"insert into {name} values ({marks})", rows)  # noqa: S608


_done: dict[str, list[tuple[ReportJob, Results]]] = {}


def computed(home: Path, migration: str) -> list[tuple[ReportJob, Results]]:
    """The reports of a migration, with the parameter values that its workbooks were saved with."""
    if migration in _done:
        return _done[migration]
    found = []
    for name in reports(migration):
        entries = [e for e in manifest(migration).data["report_parity"] if e["report"] == name]
        chosen = dict(entries[0].get("parameters") or {}) if entries else {}
        job = compile_report(project(), load_config(ROOT, {}), name, parameters=chosen)
        with duckdb.connect(str(home / DATABASE)) as connection:
            for data in job.datasets:
                fill(connection, data)

            def query(sql: str, at: duckdb.DuckDBPyConnection = connection) -> QueryResult:
                cursor = at.execute(sql)
                names = tuple(str(item[0]) for item in cursor.description or ())
                return QueryResult(names, tuple(map(tuple, cursor.fetchall())))

            found.append((job, compute(job, query)))
    _done[migration] = found
    return found


_rendered: dict[tuple[str, str], list[Rendered]] = {}


def rendered(home: Path, migration: str, binding: str) -> list[Rendered]:
    """The reports of a migration as one binding writes them, made once."""
    if (migration, binding) not in _rendered:
        _rendered[migration, binding] = [
            render(home, binding, home / binding / job.slug, job, results)
            for job, results in computed(home, migration)
        ]
    return _rendered[migration, binding]


# --- each migration has its reports ---------------------------------------------------------------


def test_all_eight_migrations_are_here() -> None:
    folders = {path.name[:7] for path in (ROOT / "migrations").iterdir() if path.is_dir()}
    assert folders == set(IDS)


@pytest.mark.parametrize("migration", IDS)
def test_the_manifest_lists_valid_reports_that_replace_the_workbook(migration: str) -> None:
    replaced: set[str] = set()
    for data in reports(migration).values():
        replaced |= set(ReportSpec.model_validate(data).replaces)
    folder = manifest(migration).folder
    bundles = manifest(migration).data["legacy"]["workbooks"]
    old = {project().artifacts[f"{folder}/{path}"].data["file"]["path"] for path in bundles}
    assert old
    assert old <= replaced


@pytest.mark.parametrize("migration", IDS)
def test_v14_is_green_in_the_committed_evidence(migration: str) -> None:
    evidence = ROOT / folder_of(ROOT, migration) / "evidence"
    summary = json.loads((evidence / "summary.json").read_text(encoding="utf-8"))
    (step,) = [item for item in summary["steps"] if item["id"] == "V14"]
    assert (step["status"], step["findings"]) == ("pass", [])
    # `--steps V14` writes evidence too, without the proof that the marts below are right.
    skipped = {item["id"] for item in summary["steps"] if item["status"] == "skipped"}
    assert skipped <= {"V10", "V11", "V12"}, "the evidence is not of a whole verify"
    assert "evidence/report-parity.md" in step["artifacts"]
    text = (evidence / "report-parity.md").read_text(encoding="utf-8")
    entries = manifest(migration).data["report_parity"]
    assert entries
    for name in [*reports(migration), *(entry["name"] for entry in entries)]:
        assert f"`{name}`" in text
    for binding in full_bindings():
        assert f"`{binding}`" in text


@pytest.mark.parametrize("migration", IDS)
def test_a_difference_from_the_old_workbook_is_an_error(migration: str) -> None:
    """Decision of the owner, 2026-12-27: `gating` for all 8 migrations."""
    entries = manifest(migration).data["report_parity"]
    assert entries
    assert [entry["name"] for entry in entries if entry.get("gating", True) is not True] == []


# --- the reports show what people saw -------------------------------------------------------------


@pytest.mark.parametrize("migration", IDS)
def test_the_excel_report_shows_the_numbers_people_saw(migration: str, home: Path) -> None:
    files = [item.out / path for item in rendered(home, migration, "excel") for path in item.files]
    old = OLD[migration]
    rows = golden(ROOT, migration, old.case)
    for language in ("vi", "en"):
        sheets = sheets_of([path for path in files if path.name.endswith(f".{language}.xlsx")])
        wrong = [
            f"{language}, {[row[key] for key in old.keys]}: no {row[name] or 'empty'} ({name})"
            for row in rows
            for name, near in old.numbers.items()
            if not sheets.shows([row[key] for key in old.keys], row[name], near)
        ]
        assert not wrong, f"{len(wrong)} numbers are missing: {wrong[:5]}"
        assert not old.absent() & sheets.texts()


@pytest.mark.parametrize("migration", IDS)
@pytest.mark.parametrize("binding", rendering_bindings())
def test_every_binding_renders_the_report(binding: str, migration: str, home: Path) -> None:
    for item in rendered(home, migration, binding):
        assert item.files
        assert all((item.out / path).is_file() for path in item.files)
        assert item.validate() == []


@needs_soffice
def test_the_excel_report_of_ret_001_opens_without_errors(home: Path, tmp_path: Path) -> None:
    """LibreOffice opens both files and saves them again with every number that people saw."""
    (item,) = rendered(home, "RET-001", "excel")
    old = OLD["RET-001"]
    files = [item.out / path for path in item.files if path.suffix == ".xlsx"]
    assert len(files) == 2
    for file in converted(files, tmp_path):
        sheets = sheets_of([file])
        for row in golden(ROOT, "RET-001", old.case):
            for name, near in old.numbers.items():
                assert sheets.shows([row[key] for key in old.keys], row[name], near), (row, name)


@pytest.mark.parametrize("migration", IDS)
@pytest.mark.parametrize("binding", rendering_bindings())
def test_every_binding_shows_the_computed_numbers(binding: str, migration: str, home: Path) -> None:
    for item in rendered(home, migration, binding):
        assert check_outputs(item.job, item.results, item.read(), binding) == []


# --- the search itself ----------------------------------------------------------------------------

GRID: list[list[Any]] = [
    [None, "2026-01", None, "2026-02", None],
    ["Vùng", "Doanh thu", "Số đơn", "Doanh thu", "Số đơn"],
    ["HN", 100.5, 7, 200.0, 8],
    ["HCM", 300.0, None, 400.0, 9],
]


@pytest.mark.parametrize(
    ("keys", "number", "near", "there"),
    [
        (["2026-01", "HN"], "100.50", 0, True),
        (["2026-02", "HN"], "8", 0, True),  # the month stands above the first of two columns
        (["2026-01", "HN"], "200.00", 0, False),  # the number of the next month
        (["2026-02", "HCM"], "200", 0, False),  # the number of the other region
        (["2026-01", "HN"], "100.4999", 0, False),
        (["2026-01", "HN"], "100.4999", 0.0002, True),
        (["2026-01", "DN"], "100.50", 0, False),
        (["2026-01", "HCM"], "", 0, True),
        (["2026-02", "DN"], "", 0, False),  # an empty value needs its row
    ],
)
def test_a_number_is_found_only_by_its_keys(
    keys: list[str], number: str, near: float, there: bool
) -> None:
    assert Sheets([GRID]).shows(keys, number, near) is there
