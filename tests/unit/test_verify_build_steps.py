"""V5 and V5b from what a binding built, without building anything (spec-guardian, 2026-12-22).

A transform that was not built fails V5, whatever the reason; a migration without transforms
fails V5 too; with one full transform binding V5b passes with a warning, so that G3 sees it.
"""

from __future__ import annotations

from pathlib import Path

from harness.core.project import Project
from harness.core.transform.run import TypeProblem
from harness.core.verify.build import Built, build_step, equivalence_step

MART = "tr.mart.retail.monthly_net_revenue"
STAGING = "tr.staging.sales.stg_salesdb__sales_order"


def built(root: Path, **fields: object) -> Built:
    done = Built("plain_sql", root / "build" / "verify" / "RET-001" / "plain_sql")
    done.jobs = {MART: object(), STAGING: object()}  # type: ignore[dict-item]
    for name, value in fields.items():
        setattr(done, name, value)
    return done


def test_a_complete_build_passes_v5(project: Path) -> None:
    step = build_step(Project.load(project), built(project, built=[STAGING, MART]))
    assert step.status == "pass"
    assert step.findings == []


def test_a_transform_left_out_for_its_columns_fails_v5_and_points_to_v6(project: Path) -> None:
    done = built(
        project,
        built=[STAGING],
        left_out={MART: "its SELECT does not give the contract's columns (V6)"},
        problems={MART: [TypeProblem("order_count", "the SQL gives no column `order_count`.")]},
    )
    step = build_step(Project.load(project), done)
    assert step.status == "fail"
    (finding,) = step.findings
    assert finding.rule == "V5/build"
    assert MART in finding.message
    assert "V6" in finding.hint
    assert finding.location.endswith("mart_monthly_net_revenue.sql")


def test_sql_the_engine_refuses_fails_v5_with_its_message(project: Path) -> None:
    error = 'connection `duckdb`: Binder Error: column "region_codex" not found'
    done = built(
        project,
        built=[STAGING],
        left_out={MART: "the engine refuses its SELECT"},
        errors={MART: error},
    )
    (finding,) = build_step(Project.load(project), done).findings
    assert finding.severity == "error"
    assert "region_codex" in finding.message
    assert "column names" in finding.hint


def test_a_transform_left_out_because_it_reads_one_fails_v5(project: Path) -> None:
    done = built(project, left_out={MART: f"it reads `{STAGING}`, which was not built"})
    assert build_step(Project.load(project), done).status == "fail"


def test_a_migration_without_transforms_fails_v5(project: Path) -> None:
    done = Built("plain_sql", project / "build")
    step = build_step(Project.load(project), done)
    assert step.status == "fail"
    assert "no transform" in step.findings[0].message


def test_one_full_binding_is_a_warning_in_v5b(project: Path) -> None:
    step = equivalence_step(Project.load(project), built(project, built=[STAGING, MART]), None)
    assert step.status == "pass"
    (finding,) = step.findings
    assert (finding.rule, finding.severity) == ("V5b/bindings", "warning")


def test_v5b_flags_what_only_the_second_binding_built(project: Path) -> None:
    # Nothing that both built, so no relation is read: only the lists are compared.
    first = built(project, built=[], left_out={MART: "the engine refuses its SELECT"})
    second = built(project, built=[MART])
    second.binding = "dbt"
    step = equivalence_step(Project.load(project), first, second)
    rules = [(f.rule, f.severity) for f in step.findings if MART in f.message]
    assert ("V5b/equivalence", "error") in rules
