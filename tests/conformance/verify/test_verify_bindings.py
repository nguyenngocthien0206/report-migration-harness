"""V5b catches two transform bindings that build different relations (SPEC 11).

Both real bindings render the same canonical SQL, so one of them is skewed in this process: the
plain SQL script of the mart deletes the rows of one region after it builds the table. Verify runs
in this process through the CLI, so the skewed binding is the one it loads.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Done, Project
from typer.testing import CliRunner
from verify_support import (
    MIGRATION,
    PRIVATE,
    copy,
    evidence,
    findings,
    mart_in,
    row_hashes,
    staging_in,
    statuses,
    steps,
    workspace,
)

from harness.bindings.transform.plain_sql import binding as plain_sql
from harness.bindings.transform.sql_text import relation
from harness.cli import app
from harness.core.transform.models import TransformJob

MART_NAME = "mart_monthly_net_revenue"


@dataclass(frozen=True, slots=True)
class Skewed:
    project: Project
    done: Done


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "verify-bindings")


@pytest.fixture(scope="module")
def skewed(pristine: Project) -> Skewed:
    project = copy(pristine, "skewed")
    original = plain_sql.full_script

    def script(job: TransformJob) -> str:
        text = original(job)
        if job.name == MART_NAME:
            target = relation(job.schema_name, job.name)
            text += f"delete from {target} where region = 'DN';\n"  # noqa: S608
        return text

    project.home.mkdir(exist_ok=True)
    with pytest.MonkeyPatch.context() as patch:
        for name in [n for n in os.environ if n.startswith(PRIVATE) or "_URL" in n]:
            patch.delenv(name)
        patch.setenv("HOME", str(project.home))
        patch.setattr(plain_sql, "full_script", script)
        patch.chdir(project.root)
        args = ["verify", MIGRATION, "--steps", "V1-V7", "--root", str(project.root), "--json"]
        result = CliRunner().invoke(app, args)
    crashed = result.exception is not None and not isinstance(result.exception, SystemExit)
    assert not crashed, f"verify raised {result.exception!r}"
    return Skewed(project, Done(result.exit_code, result.stdout, result.stderr))


def test_the_skew_really_makes_the_relations_differ(skewed: Skewed) -> None:
    """Otherwise the test below would pass for the wrong reason."""
    plain = row_hashes(skewed.project, mart_in("plain_sql"))
    dbt = row_hashes(skewed.project, mart_in("dbt"))
    assert plain is not None, skewed.done.text
    assert dbt is not None, skewed.done.text
    assert plain != dbt
    assert row_hashes(skewed.project, staging_in("plain_sql")) == row_hashes(
        skewed.project, staging_in("dbt")
    )


def test_bindings_that_differ_fail_v5b_on_the_relation_that_differs(skewed: Skewed) -> None:
    data: dict[str, Any] = evidence(skewed.project, skewed.done)
    assert skewed.done.code == 1
    assert steps(data)["V5"]["status"] == "pass"
    assert steps(data)["V5b"]["status"] == "fail"
    found = findings(data, "V5b", "V5b/equivalence")
    assert found, findings(data, "V5b")
    assert all(f["severity"] == "error" for f in found)
    assert any(MART_NAME in f["message"] or MART_NAME in f["location"] for f in found), found
    assert not [f for f in found if "stg_salesdb__sales_order" in f["message"]], found


def test_v6_and_v7_still_run_after_v5b_failed(skewed: Skewed) -> None:
    """The build exists, so the steps that read it give their feedback too."""
    data = evidence(skewed.project, skewed.done)
    assert statuses(data)["V6"] != "skipped"
    assert statuses(data)["V7"] != "skipped"
