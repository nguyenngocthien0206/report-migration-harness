"""Helpers of the tests of `legacy-oracle`: the demo project with oracle and parity blocks.

The tables here are written by hand from SPEC 15.5, `demo/README.md` and `demo/estate/catalog.py`.
Never fill them from the code under test. Every command runs in this process with `--json`, as a
human, and nothing talks to a network.

The project is built once per test module (see `oracle_fixtures`):

1. the demo estate with its 8 workbooks (`base_project` of the workbook tests) and `demo/`;
2. `inventory scan --source sqlserver --workbooks inventory/sources/workbooks`;
3. `inventory plan` + `--create` with the ids of SPEC 15.5, then `harness extract <ID>`;
4. `harness demo setup --no-docker`, which writes `.local/legacy/*.duckdb`;
5. `legacy.oracle` and `parity` written into each manifest, as a person would.

Manifests carry no postfilter and no `legacy_expr`, so their oracle equals `<case>.oracle.csv`.
Tests that need one copy the project and add it.
"""

from __future__ import annotations

import contextlib
import csv
import datetime as dt
import hashlib
import io
import os
import re
import shutil
import signal
import socket
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
# The workbook tests own the project helpers; they are not on `pythonpath`.
sys.path.insert(0, str(ROOT / "tests" / "workbooks"))

from workbook_support import (  # noqa: E402
    FILES,
    HUMAN,
    NEVER_USED,
    OBJECTS,
    Done,
    base_project,
    edit_yaml,
    harness,
    load,
    migration,
    scaffold,
    scan,
)

__all__ = [
    "FILES",
    "HUMAN",
    "NEVER_USED",
    "OBJECTS",
    "Done",
    "edit_yaml",
    "harness",
    "load",
    "migration",
    "scan",
]

LEGACY_GOLDEN = ROOT / "tests" / "golden" / "legacy"
BUNDLE_GOLDEN = ROOT / "tests" / "golden" / "bundles"
EMULATION_GOLDEN = ROOT / "tests" / "golden" / "emulation"
SNAPSHOT_FILE = "ret_003_inventory_turnover_2026Q2.csv"
SNAPSHOTS = ROOT / "inventory" / "sources" / "snapshots"

# SPEC 15.5 and demo/README.md: database and kind of each export object.
DATABASES = {
    "RET-001": "SalesDB",
    "RET-002": "SalesDB",
    "RET-003": "SalesDB",
    "TEL-001": "BssDB",
    "TEL-002": "BssDB",
    "TEL-003": "BssDB",
    "MKT-001": "MktDB",
    "MKT-002": "MktDB",
}
CONNECTIONS = {"SalesDB": "salesdb", "BssDB": "bssdb", "MktDB": "mktdb"}
SECRETS = {"salesdb": "SALESDB_URL", "bssdb": "BSSDB_URL", "mktdb": "MKTDB_URL"}
PROCEDURES = frozenset({"RET-002", "RET-003", "TEL-002", "MKT-001"})
# SPEC 15.5 "Oracle" column; procedures with temp tables get an owner-reviewed emulation.sql.
EMULATED_WITH_FILE = ("RET-002", "RET-003", "TEL-002")
# Test SIM prefixes of the sheet `SIM test` of ARPU.xlsx (demo/README.md, books.py `TEST_PREFIXES`).
TEST_SIM_PREFIXES = ("840098", "840099")
# RET-001: the pasted data of the sheet `Data`, header included; column E is the ROUND formula.
RET_001_RANGE = "A1:D19"
AS_OF = dt.date(2026, 7, 3)

# Parity cases (SPEC 5.8), copied by hand from demo/estate/catalog.py. `Between(column, low,
# high)` is `<column> between <low> and <high>`, bounds included.
H1_MONTHS = "ReportMonth between '2026-01' and '2026-06'"
FEB_MONTH = "ReportMonth between '2026-02' and '2026-02'"
CASES: dict[str, list[dict[str, Any]]] = {
    "RET-001": [
        {"name": "h1_2026", "legacy_params": {}, "legacy_filter": H1_MONTHS},
        {"name": "feb_boundary", "legacy_params": {}, "legacy_filter": FEB_MONTH},
    ],
    "RET-002": [
        {
            "name": "q2_2026",
            "legacy_params": {"FromDate": "2026-04-01", "ToDate": "2026-06-30", "TopN": 20},
        },
        {
            "name": "mar_2026",
            "legacy_params": {"FromDate": "2026-03-01", "ToDate": "2026-03-31", "TopN": 10},
        },
    ],
    "RET-003": [
        {"name": "q2_2026", "legacy_params": {"Quarter": "2026Q2"}},
        {"name": "q1_2026", "legacy_params": {"Quarter": "2026Q1"}},
    ],
    "TEL-001": [
        {"name": "h1_2026", "legacy_params": {}, "legacy_filter": H1_MONTHS},
        {"name": "feb_boundary", "legacy_params": {}, "legacy_filter": FEB_MONTH},
    ],
    "TEL-002": [
        {"name": "jun_2026", "legacy_params": {"MonthEnd": "2026-06-30"}},
        {"name": "feb_2026", "legacy_params": {"MonthEnd": "2026-02-28"}},
    ],
    "TEL-003": [
        {
            "name": "h1_2026",
            "legacy_params": {},
            "legacy_filter": "RechargeHourUtc between cast('2025-12-31 17:00:00' as timestamp)"
            " and cast('2026-06-30 16:00:00' as timestamp)",
        },
        {
            "name": "first_of_june",
            "legacy_params": {},
            "legacy_filter": "RechargeHourUtc between cast('2026-05-31 17:00:00' as timestamp)"
            " and cast('2026-06-01 16:00:00' as timestamp)",
        },
    ],
    "MKT-001": [
        {"name": "jun_2026", "legacy_params": {"Month": "2026-06"}},
        {"name": "feb_2026", "legacy_params": {"Month": "2026-02"}},
    ],
    "MKT-002": [
        {
            "name": "h1_2026",
            "legacy_params": {},
            "legacy_filter": "ConversionDate between cast('2026-01-01' as date)"
            " and cast('2026-06-30' as date)",
        },
        {
            "name": "feb_boundary",
            "legacy_params": {},
            "legacy_filter": "ConversionDate between cast('2026-02-01' as date)"
            " and cast('2026-02-28' as date)",
        },
    ],
}
# Parity case names follow `^[a-z][a-z0-9_]*$`; the golden files of RET-003 start with a digit.
GOLDEN_NAMES = {("RET-003", "q2_2026"): "2026q2", ("RET-003", "q1_2026"): "2026q1"}
ALL_CASES = [(report, case["name"]) for report, cases in CASES.items() for case in cases]

# Keys and measures: legacy result column -> target column (SPEC 5.8).
KEYS: dict[str, dict[str, str]] = {
    "RET-001": {"ReportMonth": "report_month", "Region": "region"},
    "RET-002": {"ProductCode": "product_code"},
    "RET-003": {"StoreCode": "store_code"},
    "TEL-001": {"ReportMonth": "report_month", "MsisdnPrefix": "msisdn_prefix"},
    "TEL-002": {"MonthEnd": "month_end", "SubscriptionType": "subscription_type"},
    "TEL-003": {"RechargeHourUtc": "recharge_hour_utc", "Channel": "channel"},
    "MKT-001": {"CampaignCode": "campaign_code"},
    "MKT-002": {"OrderID": "order_id"},
}
MEASURES: dict[str, dict[str, str]] = {
    "RET-001": {"NetRevenueRaw": "net_revenue", "OrderCount": "order_count"},
    "RET-002": {"QuantityNet": "quantity_net", "RevenueNetVND": "revenue_net_vnd"},
    "RET-003": {
        "CogsVND": "cogs_vnd",
        "AvgInventoryVND": "avg_inventory_vnd",
        "Turnover": "turnover",
    },
    "TEL-001": {"RevenueVND": "revenue_vnd", "AvgDailyActives": "avg_daily_actives"},
    "TEL-002": {"ActiveAtStart": "active_at_start", "ChurnedCount": "churned_count"},
    "TEL-003": {"RechargeCount": "recharge_count", "AmountVND": "amount_vnd"},
    "MKT-001": {"SpendUSD": "spend_usd", "RevenueVND": "revenue_vnd"},
    "MKT-002": {"RevenueVND": "revenue_vnd"},
}
# An existing profile: retail-ecommerce ships `retail_sales`; telco and marketing ship none, so
# they use the core pack of the repository, which the project gets in `build_project`.
PROFILES = {"RET": "retail-ecommerce/retail_sales", "TEL": "core/default", "MKT": "core/default"}


def golden_name(report: str, case: str) -> str:
    """The name of the golden files of a parity case."""
    return GOLDEN_NAMES.get((report, case), case)


def case_of(report: str, name: str) -> dict[str, Any]:
    """A parity case of the table above."""
    return next(case for case in CASES[report] if case["name"] == name)


# --- types of the result set ------------------------------------------------------------------

_DECIMAL = re.compile(r"^(?:decimal|numeric)\((\d+),\s*(\d+)\)$")
_INTEGERS = ("int", "bigint", "smallint", "tinyint")


def result_types(report: str) -> dict[str, str]:
    """Columns and SQL Server types of the result set, from the golden bundle of extraction."""
    data = load(BUNDLE_GOLDEN / report / "bundle.yaml")
    return {column["name"]: column["type"] for column in data["result_sets"][0]["columns"]}


def scale(sql_type: str) -> int | None:
    """The scale of a decimal type, `money` 4, else None."""
    if sql_type == "money":
        return 4
    match = _DECIMAL.match(sql_type.lower())
    return int(match.group(2)) if match else None


def typed_value(text: str | None, sql_type: str) -> Any:
    """A value of a golden CSV file as the type that the oracle must give. Empty is null."""
    if text is None or text == "":
        return None
    kind = sql_type.lower()
    digits = scale(kind)
    if digits is not None:
        return Decimal(text).quantize(Decimal(1).scaleb(-digits))
    if kind in _INTEGERS:
        return int(text)
    if kind == "date":
        return dt.date.fromisoformat(text)
    if kind.startswith(("datetime", "smalldatetime")):
        return dt.datetime.fromisoformat(text)
    return text


def none_first(row: Sequence[Any]) -> tuple[tuple[bool, Any], ...]:
    """Sort key: ascending by all columns, null first."""
    return tuple((value is not None, value) for value in row)


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    """Header and rows of a CSV file."""
    with path.open(encoding="utf-8", newline="") as file:
        header, *rows = csv.reader(file)
    return header, rows


def golden_table(
    report: str, case: str, kind: str = "oracle"
) -> tuple[tuple[str, ...], list[tuple[Any, ...]]]:
    """Columns and typed rows of `<case>.<kind>.csv`, sorted with null first.

    Columns that are not in the result set (those that Excel added) keep their text, as Decimal
    when they are numbers.
    """
    header, rows = read_csv(LEGACY_GOLDEN / report / f"{golden_name(report, case)}.{kind}.csv")
    types = result_types(report)

    def value(text: str, column: str) -> Any:
        if column in types:
            return typed_value(text, types[column])
        return None if text == "" else Decimal(text)

    typed = [tuple(value(t, c) for t, c in zip(row, header, strict=True)) for row in rows]
    return tuple(header), sorted(typed, key=none_first)


def check_types(report: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    """Values whose Python type or decimal scale does not follow the bundle types."""
    types = result_types(report)
    wrong: list[str] = []
    for row in rows:
        for column, value in zip(columns, row, strict=True):
            if value is None:
                continue
            kind = types[column].lower()
            digits = scale(kind)
            if digits is not None:
                fits = isinstance(value, Decimal) and value.as_tuple().exponent == -digits
            elif kind in _INTEGERS:
                fits = type(value) is int
            elif kind == "date":
                fits = type(value) is dt.date
            elif kind.startswith(("datetime", "smalldatetime")):
                fits = isinstance(value, dt.datetime)
            else:
                fits = isinstance(value, str)
            if not fits:
                wrong.append(f"{column}={value!r} ({type(value).__name__}) is not {kind}")
    return wrong[:10]


def sha256_file(path: Path) -> str:
    """Hex digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(root: Path, *, skip: Sequence[str] = ()) -> dict[str, str]:
    """Hash of every file below `root`, except folders in `skip` (relative POSIX prefixes)."""
    found: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if any(relative == s or relative.startswith(f"{s}/") for s in skip):
            continue
        found[relative] = sha256_file(path)
    return found


# --- the project ------------------------------------------------------------------------------


def free_port() -> int:
    """A free TCP port on the loopback interface."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def oracle_block(report: str, folder: Path) -> dict[str, Any]:
    """`legacy.oracle` of a report, as SPEC 15.5 says (paths are relative to the migration)."""
    block: dict[str, Any] = {"mode": "emulated"}
    if report in EMULATED_WITH_FILE:
        block["emulation"] = "legacy/emulation.sql"
    if report == "RET-001":
        block["workbook_snapshot"] = {
            "sheet": "Data",
            "range": RET_001_RANGE,
            "as_of": AS_OF.isoformat(),
            "gating": False,
        }
    if report == "RET-003":
        target = folder / "legacy" / "snapshot" / SNAPSHOT_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SNAPSHOTS / SNAPSHOT_FILE, target)
        digest = (SNAPSHOTS / f"{SNAPSHOT_FILE}.sha256").read_text(encoding="utf-8").split()[0]
        block.update(mode="snapshot", snapshot=f"legacy/snapshot/{SNAPSHOT_FILE}", sha256=digest)
    return block


def parity_block(report: str) -> dict[str, Any]:
    """`parity` of a report (SPEC 5.8) without `legacy_expr`."""
    return {
        "profile": PROFILES[report[:3]],
        "keys": dict(KEYS[report]),
        "measures": {
            name: {"column": column, "abs_tolerance": 0}
            for name, column in MEASURES[report].items()
        },
        "cases": [dict(case) for case in CASES[report]],
        "max_rows": 200000,
    }


def configure(root: Path, report: str) -> None:
    """Write `legacy.oracle` and `parity` into a manifest, and copy the reviewed emulation."""
    folder = migration(root, report)
    emulation = EMULATION_GOLDEN / report / "emulation.sql"
    if report in EMULATED_WITH_FILE and emulation.is_file():
        # Missing ones fail `test_golden_emulations_exist`, and the cases that need them.
        shutil.copyfile(emulation, folder / "legacy" / "emulation.sql")
    block = oracle_block(report, folder)

    def change(data: Any) -> None:
        data["legacy"]["oracle"] = block
        data["parity"] = parity_block(report)

    edit_yaml(folder / "migration.yaml", change)


def build_project(target: Path) -> dict[str, Any]:
    """The whole demo project; see the module docstring. Returns the root and what each step did."""
    root = base_project(target)
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(ROOT / "demo", root / "demo", ignore=ignore)
    # The repository's core pack (it has parity profiles) and full canonical function catalog;
    # the example project ships excerpts.
    for folder in ("packs/core", "platforms"):
        shutil.rmtree(root / folder)
        shutil.copytree(ROOT / folder, root / folder, ignore=ignore)
    scan(root).ok()
    scaffold(root)
    found: dict[str, Any] = {"root": root}
    for report in FILES:
        found[report] = harness(root, "extract", report)
    found["setup"] = harness(root, "demo", "setup", "--no-docker", "--api-port", str(free_port()))
    for report in FILES:
        if found[report].code == 0:
            configure(root, report)
    return found


def stop_demo(root: Path) -> None:
    """Never leave the API of `demo setup` behind, not even when `reset` is broken."""
    harness(root, "demo", "reset")
    for entry in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            # The folder is new and belongs to this test, so only its own processes name it.
            if str(root).encode() in (entry / "cmdline").read_bytes():
                os.kill(int(entry.name), signal.SIGTERM)


def copy_project(source: Path, target: Path) -> Path:
    """A copy that a test may change. `.local` comes along: the databases are files."""
    return Path(shutil.copytree(source, target, symlinks=True))


def set_oracle(root: Path, report: str, **fields: Any) -> None:
    """Change fields of `legacy.oracle`; None removes a field."""

    def change(data: Any) -> None:
        block = data["legacy"]["oracle"]
        for key, value in fields.items():
            if value is None:
                block.pop(key, None)
            else:
                block[key] = value

    edit_yaml(migration(root, report) / "migration.yaml", change)


def change_parity(root: Path, report: str, change: Callable[[Any], None]) -> None:
    """Change the `parity` block of a manifest."""
    edit_yaml(migration(root, report) / "migration.yaml", lambda data: change(data["parity"]))


def set_case(root: Path, report: str, name: str, **fields: Any) -> None:
    """Change fields of one parity case; None removes a field."""

    def change(parity: Any) -> None:
        case = next(c for c in parity["cases"] if c["name"] == name)
        for key, value in fields.items():
            if value is None:
                case.pop(key, None)
            else:
                case[key] = value

    change_parity(root, report, change)


def add_case(root: Path, report: str, case: Mapping[str, Any]) -> None:
    """Append a parity case."""
    change_parity(root, report, lambda parity: parity["cases"].append(dict(case)))


def set_dialect(root: Path, connection: str, dialect: str) -> None:
    """Change the dialect of a legacy connection in `harness.yaml`."""

    def change(data: Any) -> None:
        data["connections"][connection]["dialect"] = dialect

    edit_yaml(root / "harness.yaml", change)


def lines(text: str) -> list[str]:
    """Lines of a CSV text without the line ends."""
    return text.split("\n")[:-1] if text.endswith("\n") else text.split("\n")


def parse_csv_text(text: str, report: str) -> tuple[list[str], list[tuple[Any, ...]]]:
    """What `csv_text` wrote, typed like the golden files, sorted with null first."""
    header, *rows = csv.reader(io.StringIO(text, newline=""))
    types = result_types(report)
    typed = [
        tuple(typed_value(t, types[c]) for t, c in zip(row, header, strict=True)) for row in rows
    ]
    return header, sorted(typed, key=none_first)


# --- the code under test ------------------------------------------------------------------------


def run(root: Path, report: str, case: str | None, **options: Any) -> Any:
    """`run_oracle` on the project at `root`, without the environment of this machine."""
    from harness.core.legacy_oracle import run_oracle
    from harness.core.project import Project

    options.setdefault("env", {})
    return run_oracle(Project.load(root), report, case, **options)


def as_csv(result: Any) -> str:
    """`csv_text` of a result."""
    from harness.core.legacy_oracle import csv_text

    text: str = csv_text(result)
    return text
