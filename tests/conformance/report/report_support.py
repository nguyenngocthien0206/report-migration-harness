"""Helpers of the report suite (`report-layer`, SPEC 40, 12 `conformance/report`).

The project is the example project of `tests/fixtures/examples` with one more mart, `sample_sales`,
and one more report, `rpt.retail.every_block`, which has every block type on two pages. The mart has
a null, accents and a negative number. `report_expected.py` holds what the report must show, worked
out by hand from the rows below, never by running the code under test.

Nothing runs in the example project itself: unit tests lay changed files over it in memory, and the
conformance tests work on a copy.
"""

from __future__ import annotations

import copy
import datetime as dt
import io
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from ruamel.yaml import YAML

from harness.core.config import load_config
from harness.core.project import Project
from harness.core.registry import discover_bindings, load
from harness.core.report.compute import compute
from harness.core.report.job import compile_report
from harness.core.report.models import BlockJob, ReportJob, Results, View
from harness.interfaces import (
    ExecContext,
    Finding,
    QueryResult,
    ReportOutput,
    ShownBlock,
    ShownData,
)

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "tests" / "fixtures" / "examples"
IGNORED = shutil.ignore_patterns("build", ".local", "__pycache__", ".harness")
DATABASE = ".local/target.duckdb"

EVERY_BLOCK = "rpt.retail.every_block"
SPEC_FILE = "reports/retail/every_block.report.yaml"
CONTRACT_FILE = "catalog/contracts/target/mart.retail.sample_sales.odcs.yaml"
PRODUCT_FILE = "catalog/products/target/target.retail.revenue-reporting.odps.yaml"
PORT = "target.retail.revenue-reporting/sample_sales"
RELATION = "dev_marts.mart_sample_sales"
LANGUAGES = ("vi", "en")
MAX_ROWS = 100_000

JAN, FEB, MAR = dt.date(2026, 1, 31), dt.date(2026, 2, 28), dt.date(2026, 3, 31)
COLUMNS = ("sold_on", "store", "channel", "quantity", "revenue", "cost")
TYPES = ("date", "varchar", "varchar", "bigint", "decimal(18,2)", "decimal(18,2)")
# One row per day and store. The revenue of Cần Thơ is not known, and Đà Nẵng returned goods.
ROWS: list[tuple[Any, ...]] = [
    (JAN, "Hà Nội", "Cửa hàng", 10, Decimal("1000.50"), Decimal("600.00")),
    (JAN, "Đà Nẵng", "Cửa hàng", 3, Decimal("-250.25"), Decimal("100.00")),
    (FEB, "Cần Thơ", None, 0, None, Decimal("0.00")),
    (FEB, "Hà Nội", "Trực tuyến", 4, Decimal("400.00"), Decimal("160.00")),
    (MAR, "Đà Nẵng", "Trực tuyến", 5, Decimal("512800000.12"), Decimal("256400000.06")),
    (MAR, "Hà Nội", "Cửa hàng", 6, Decimal("0.00"), Decimal("0.00")),
]

type Spec = dict[str, Any]
type Change = Callable[[Spec], None]

SALES_SQL = """\
select sold_on, store, channel, quantity, revenue, cost
from sample_sales
where sold_on <= :until and quantity >= :min_quantity
"""
SUM = {"aggregation": "sum"}
MARGIN = {"aggregation": "ratio", "numerator": "revenue", "denominator": "cost"}


def _kpi(name: str, value: str, english: str, vietnamese: str, **made: Any) -> Spec:
    return {
        "type": "kpi",
        "name": name,
        "dataset": "sales",
        "value": value,
        "label_en": english,
        "label_vi": vietnamese,
        **made,
    }


def _chart(name: str, kind: str, y: str, **more: Any) -> Spec:
    return {
        "type": "chart",
        "name": name,
        "chart": kind,
        "dataset": "sales",
        "x": "store",
        "y": y,
        **more,
    }


OVERVIEW = [
    {
        "type": "text",
        "name": "intro",
        "text_en": "Sales of the **sample** stores.",
        "text_vi": "Doanh số các cửa hàng **mẫu** ở Đà Nẵng.",
    },
    _kpi("total_revenue", "revenue", "Total revenue", "Tổng doanh thu", **SUM),
    _kpi("margin", "margin", "Revenue per cost", "Doanh thu trên giá vốn", **MARGIN),
    _kpi("last_day", "sold_on", "Last day", "Ngày cuối", aggregation="max"),
    _kpi("unsold", "quantity", "Unsold", "Chưa bán", **SUM) | {"dataset": "nothing"},
    {
        "type": "pivot",
        "name": "by_store",
        "dataset": "sales",
        "rows": ["store"],
        "columns": ["sold_on"],
        "values": [
            {"field": "revenue", **SUM},
            {"field": "quantity", **SUM},
            {"field": "margin", **MARGIN},
        ],
        "totals": {"rows": True, "columns": True},
    },
    _chart("by_day", "column", "revenue", series="sold_on", **SUM),
]
DETAILS = [
    {
        "type": "table",
        "name": "every_sale",
        "dataset": "sales",
        "columns": ["store", "sold_on", "channel", "quantity", "revenue"],
    },
    {"type": "table", "name": "empty_table", "dataset": "nothing"},
    {
        "type": "pivot",
        "name": "empty_pivot",
        "dataset": "nothing",
        "rows": ["store"],
        "columns": [],
        "values": [{"field": "quantity", **SUM}],
        "totals": {"rows": False, "columns": True},
    },
    {
        "type": "pivot",
        "name": "shops",
        "dataset": "sales",
        "rows": ["store"],
        "columns": [],
        "values": [
            {"field": "revenue", "aggregation": "avg"},
            {"field": "quantity", "aggregation": "max"},
            {"field": "cost", "aggregation": "min"},
            {"field": "channel", "aggregation": "count"},
        ],
        "filters": ["channel = 'Cửa hàng'", "quantity > 3"],
    },
    _chart("line", "line", "quantity", **SUM),
    _chart("area", "area", "margin", **MARGIN),
    _chart("bar", "bar", "quantity", **SUM),
    _chart("share", "pie", "quantity", **SUM),
    _chart("points", "scatter", "quantity", **SUM) | {"x": "cost"},
]


def every_block() -> Spec:
    """The report spec, a new copy each time."""
    return copy.deepcopy(
        {
            "id": EVERY_BLOCK,
            "title_en": "Sample sales",
            "title_vi": "Doanh số mẫu",
            "owner": "retail-owner@example.com",
            "audience": ["group:retail-analysts"],
            "parameters": [
                {
                    "name": "until",
                    "type": "date",
                    "default": "2026-02-28",
                    "allowed_values_from": "days.sold_on",
                },
                {"name": "min_quantity", "type": "integer", "default": 0},
            ],
            "datasets": [
                {"name": "sales", "from": PORT, "select": SALES_SQL},
                {
                    "name": "days",
                    "from": PORT,
                    "select": "select distinct sold_on from sample_sales",
                },
                {
                    "name": "nothing",
                    "from": PORT,
                    "select": "select store, quantity from sample_sales where quantity > 1000",
                },
            ],
            "pages": [
                {
                    "name": "overview",
                    "title_en": "Overview",
                    "title_vi": "Tổng quan",
                    "blocks": OVERVIEW,
                },
                {
                    "name": "details",
                    "title_en": "Details",
                    "title_vi": "Chi tiết",
                    "blocks": DETAILS,
                },
            ],
            "formatting": {
                "labels": {
                    "store": {"en": "Store", "vi": "Cửa hàng"},
                    "revenue": {"en": "Revenue", "vi": "Doanh thu"},
                    "margin": {"en": "Revenue per cost", "vi": "Doanh thu trên giá vốn"},
                },
                "numbers": {"revenue": "#,##0.00", "quantity": "#,##0", "margin": "0.0000"},
                "units": {"revenue": "VND"},
                "conditional": [{"column": "revenue", "when": "< 0", "style": "bad"}],
            },
            "refresh": {"deliveries": []},
        }
    )


def block(spec: Spec, path: str) -> Spec:
    """One block of a spec by `<page>/<block>`."""
    page, _, name = path.partition("/")
    (blocks,) = [item["blocks"] for item in spec["pages"] if item["name"] == page]
    found: list[Spec] = [item for item in blocks if item.get("name") == name]
    assert len(found) == 1, f"{path}: {len(found)} blocks"
    return found[0]


def _contract() -> Spec:
    kinds = ("date", "string", "string", "integer", "number", "number")
    properties = []
    for name, kind, physical in zip(COLUMNS, kinds, TYPES, strict=True):
        item: Spec = {"name": name, "logicalType": kind, "physicalType": physical}
        item |= {"classification": "internal", "description": f"Synthetic {name} of the tests."}
        if name in ("sold_on", "store"):
            item |= {"required": True, "primaryKey": True}
        properties.append(item)
    table = {"name": "mart_sample_sales", "physicalType": "table", "properties": properties}
    return {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": "mart.retail.sample_sales",
        "name": "mart_sample_sales",
        "version": "1.0.0",
        "status": "draft",
        "domain": "retail",
        "servers": [
            {
                "server": "duckdb-local",
                "type": "duckdb",
                "database": ".local/target.duckdb",
                "schema": "marts",
            }
        ],
        "schema": [table | {"physicalName": "mart_sample_sales"}],
        "customProperties": [
            {"property": "harness.kind", "value": "mart"},
            {"property": "harness.businessTimezone", "value": "Asia/Ho_Chi_Minh"},
        ],
    }


# --- the project --------------------------------------------------------------------------------


def to_text(data: Any) -> str:
    """YAML text of plain data, or of a document read by `read_yaml`."""
    yaml = YAML()
    yaml.width = 4096
    out = io.StringIO()
    yaml.dump(data, out)
    return out.getvalue()


def read_yaml(path: Path) -> Any:
    """A YAML file, round-trip."""
    return YAML().load(path.read_text(encoding="utf-8"))


def files(change: Change | None = None) -> dict[str, str]:
    """The files that the test project has on top of the example project."""
    spec = every_block()
    if change is not None:
        change(spec)
    product = read_yaml(EXAMPLES / PRODUCT_FILE)
    product["outputPorts"].append(
        {
            "name": "sample_sales",
            "description": "Synthetic sales of the report tests",
            "type": "tables",
            "version": "1.0.0",
            "contractId": "mart.retail.sample_sales",
        }
    )
    return {
        SPEC_FILE: to_text(spec),
        CONTRACT_FILE: to_text(_contract()),
        PRODUCT_FILE: to_text(product),
    }


def overlaid(over: Mapping[str, str]) -> Project:
    """The example project with some files replaced or added in memory. Nothing is written."""
    listed = {
        path.relative_to(EXAMPLES).as_posix()
        for path in EXAMPLES.rglob("*")
        if path.is_file() and not {"build", ".local", ".harness"} & set(path.parts)
    }

    def read(path: str) -> str:
        return over[path] if path in over else (EXAMPLES / path).read_text(encoding="utf-8")

    return Project.build(EXAMPLES, sorted(listed | set(over)), read)


def project_copy(target: Path, change: Change | None = None) -> Path:
    """The test project on disk, with the mart built in the DuckDB file of `dev`."""
    shutil.copytree(EXAMPLES, target, ignore=IGNORED)
    for name, text in files(change).items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text(text, encoding="utf-8")
    (target / DATABASE).parent.mkdir()
    with duckdb.connect(str(target / DATABASE)) as connection:
        create_mart(connection)
    return target


def create_mart(connection: duckdb.DuckDBPyConnection) -> None:
    """Create the marts of the test project: `sample_sales`, and that of RET-001."""
    declared = ", ".join(f"{n} {t}" for n, t in zip(COLUMNS, TYPES, strict=True))
    connection.execute("create schema dev_marts")
    connection.execute(f"create table {RELATION} ({declared})")
    connection.executemany(f"insert into {RELATION} values (?, ?, ?, ?, ?, ?)", ROWS)  # noqa: S608
    connection.execute(
        "create table dev_marts.mart_monthly_net_revenue (report_month varchar, region varchar,"
        " net_revenue decimal(38,6), order_count bigint)"
    )
    connection.executemany(
        "insert into dev_marts.mart_monthly_net_revenue values (?, ?, ?, ?)", REVENUE
    )


# Net revenue by month and region for the report of the example project.
REVENUE = [
    ("2026-01", "HN", Decimal(100), 10),
    ("2026-01", "HCM", Decimal(250), 20),
    ("2026-02", "HN", Decimal(-40), 1),
    ("2026-06", "DN", Decimal(15), 2),
    ("2026-07", "HN", Decimal(9999), 99),
]


# --- jobs and results ---------------------------------------------------------------------------


def compiled(
    change: Change | None = None,
    parameters: Mapping[str, Any] | None = None,
    report: str = EVERY_BLOCK,
) -> ReportJob:
    """Compile the report after a change of its spec, without writing a file."""
    project = overlaid(files(change))
    return compile_report(project, load_config(EXAMPLES, {}), report, parameters=parameters)


def run(job: ReportJob, extra: Sequence[str] = ()) -> Results:
    """Compute a job on a DuckDB in memory. `extra` are statements that change the mart first."""
    with duckdb.connect() as connection:
        create_mart(connection)
        for statement in extra:
            connection.execute(statement)

        def query(sql: str) -> QueryResult:
            cursor = connection.execute(sql)
            names = tuple(str(item[0]) for item in cursor.description or ())
            return QueryResult(names, tuple(map(tuple, cursor.fetchall())))

        return compute(job, query)


def shown(
    change: Change | None = None,
    parameters: Mapping[str, Any] | None = None,
    extra: Sequence[str] = (),
) -> dict[str, View]:
    """What each block shows, by `<page>/<block>`."""
    return dict(run(compiled(change, parameters), extra).views)


def titles(job: ReportJob, results: Results, item: BlockJob, language: str) -> dict[str, str]:
    """What the reader sees as the title of each field. A KPI has a label of its own."""
    view, unit = results.views[item.path], job.formatting.units
    if item.spec.type == "kpi":
        (name,) = view.fields
        label = str(getattr(item.spec, f"label_{language}"))
        return {name: f"{label} ({unit[name]})" if name in unit else label}
    names = (*view.row_fields, *view.column_fields, *view.fields)
    return {name: job.label(name, language) for name in names}


def faithful(job: ReportJob, results: Results) -> list[ReportOutput]:
    """The output of a binding that makes no mistake."""
    return [
        ReportOutput(
            language=language,
            title=job.titles[language],
            parameters={item.name: item.value for item in job.parameters},
            pages=tuple(page.name for page in job.pages),
            blocks=tuple(
                ShownBlock(
                    page=item.page,
                    name=item.name,
                    type=item.spec.type,
                    cells=dict(results.views[item.path].cells),
                    text=str(getattr(item.spec, f"text_{language}", "")),
                    labels=titles(job, results, item, language),
                )
                for item in job.blocks
            ),
            datasets={
                name: ShownData(tuple(job.label(c, language) for c in rows.columns), rows.rows)
                for name, rows in results.datasets.items()
            },
        )
        for language in LANGUAGES
    ]


# --- bindings -----------------------------------------------------------------------------------


def full_bindings() -> list[str]:
    """Every registered full report binding: the conformance suite runs each one."""
    return [info.name for info in discover_bindings("report") if info.target_status == "full"]


def rendering_bindings() -> list[str]:
    """Every registered report binding that writes files, also those that show nothing here."""
    return [info.name for info in discover_bindings("report") if info.target_status != "stub"]


@dataclass(frozen=True, slots=True)
class Rendered:
    """A report that one binding wrote, with what it should show."""

    root: Path
    binding: str
    job: ReportJob
    results: Results
    out: Path
    files: tuple[Path, ...]

    def read(self, parameters: Mapping[str, Any] | None = None) -> list[ReportOutput]:
        """What a reader sees, by default for the parameter values of the job."""
        values = {item.name: item.value for item in self.job.parameters} | dict(parameters or {})
        context = ExecContext(env="dev", sandbox=str(self.root / DATABASE), root=self.root)
        return list(load("report", self.binding)().read(self.out, context, values))

    def validate(self) -> list[Finding]:
        """The structural checks of the binding."""
        return list(load("report", self.binding)().validate(self.out))


def on_disk(
    root: Path, parameters: Mapping[str, Any] | None = None, report: str = EVERY_BLOCK
) -> tuple[ReportJob, Results]:
    """Compile and compute a report of a project copy, from its DuckDB file."""
    job = compile_report(
        Project.load(root), load_config(root, {}), report, "dev", parameters=parameters
    )
    with duckdb.connect(str(root / DATABASE), read_only=True) as connection:

        def query(sql: str) -> QueryResult:
            cursor = connection.execute(sql)
            names = tuple(str(item[0]) for item in cursor.description or ())
            return QueryResult(names, tuple(map(tuple, cursor.fetchall())))

        return job, compute(job, query)


def render(root: Path, binding: str, out: Path, job: ReportJob, results: Results) -> Rendered:
    """Render through the protocol, as `harness report render` does."""
    tool = load("report", binding)()
    artifact = {"job": job, "results": results}
    profile = {"name": "duckdb", "database": str(root / DATABASE)}
    support = tool.supports(artifact, profile)
    assert support.supported, support.unsupported_fields
    made = tool.render(artifact, profile, out)
    return Rendered(root, binding, job, results, out, tuple(made.files))


def tree(folder: Path) -> dict[str, bytes]:
    """Every file below a folder with its bytes."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
