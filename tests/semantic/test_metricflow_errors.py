"""What the `metricflow` binding raises when dbt or MetricFlow refuse the project (spec-guardian,
2026-12-23): a refused project is a failed check (exit 1), never an infrastructure error, and
MetricFlow's own exceptions never escape untyped."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from harness.errors import CheckFailedError

pytest.importorskip("metricflow")
pytest.importorskip("dbt.adapters.duckdb")

from harness.bindings.semantic.metricflow import binding


def test_a_failed_dbt_parse_is_a_failed_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, stdout="Parsing Error: bad filter\n", stderr="")

    monkeypatch.setattr(binding.subprocess, "run", refused)
    with pytest.raises(CheckFailedError, match="bad filter"):
        binding._semantic_manifest(tmp_path)


def test_a_manifest_metricflow_cannot_plan_is_a_failed_check() -> None:
    with pytest.raises(CheckFailedError, match="MetricFlow cannot plan `nope`"):
        binding._explain('{"semantic_models": [], "metrics": []}', "nope", "day")
