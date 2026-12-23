"""`:unknown_member` is a reserved parameter with the value of the spec's field (SPEC 32 rule 3)."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from harness.core.config import load_config
from harness.core.project import Project
from harness.core.sql.files import check_file
from harness.core.transform.job import compile_job
from harness.errors import CheckFailedError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance" / "transform"))

from pattern_fixtures import every_pattern_file
from transform_fixtures import column, contract, dump

ROOT = Path(__file__).resolve().parents[2]
NAME = "tr.intermediate.sales.member_facts"
SQL = "transforms/intermediate/sales/member_facts.sql"


def project_with(tmp_path: Path, kind: str = "integer", **fields: Any) -> Project:
    """A project with one fact that falls back to `:unknown_member`."""
    root = tmp_path / "project"
    for name in ("catalog", "governance", "packs", "platforms", "standards", "transforms"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copy(ROOT / "harness.yaml", root / "harness.yaml")
    spec = {
        "id": NAME,
        "layer": "intermediate",
        "pattern": "fact_transaction",
        "keys": ["member"],
        "description": "Synthetic fact of a unit test.",
        "output": {"contract": "in.sales.member_facts", "name": "int_member_facts"},
        "inputs": {"events": "land.sales.pattern_event", "members": "land.sales.pattern_member"},
        "sql": "member_facts.sql",
        "materialization": "table",
        "grain": ["event_id"],
        "owner": "retail-owner@example.com",
        **fields,
    }
    source = "m.member_key" if kind == "integer" else "m.member_code"
    files: Mapping[str, str] = every_pattern_file() | {
        "transforms/intermediate/sales/member_facts.transform.yaml": dump(spec),
        SQL: f"select e.event_id, coalesce({source}, :unknown_member) as member\n"
        "from events as e\nleft join members as m on m.member_code = e.member_code\n",
        "catalog/contracts/input/in.sales.member_facts.odcs.yaml": contract(
            "in.sales.member_facts",
            "int_member_facts",
            "in",
            NAME,
            [column("event_id", "integer", primaryKey=True), column("member", kind)],
            "Synthetic facts.",
        ),
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Project.load(root)


def compiled(project: Project) -> str:
    sql: str = compile_job(project, load_config(project.root, {}), NAME).sql
    return sql


@pytest.mark.parametrize(
    ("kind", "value", "literal"),
    [("integer", -1, "-1"), ("integer", 0, "0"), ("string", "it's unknown", "'it''s unknown'")],
)
def test_the_field_gives_its_value_without_a_parameter(
    tmp_path: Path, kind: str, value: object, literal: str
) -> None:
    project = project_with(tmp_path, kind, unknown_member=value)
    assert check_file(project, SQL) == []
    sql = compiled(project)
    assert literal in sql
    assert ":unknown_member" not in sql and "$unknown_member" not in sql


def test_using_it_without_the_field_is_a_finding(tmp_path: Path) -> None:
    project = project_with(tmp_path)
    (found,) = check_file(project, SQL)
    assert (found.rule, found.severity, found.location) == ("NEU-002", "error", f"{SQL}:1")
    assert "unknown_member" in found.message and "unknown_member" in found.hint
    with pytest.raises(CheckFailedError, match="NEU-002"):
        compiled(project)


@pytest.mark.parametrize("field", [{}, {"unknown_member": -1}], ids=["alone", "with_the_field"])
def test_declaring_it_as_a_parameter_is_a_finding(tmp_path: Path, field: dict[str, Any]) -> None:
    """Two places could give two values."""
    project = project_with(
        tmp_path, parameters={"unknown_member": {"type": "integer", "default": -9}}, **field
    )
    found = check_file(project, SQL)
    assert any(f.rule == "NEU-002" and "reserved" in f.message for f in found), found
    with pytest.raises(CheckFailedError, match="NEU-002"):
        compiled(project)
