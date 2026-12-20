"""Nothing that a person wrote, approved or keeps secret may get lost or leak.

Every case was found by a review of `legacy-sql-extraction`.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from extraction_cli import (
    PLAN,
    SOURCES,
    USAGE_FILE,
    answers,
    edit_entry,
    edit_yaml,
    harness,
    inventory,
    load,
    manifests,
    migration,
    plan,
    scan,
    small_project,
    snapshot,
)

REPORT = "SalesDB.dbo.vw_Report"
HEADER = "database,schema,object,type,executions_180d,last_executed_on,last_executed_by\n"


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The small project with RET-001 for `vw_Report`. Read only."""
    root = small_project(tmp_path_factory.mktemp("made") / "project")
    scan(root)
    plan(root)
    edit_entry(root, REPORT, id="RET-001", **answers("RET-001"))
    assert len(harness(root, "inventory", "plan", "--create")["created"]) == 1
    return root


@pytest.fixture
def root(made: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(made, tmp_path / "project"))


def script(root: Path, path: str, text: str) -> None:
    file = root / SOURCES / f"{path}.sql"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"{text}\n", encoding="utf-8")


def entry(root: Path, name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(e for e in load(root / PLAN)["migrations"] if e["object"] == name)
    return found


# --- migrations that exist ------------------------------------------------------------------------


def test_a_broken_manifest_is_never_replaced(root: Path) -> None:
    manifest = migration(root, "RET-001") / "migration.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8") + "oops: [\n", encoding="utf-8")
    before = snapshot(root)
    message = harness(root, "inventory", "plan", "--create", code=1)
    assert "RET-001" in message
    assert snapshot(root) == before


def test_a_folder_without_manifest_keeps_its_id(root: Path) -> None:
    """Somebody moved the manifest away for a moment, and the bundle is still there."""
    folder = migration(root, "RET-001")
    harness(root, "extract", "RET-001")
    (folder / "migration.yaml").unlink()
    before = snapshot(folder)
    payload = harness(root, "inventory", "plan", "--create")
    assert payload["created"] == []
    assert payload["skipped"][0]["missing"] == ["id"]
    assert snapshot(folder) == before


# --- what people wrote into the plan --------------------------------------------------------------


def test_the_answers_survive_a_run_without_the_object(root: Path) -> None:
    written = {**entry(root, REPORT)}
    quiet = root / "quiet.csv"
    quiet.write_text(f"{HEADER}SalesDB,dbo,vw_Report,view,0,,\n", encoding="utf-8")
    scan(root, "--usage", str(quiet))
    assert inventory(root)[REPORT]["recommendation"] == "retire"
    parked = plan(root)["parked"]
    assert [(item["object"], item["owner"]) for item in parked] == [(REPORT, written["owner"])]
    file = root / SOURCES / "SalesDB/views/dbo.vw_Report.sql"
    text = file.read_text(encoding="utf-8")
    file.unlink()  # for example a login that lost a permission
    scan(root)
    assert plan(root)["parked"] == parked
    harness(root, "lint")
    file.write_text(text, encoding="utf-8")
    scan(root)
    assert "parked" not in plan(root)
    assert entry(root, REPORT) == written


def test_an_override_by_an_agent_in_the_file_is_refused(root: Path) -> None:
    name = "SalesDB.dbo.usp_LoadStage"

    def change(data: Any) -> None:
        data["overrides"] = [
            {"object": name, "role": "export", "by": "agent:claude", "reason": "mine"}
        ]

    edit_yaml(root / PLAN, change)
    assert "by" in harness(root, "inventory", "plan", code=2)
    assert "by" in harness(root, "inventory", "scan", "--source", "sqlserver", code=2)
    assert harness(root, "lint", code=1)["status"] == "fail"


# --- retire ---------------------------------------------------------------------------------------


def test_rows_about_one_object_are_added_up(root: Path) -> None:
    rows = "SalesDB,dbo,vw_Report,view,500,2026-06-01,ann\nSalesDB,dbo,vw_Report,view,0,,bob\n"
    (root / USAGE_FILE).write_text(HEADER + rows, encoding="utf-8")
    found = scan(root)[REPORT]
    assert (found["executions_180d"], found["last_executed_by"]) == (500, "ann")
    assert found["recommendation"] == "migrate"


@pytest.mark.parametrize(("runs", "expected"), [("500", "absorb"), ("", "absorb"), ("0", "retire")])
def test_a_helper_is_retired_only_when_nothing_ran_it(root: Path, runs: str, expected: str) -> None:
    script(
        root, "SalesDB/functions/dbo.fn_Alone",
        "CREATE FUNCTION dbo.fn_Alone (@v int) RETURNS int AS\nBEGIN\n  RETURN @v;\nEND",
    )  # fmt: skip
    with (root / USAGE_FILE).open("a", encoding="utf-8") as file:
        file.write(f"SalesDB,dbo,fn_Alone,function,{runs},,\n")
    found = scan(root)["SalesDB.dbo.fn_Alone"]
    assert (found["role"], found["recommendation"]) == ("helper", expected)


# --- files of an extract --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "file"),
    [("../../../../escaped", "_.._.._.._escaped.sql"), ("Rev/Month", "Rev_Month.sql")],
)
def test_an_object_name_is_no_path(root: Path, name: str, file: str) -> None:
    script(root, "SalesDB/views/dbo.odd", f"CREATE VIEW dbo.[{name}] AS SELECT ID FROM dbo.Raw")  # noqa: S608
    scan(root)
    plan(root)
    edit_entry(root, f"SalesDB.dbo.{name}", id="RET-002", **answers("RET-002"))
    assert harness(root, "inventory", "plan", "--create")["skipped"] is not None
    around = {path for path in root.parent.iterdir()}
    harness(root, "extract", "RET-002")
    folder = migration(root, "RET-002") / "legacy"
    assert {path.name for path in folder.iterdir()} == {"bundle.yaml", file}
    assert {path for path in root.parent.iterdir()} == around
    assert harness(root, "lint")["status"] == "pass"


def test_definitions_that_nothing_uses_now_go_away(root: Path) -> None:
    """Both objects are called `w`. A file that a person added stays."""
    script(root, "SalesDB/views/sales.w", "CREATE VIEW sales.w AS SELECT ID FROM dbo.Raw")
    script(root, "SalesDB/views/dbo.w", "CREATE VIEW dbo.w AS SELECT ID FROM sales.w")
    scan(root)
    plan(root)
    edit_entry(root, "SalesDB.dbo.w", id="RET-002", **answers("RET-002"))
    harness(root, "inventory", "plan", "--create")
    harness(root, "extract", "RET-002")
    folder = migration(root, "RET-002") / "legacy"
    (folder / "emulation.sql").write_text("SELECT 1 AS ID\n", encoding="utf-8")
    assert {path.name for path in folder.glob("*.sql")} == {
        "w.sql", "SalesDB.sales.w.sql", "emulation.sql",
    }  # fmt: skip
    script(root, "SalesDB/views/dbo.w", "CREATE VIEW dbo.w AS SELECT ID FROM dbo.Raw")
    output = harness(root, "extract", "RET-002")
    assert [file.rpartition("/")[2] for file in output["removed"]] == ["SalesDB.sales.w.sql"]
    assert not {"SalesDB.sales.w.sql"} & {f.rpartition("/")[2] for f in output["changed"]}
    assert {path.name for path in folder.glob("*.sql")} == {"w.sql", "emulation.sql"}
    assert "dbo.Raw" in (folder / "w.sql").read_text(encoding="utf-8")
    assert manifests(root)["RET-002"]["legacy"]["bundle"] == "legacy/bundle.yaml"


def test_a_file_of_a_person_stays(root: Path) -> None:
    """It holds a definition, for example of an encrypted procedure, and no bundle names it."""
    harness(root, "extract", "RET-001")
    file = migration(root, "RET-001") / "legacy" / "usp_Hidden.sql"
    text = "CREATE PROCEDURE dbo.usp_Hidden AS SELECT ID FROM dbo.Raw\n"
    file.write_text(text, encoding="utf-8")
    output = harness(root, "extract", "RET-001")
    assert file.read_text(encoding="utf-8") == text
    assert (output["changed"], output["removed"]) == ([], [])


def test_a_definition_that_the_source_lacks_stays(root: Path) -> None:
    """The harness asks for it, so a person adds it."""
    body = "CREATE PROCEDURE dbo.p AS\nEXEC dbo.usp_Missing;\nSELECT ID FROM dbo.Raw"
    script(root, "SalesDB/procedures/dbo.p", body)
    scan(root)
    plan(root)
    edit_entry(root, "SalesDB.dbo.p", id="RET-002", **answers("RET-002"))
    harness(root, "inventory", "plan", "--create")
    harness(root, "extract", "RET-002")
    file = migration(root, "RET-002") / "legacy" / "usp_Missing.sql"
    file.write_text("CREATE PROCEDURE dbo.usp_Missing AS SELECT 1\n", encoding="utf-8")
    assert harness(root, "extract", "RET-002")["removed"] == []
    assert file.is_file()


def test_triggers_and_synonyms_are_warnings(root: Path) -> None:
    """They can hide logic: a trigger changes other tables, a synonym hides the table behind it."""
    script(
        root,
        "SalesDB/views/others",
        "CREATE SYNONYM dbo.Orders FOR Other.dbo.Orders\nGO\n"
        "CREATE OR ALTER TRIGGER [dbo].[tr_Raw] ON dbo.Raw AFTER INSERT AS SELECT 1",
    )
    scan(root)
    warnings = "\n".join(load(root / "inventory" / "inventory.yaml")["warnings"])
    assert "The synonym `SalesDB.dbo.Orders` is not read." in warnings
    assert "The trigger `SalesDB.dbo.tr_Raw` is not read." in warnings


# --- addresses ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "mssql+pyodbc://sa:P@ss:w0rdHIDDEN@host:1433/master",
        "mssql+pyodbc://sa:12/ss@w0rdHIDDEN@host/master",
    ],
)
def test_a_password_that_breaks_the_address_is_not_shown(root: Path, address: str) -> None:
    arguments = ("inventory", "scan", "--source", "sqlserver", "--connection", "salesdb")
    message = harness(root, *arguments, code=2, env={"SALESDB_URL": address})
    assert "HIDDEN" not in message
    assert "host" not in message
    assert "URL encoding" in message
