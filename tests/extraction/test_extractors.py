"""Extractors besides `sqlserver_object`: seven stubs and `manual` (SPEC 6.5)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from estate_table import REPORT_OBJECTS
from extraction_cli import (
    EXAMPLES,
    answers,
    assert_lint_passes,
    edit_entry,
    harness,
    manifests,
    migration,
    new_project,
    plan,
    replace,
    scan,
    snapshot,
)

STUBS = ("ssrs", "crystal", "oracle_reports", "bo", "cognos", "microstrategy", "access")
HAND_MADE = EXAMPLES / "migrations" / "RET-001-monthly-net-revenue" / "legacy"


@pytest.fixture(scope="module")
def created(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo estate with RET-001 only. Read only."""
    root = new_project(tmp_path_factory.mktemp("created"))
    scan(root)
    plan(root)
    edit_entry(root, REPORT_OBJECTS["RET-001"], id="RET-001", **answers("RET-001"))
    harness(root, "inventory", "plan", "--create")
    return root


def with_tool(created: Path, target: Path, tool: str) -> Path:
    """A copy whose migration comes from another tool."""
    root = Path(shutil.copytree(created, target))
    manifest = migration(root, "RET-001") / "migration.yaml"
    replace(manifest, "tool: sqlserver_object", f"tool: {tool}")
    return root


@pytest.fixture
def manual(created: Path, tmp_path: Path) -> Path:
    """RET-001 as a `manual` migration with the bundle of the example project."""
    root = with_tool(created, tmp_path / "project", "manual")
    shutil.copytree(HAND_MADE, migration(root, "RET-001") / "legacy", dirs_exist_ok=True)
    return root


# --- stubs ----------------------------------------------------------------------------------------


def test_a_stub_says_what_is_planned(created: Path, tmp_path: Path) -> None:
    approaches = set()
    for tool in STUBS:
        root = with_tool(created, tmp_path / tool, tool)
        before = snapshot(root)
        message = harness(root, "extract", "RET-001", code=2)
        assert "not implemented" in message, tool
        assert tool in message
        assert snapshot(root) == before, "a stub writes nothing"
        approaches.add(message.replace(tool, "<tool>"))
        if tool == "ssrs":
            assert "RDL" in message, "SPEC 6.5 names the approach"
    assert len(approaches) == len(STUBS), "every tool has its own approach"


# --- manual ---------------------------------------------------------------------------------------


def test_manual_accepts_a_valid_bundle(manual: Path) -> None:
    folder = migration(manual, "RET-001") / "legacy"
    before = snapshot(folder)
    output = harness(manual, "extract", "RET-001")
    assert (output["id"], output["parse_status"]) == ("RET-001", "complete")
    assert snapshot(folder) == before, "the bundle belongs to the person who wrote it"
    assert manifests(manual)["RET-001"]["legacy"]["bundle"] == "legacy/bundle.yaml"
    assert_lint_passes(manual)
    harness(manual, "state", "set", "RET-001", "extracted", "--by", "owner@example.com")


def test_manual_needs_no_source(manual: Path) -> None:
    shutil.rmtree(manual / "inventory")
    harness(manual, "extract", "RET-001")


def test_manual_without_a_bundle(manual: Path) -> None:
    shutil.rmtree(migration(manual, "RET-001") / "legacy")
    assert "legacy/bundle.yaml" in harness(manual, "extract", "RET-001", code=(1, 2))


@pytest.mark.parametrize(
    ("file", "old", "new", "named"),
    [
        ("bundle.yaml", "parse_status: complete", "parse_status: done", "parse_status"),
        ("bundle.yaml", "role: export\n", "", "role"),
        ("bundle.yaml", "parameters: []", "parameters: [", "bundle.yaml"),
        ("vw_ExportMonthlyRevenue.sql", "<> 'C'", "= 'F'", "vw_ExportMonthlyRevenue.sql"),
    ],
)
def test_manual_refuses_a_wrong_bundle(
    manual: Path, file: str, old: str, new: str, named: str
) -> None:
    replace(migration(manual, "RET-001") / "legacy" / file, old, new)
    before = snapshot(manual)
    assert named in str(harness(manual, "extract", "RET-001", code=1))
    assert snapshot(manual) == before
