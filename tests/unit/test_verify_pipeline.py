"""The order of verify's steps when a step that runs for another one fails (spec-guardian).

A landing that runs without V4 selected and fails must fail the first selected step that needs
it, without a crash, and the run must still leave its evidence. Infrastructure errors of the
engine stay infrastructure errors; only a statement the engine refuses becomes a finding.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harness.core.verify import pipeline
from harness.core.verify.landing import Landed
from harness.core.verify.sandbox import refused
from harness.core.verify.steps import StepResult
from harness.errors import InfrastructureError
from harness.interfaces import Finding

LANDING = Finding(
    rule="V4/landing",
    severity="error",
    message="ing.salesdb.sales_order with `sql_copy`: synthetic failure",
    hint="Run `harness ingest run`.",
    location="ingestion/salesdb/sales_order.ingest.yaml",
)


def failing_ingest(*_: Any, **__: Any) -> tuple[StepResult, Landed]:
    step = StepResult("V4")
    step.add(LANDING)
    return step, Landed()


@pytest.mark.parametrize("steps", [("V5", "V6"), ("V5",), ("V5", "V5b", "V6", "V7")])
def test_a_hidden_landing_failure_fails_v5_without_a_crash(
    project: Path, monkeypatch: pytest.MonkeyPatch, steps: tuple[str, ...]
) -> None:
    monkeypatch.setattr(pipeline, "ingest", failing_ingest)
    monkeypatch.setattr(pipeline, "clear", lambda *_: None)
    outcome = pipeline.run_verify(project, "RET-001", steps=steps, environ={})
    shown = {step["id"]: step for step in outcome.evidence["steps"]}
    assert outcome.evidence["status"] == "fail"
    assert shown["V5"]["status"] == "fail"
    assert [f["rule"] for f in shown["V5"]["findings"]] == ["V4/landing"]
    for later in steps[1:]:
        assert shown[later]["status"] == "skipped", later
    assert (project / outcome.path).is_file()


@pytest.mark.parametrize(
    "message",
    [
        'Binder Error: Referenced column "region_codex" not found',
        "Conversion Error: Could not convert string 'HN' to INT32",
        "Catalog Error: Table with name nowhere does not exist!",
        'Parser Error: syntax error at or near "form"',
    ],
)
def test_a_statement_the_engine_refuses_is_a_finding(message: str) -> None:
    assert refused(InfrastructureError(f"connection `duckdb`: {message}"))


@pytest.mark.parametrize(
    "message",
    [
        'IO Error: Could not set lock on file ".local/target.duckdb"',
        "Connection `duckdb`: its DuckDB file does not exist.",
        "Out of Memory Error: failed to allocate",
    ],
)
def test_the_engine_failing_to_run_stays_an_infrastructure_error(message: str) -> None:
    assert not refused(InfrastructureError(message))
