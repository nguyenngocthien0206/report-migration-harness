"""V8 in `harness verify`: when it runs, and what a semantic binding that cannot run gives.

Review fixes of `semantic-layer` (spec-guardian, 2026-12-23): V8 runs on fixtures, so a V4 or V5
failure does not stop it, while V1 to V3 do; a binding whose tool is not installed is a warning
and is left out, a broken tool is exit 3, and other errors are `V8/metric` findings that point at
the metric file.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from harness.core.semantic.run import MetricsReport
from harness.core.verify import metric as metric_step
from harness.core.verify.pipeline import _Run
from harness.core.verify.steps import StepResult
from harness.errors import BindingNotInstalledError, ConfigError, InfrastructureError

PATH = "packs/core/metrics/gross_sales_amount.yaml"
REF = "core/gross_sales_amount@1"


def bare_run(stopped: str | None) -> Any:
    run: Any = object.__new__(_Run)
    run.selected = {"V8"}
    run.results = {}
    run.stopped = stopped
    run.pending = []
    run.made = {}
    return run


@pytest.mark.parametrize("stopped", [None, "V4", "V5"])
def test_v8_runs_after_a_build_failure(stopped: str | None) -> None:
    run = bare_run(stopped)
    result = run.step("V8", lambda: StepResult("V8"))
    assert result is not None
    assert run.results["V8"].status == "pass"


@pytest.mark.parametrize("stopped", ["V1", "V2", "V3"])
def test_v8_is_skipped_after_a_static_failure(stopped: str) -> None:
    run = bare_run(stopped)
    assert run.step("V8", lambda: StepResult("V8")) is None
    assert run.results["V8"].status == "skipped"
    assert f"{stopped} failed" in " ".join(run.results["V8"].notes)


def call_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, errors: list[Exception]
) -> tuple[StepResult, list[list[str]]]:
    calls: list[list[str]] = []

    def fake(project: Any, metrics: Any, names: list[str], work: Path) -> MetricsReport:
        calls.append(list(names))
        if errors:
            raise errors.pop(0)
        return MetricsReport(tuple(names))

    monkeypatch.setattr(metric_step, "test_metrics", fake)
    step = StepResult("V8")
    project: Any = SimpleNamespace(root=tmp_path)
    config: Any = SimpleNamespace(
        bindings=SimpleNamespace(semantic=SimpleNamespace(default=["sql_views", "metricflow"]))
    )
    manifest: Any = SimpleNamespace(data={"id": "RET-001"})
    metric: Any = SimpleNamespace(ref=REF, path=PATH)
    metric_step._bindings(step, project, config, manifest, [metric])
    return step, calls


def test_a_binding_that_is_not_installed_is_a_warning_and_the_others_still_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = BindingNotInstalledError("semantic", "metricflow", "metricflow")
    step, calls = call_bindings(tmp_path, monkeypatch, [missing])
    assert calls == [["sql_views", "metricflow"], ["sql_views"]]
    assert step.status == "pass"
    assert [(f.rule, f.severity, f.location) for f in step.findings] == [
        ("V8/binding", "warning", PATH)
    ]
    assert "metricflow" in step.findings[0].message
    assert any("sql_views" in note for note in step.notes)


def test_a_broken_tool_stops_verify_with_exit_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(InfrastructureError):
        call_bindings(tmp_path, monkeypatch, [InfrastructureError("dbt crashed")])


def test_another_error_is_a_metric_finding_on_the_metric_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    step, _ = call_bindings(tmp_path, monkeypatch, [ConfigError("bad metric")])
    assert step.status == "fail"
    assert [(f.rule, f.severity, f.location) for f in step.findings] == [
        ("V8/metric", "error", PATH)
    ]


def test_no_binding_left_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SPEC 24 criterion 7 needs the bindings: V8 does not pass on warnings alone."""
    errors: list[Exception] = [
        BindingNotInstalledError("semantic", "sql_views", None),
        BindingNotInstalledError("semantic", "metricflow", "metricflow"),
    ]
    step, _ = call_bindings(tmp_path, monkeypatch, errors)
    assert step.status == "fail"
    assert [(f.rule, f.severity) for f in step.findings] == [
        ("V8/binding", "warning"),
        ("V8/binding", "warning"),
        ("V8/binding", "error"),
    ]
