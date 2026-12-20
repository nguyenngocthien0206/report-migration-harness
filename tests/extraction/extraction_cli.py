"""Small harness projects for the tests of `inventory scan`, `inventory plan` and `extract`.

Every command runs as a human, without the Git identity of the machine. Nothing here talks to a
server: the scan reads scripts and CSV files.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from estate_table import REPORT_OBJECTS, ROOT, SQL_SERVER, USAGE
from ruamel.yaml import YAML
from typer.testing import CliRunner

from harness.cli import app

EXAMPLES = ROOT / "tests" / "fixtures" / "examples"
INVENTORY = "inventory/inventory.yaml"
PLAN = "inventory/plan.yaml"
SOURCES = "inventory/sources/sqlserver"
USAGE_FILE = "inventory/usage/object_usage.csv"
HUMAN_FIELDS = ("title", "pack", "owner", "reviewers", "priority", "regulatory")
PACKS = {"RET": "retail-ecommerce", "TEL": "telco", "MKT": "marketing"}

HUMAN: dict[str, str | None] = {
    "HARNESS_AGENT": None,
    "CLAUDE_CODE_CHILD_SESSION": None,
    "AGENT_CMD": None,
    "SALESDB_URL": None,
    "BSSDB_URL": None,
    "MKTDB_URL": None,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def harness(
    root: Path, *args: str, code: int | tuple[int, ...] = 0, env: dict[str, str] | None = None
) -> Any:
    """Run a command with `--json` and return what it printed. An error gives its message."""
    result = CliRunner().invoke(
        app, [*args, "--root", str(root), "--json"], env={**HUMAN, **(env or {})}
    )
    crashed = result.exception is not None and not isinstance(result.exception, SystemExit)
    assert not crashed, f"{args} raised {result.exception!r}"
    allowed = code if isinstance(code, tuple) else (code,)
    assert result.exit_code in allowed, f"{args} gives {result.exit_code}: {result.output}"
    if result.exit_code != 0 and not result.stdout.strip():
        return result.output  # refused by the parser of the command line
    payload = json.loads(result.stdout)
    if isinstance(payload, dict) and set(payload) == {"error"}:
        return payload["error"]["message"]
    return payload


def scan(root: Path, *args: str) -> dict[str, Any]:
    """Scan the scripts and return the objects of `inventory.yaml` by name."""
    harness(root, "inventory", "scan", "--source", "sqlserver", *args)
    return inventory(root)


def inventory(root: Path) -> dict[str, Any]:
    """Objects of `inventory.yaml` by name."""
    return {entry["object"]: entry for entry in load(root / INVENTORY)["objects"]}


def plan(root: Path, *args: str) -> dict[str, Any]:
    """Run `inventory plan` and return the plan file."""
    harness(root, "inventory", "plan", *args)
    found: dict[str, Any] = load(root / PLAN)
    return found


def load(path: Path) -> Any:
    """Read a YAML file."""
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def edit_yaml(path: Path, change: Callable[[Any], None]) -> None:
    """Change a YAML file as a person would: comments and order stay."""
    yaml = YAML()
    yaml.width = 4096
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def replace(path: Path, old: str, new: str) -> None:
    """Replace a text that occurs once."""
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def snapshot(folder: Path) -> dict[str, bytes]:
    """Content of every file below a folder."""
    return {
        file.relative_to(folder).as_posix(): file.read_bytes()
        for file in sorted(folder.rglob("*"))
        if file.is_file()
    }


def amount(value: Any) -> float:
    """The complexity score, written as a number or as a block with a `score`."""
    return float(value["score"] if isinstance(value, dict) else value)


# --- projects -------------------------------------------------------------------------------------


def new_project(target: Path, estate: bool = True) -> Path:
    """A project without inventory and migrations, with the scripts of the demo estate."""
    # The waivers of the example project name contracts that are not here.
    ignore = shutil.ignore_patterns("waivers.yaml")
    for folder in ("packs", "platforms", "standards"):
        shutil.copytree(EXAMPLES / folder, target / folder, ignore=ignore)
    shutil.copy(EXAMPLES / "harness.yaml", target / "harness.yaml")
    if estate:
        shutil.copytree(SQL_SERVER, target / SOURCES)
        shutil.copytree(USAGE, target / "inventory" / "usage")
    return target


SMALL = {
    "SalesDB/tables/dbo.Raw": "CREATE TABLE dbo.Raw (ID int NOT NULL, Val int NULL, Day date NULL)",
    "SalesDB/tables/dbo.Stage": "CREATE TABLE dbo.Stage (ID int NOT NULL, Val int NULL)",
    "SalesDB/tables/dbo.Final": "CREATE TABLE dbo.Final (ID int NOT NULL, Val int NULL, Day date)",
    # Two ETL steps with a view between them, and one that changes its own table.
    "SalesDB/procedures/dbo.usp_LoadStage": (
        "CREATE PROCEDURE dbo.usp_LoadStage AS\nINSERT INTO dbo.Stage SELECT ID, Val FROM dbo.Raw"
    ),
    "SalesDB/views/dbo.vw_Stage": (
        "CREATE VIEW dbo.vw_Stage AS\nSELECT ID, Val FROM dbo.Stage WHERE Val > 0"
    ),
    "SalesDB/procedures/dbo.usp_LoadFinal": (
        "CREATE PROCEDURE dbo.usp_LoadFinal AS\n"
        "INSERT INTO dbo.Final (ID, Val) SELECT ID, Val FROM dbo.vw_Stage"
    ),
    "SalesDB/procedures/dbo.usp_FillDays": (
        "CREATE PROCEDURE dbo.usp_FillDays AS\n"
        "UPDATE f SET Day = (SELECT MAX(Day) FROM dbo.Final) FROM dbo.Final f WHERE f.Day IS NULL"
    ),
    # Two exports with the same content, one with other columns, one in another database.
    "SalesDB/views/dbo.vw_Report": (
        "CREATE VIEW dbo.vw_Report AS\nSELECT ID, Val, Day FROM dbo.Final"
    ),
    "SalesDB/views/dbo.vw_ReportCopy": (
        "CREATE VIEW dbo.vw_ReportCopy AS\nSELECT f.ID, f.Val, f.Day FROM dbo.Final AS f"
    ),
    "SalesDB/views/dbo.vw_Totals": (
        "CREATE VIEW dbo.vw_Totals AS\nSELECT ID, SUM(Val) AS Total FROM dbo.Final GROUP BY ID"
    ),
    "BssDB/views/dbo.vw_Days": (
        "CREATE VIEW dbo.vw_Days AS\nSELECT Day AS LastDay FROM SalesDB.dbo.Final"
    ),
    "SalesDB/procedures/dbo.usp_TwoResults": (
        "CREATE PROCEDURE dbo.usp_TwoResults AS\n"
        "SELECT COUNT(*) AS HowMany FROM dbo.Raw;\nSELECT MAX(Val) AS Highest FROM dbo.Raw;"
    ),
    "SalesDB/procedures/dbo.usp_Dynamic": (
        "CREATE PROCEDURE dbo.usp_Dynamic @t sysname AS\nDECLARE @s nvarchar(max);\n"
        "SET @s = N'INSERT INTO #T SELECT ID FROM ' + @t;\nCREATE TABLE #T (Found int);\n"
        "EXEC (@s);\nSELECT Found FROM #T;"
    ),
}  # fmt: skip
SMALL_USAGE = {
    "SalesDB.dbo.usp_LoadStage": 180,
    "SalesDB.dbo.usp_LoadFinal": 180,
    "SalesDB.dbo.usp_FillDays": 26,
    "SalesDB.dbo.vw_Stage": 0,
    "SalesDB.dbo.vw_Report": 10,
    "SalesDB.dbo.vw_ReportCopy": 3,
    "SalesDB.dbo.vw_Totals": 5,
    "BssDB.dbo.vw_Days": 2,
    "SalesDB.dbo.usp_TwoResults": 4,
    "SalesDB.dbo.usp_Dynamic": 1,
}
SMALL_ETL = {f"SalesDB.dbo.usp_{name}" for name in ("LoadStage", "LoadFinal", "FillDays")}


def small_project(target: Path) -> Path:
    """A project with a few invented objects that show what the demo estate does not."""
    new_project(target, estate=False)
    kinds = {}
    for path, text in SMALL.items():
        file = target / SOURCES / f"{path}.sql"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{text}\n", encoding="utf-8")
        database, folder, name = path.split("/")
        kinds[f"{database}.{name}"] = folder.removesuffix("s")
    rows = ["database,schema,object,type,executions_180d,last_executed_on,last_executed_by"]
    for name, executions in SMALL_USAGE.items():
        last = "2026-07-01,analyst" if executions else ","
        rows.append(f"{name.replace('.', ',')},{kinds[name]},{executions},{last}")
    usage = target / USAGE_FILE
    usage.parent.mkdir(parents=True)
    usage.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return target


# --- what people write into the plan --------------------------------------------------------------

TITLES = {
    "RET-001": "Monthly net revenue by region",
    "RET-002": "Best selling products",
    "RET-003": "Inventory turnover by store",
    "TEL-001": "ARPU by month",
    "TEL-002": "Monthly churn",
    "TEL-003": "Recharges by channel",
    "MKT-001": "Campaign spend and revenue",
    "MKT-002": "Conversions by channel",
}
PRIORITIES = {"RET-001": "high", "TEL-002": "critical", "MKT-002": "low"}


def answers(report: str) -> dict[str, Any]:
    """The human fields of one report."""
    return {
        "title": TITLES[report],
        "pack": PACKS[report[:3]],
        "owner": f"{report[:3].lower()}-owner@example.com",
        "reviewers": ["platform-owner@example.com"],
        "priority": PRIORITIES.get(report, "medium"),
        "regulatory": report == "TEL-002",
    }


def complete(root: Path, ids: bool = True) -> None:
    """Fill the plan of the demo estate, with the ids of SPEC 15.5 or without any."""
    reports = {name: report for report, name in REPORT_OBJECTS.items()}

    def change(data: Any) -> None:
        for entry in data["migrations"]:
            report = reports[entry["object"]]
            entry.update(answers(report))
            if ids:
                entry["id"] = report

    edit_yaml(root / PLAN, change)


def edit_entry(root: Path, name: str, dataset: int = 0, **changes: Any) -> None:
    """Change fields of one entry of the plan."""

    def change(data: Any) -> None:
        found = [e for e in data["migrations"] if (e["object"], e["dataset"]) == (name, dataset)]
        assert len(found) == 1, f"{name} has {len(found)} entries"
        found[0].update(changes)

    edit_yaml(root / PLAN, change)


def scaffolded(target: Path) -> Path:
    """The demo project with its eight migrations in state `inventoried`."""
    root = new_project(target)
    scan(root)
    plan(root)
    complete(root)
    payload = harness(root, "inventory", "plan", "--create")
    assert payload["skipped"] == []
    return root


def migration(root: Path, report: str) -> Path:
    """Folder of a migration."""
    found = sorted((root / "migrations").glob(f"{report}-*"))
    assert len(found) == 1, f"expected one folder for {report}, found {found}"
    assert re.fullmatch(rf"{report}-[a-z0-9]+(-[a-z0-9]+)*", found[0].name), found[0].name
    return found[0]


def manifests(root: Path) -> dict[str, Any]:
    """Every manifest by id."""
    files = sorted((root / "migrations").glob("*/migration.yaml"))
    found = {manifest["id"]: manifest for manifest in map(load, files)}
    assert len(found) == len(files), "two migrations have the same id"
    return found


def assert_lint_passes(root: Path) -> None:
    """The whole project passes `harness lint`."""
    payload = harness(root, "lint")
    assert (payload["status"], payload["findings"]) == ("pass", [])
