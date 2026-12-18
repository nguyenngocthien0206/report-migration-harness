"""Generated files that are committed: workbooks, snapshot, usage and golden answers."""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

from estate.catalog import AS_OF, REPORTS
from estate.data import Estate, build
from estate.expected import oracle, report
from estate.files import csv_text
from estate.tables import Table

GOLDEN = Path("tests/golden/legacy")
SNAPSHOTS = Path("inventory/sources/snapshots")
USAGE = Path("inventory/usage")
WORKBOOKS = Path("inventory/sources/workbooks")
FOLDERS = (GOLDEN, SNAPSHOTS, USAGE, WORKBOOKS)

# object, type, executions in 180 days, days since the last one, who ran it
OBJECT_USAGE = (
    ("SalesDB", "vw_ExportMonthlyRevenue", "view", 14, 2, "retail-analyst"),
    ("SalesDB", "usp_ExportTopProducts", "procedure", 27, 1, "retail-analyst"),
    ("SalesDB", "usp_ExportInventoryTurnover", "procedure", 4, 2, "supply-analyst"),
    ("SalesDB", "fn_QuarterStart", "function", 4, 2, "supply-analyst"),
    ("SalesDB", "vw_ExportMonthlyRevenue_OLD", "view", 0, None, None),
    ("SalesDB", "usp_ExportCustomerList_2019", "procedure", 0, 742, "retail-analyst"),
    ("BssDB", "vw_ExportArpu", "view", 12, 2, "telco-analyst"),
    ("BssDB", "usp_ExportChurn", "procedure", 7, 2, "telco-analyst"),
    ("BssDB", "vw_ExportRechargeDaily", "view", 121, 0, "telco-analyst"),
    ("BssDB", "usp_LoadSubscriberDaily", "procedure", 180, 0, "svc-sqlagent"),
    ("BssDB", "vw_ExportPlanMix_TEST", "view", 0, None, None),
    ("MktDB", "usp_ExportCampaignSpendRevenue", "procedure", 9, 1, "marketing-analyst"),
    ("MktDB", "vw_ExportTouchpointConversions", "view", 16, 1, "marketing-analyst"),
    ("MktDB", "usp_ExportEmailStats_2018", "procedure", 0, 1103, "marketing-analyst"),
)
AGENT_JOBS = (
    (
        "BSS nightly load",
        1,
        "Load SubscriberDaily",
        "BssDB",
        "EXEC dbo.usp_LoadSubscriberDaily @SnapshotDate = <yesterday>",
        "daily 01:15",
        True,
        "2026-07-03T01:15:00",
        "succeeded",
    ),
    (
        "Customer list 2019",
        1,
        "Export",
        "SalesDB",
        "EXEC dbo.usp_ExportCustomerList_2019",
        "monthly day 1 06:00",
        False,
        "2024-06-21T06:00:00",
        "failed",
    ),
)


def generated_files() -> dict[Path, bytes]:
    """Build every generated file of the repository."""
    from estate.workbooks import workbook_files

    estate = build()
    files = golden_files(estate) | snapshot_files(estate) | usage_files()
    return files | {WORKBOOKS / name: data for name, data in workbook_files(estate).items()}


def _csv(table: Table) -> bytes:
    return csv_text(table.columns, table.rows).encode()


def golden_files(estate: Estate) -> dict[Path, bytes]:
    """Return both answers of every case."""
    files = {}
    for item in REPORTS.values():
        for case in item.cases:
            folder = GOLDEN / item.id
            files[folder / f"{case.name}.oracle.csv"] = _csv(oracle(estate, item.id, case.name))
            files[folder / f"{case.name}.report.csv"] = _csv(report(estate, item.id, case.name))
    return files


def snapshot_files(estate: Estate) -> dict[Path, bytes]:
    """Return the result of RET-003 that its users kept, with its hash."""
    path = SNAPSHOTS / "ret_003_inventory_turnover_2026Q2.csv"
    data = _csv(oracle(estate, "RET-003", "2026q2"))
    digest = f"{hashlib.sha256(data).hexdigest()}  {path.name}\n"
    return {path: data, path.with_name(f"{path.name}.sha256"): digest.encode()}


def usage_files() -> dict[Path, bytes]:
    """Return executions per object and the jobs of SQL Agent."""
    usage = [
        (
            database,
            "dbo",
            name,
            kind,
            count,
            None if days is None else AS_OF - dt.timedelta(days=days),
            user,
        )
        for database, name, kind, count, days, user in OBJECT_USAGE
    ]
    columns = ("database", "schema", "object", "type")
    jobs: tuple[str, ...] = ("job", "step", "step_name", "database", "command")
    jobs += ("schedule", "enabled", "last_run_at", "last_run_outcome")
    return {
        USAGE / "object_usage.csv": csv_text(
            (*columns, "executions_180d", "last_executed_on", "last_executed_by"), usage
        ).encode(),
        USAGE / "agent_jobs.csv": csv_text(jobs, AGENT_JOBS).encode(),
    }
