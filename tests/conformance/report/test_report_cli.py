"""`harness report render` and `harness report test` on a project copy (SPEC 40, 11).

Every command is a process of its own. Exit codes: 0 pass, 1 check failed, 2 config or usage,
3 infrastructure.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any

import pytest
from office_support import grids, rows_of
from report_support import (
    DATABASE,
    EVERY_BLOCK,
    Spec,
    block,
    full_bindings,
    project_copy,
    rendering_bindings,
    tree,
)

type Run = Callable[..., CompletedProcess[str]]


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("report-cli") / "project")


def report(run_tool: Run, root: Path, *args: str, env: dict[str, str] | None = None) -> Any:
    """Run `harness report ... --json`; return the exit code and the document."""
    done = run_tool("harness", "report", *args, "--root", str(root), "--json", cwd=root, env=env)
    assert "Traceback" not in done.stderr + done.stdout, done.stderr
    return done.returncode, json.loads(done.stdout)


def file_of(data: Any, root: Path, name: str) -> Path:
    """The path of one rendered file, as the command printed it."""
    (found,) = [path for path in data["files"] if path.endswith(name)]
    return root / str(found)


def test_render_writes_and_names_the_files_of_a_binding(run_tool: Run, project: Path) -> None:
    code, data = report(run_tool, project, "render", EVERY_BLOCK, "--binding", "excel")
    assert (code, data["report"]) == (0, EVERY_BLOCK)
    for language in ("vi", "en"):
        path = file_of(data, project, f"every_block.{language}.xlsx")
        assert path.is_file()
        assert path.is_relative_to(project / "build"), "bindings write to build/ (AGENTS.md)"


def test_render_without_a_binding_uses_those_of_the_project(run_tool: Run, project: Path) -> None:
    """`bindings.report` of `harness.yaml`: `excel` and `evidence`, and `lightdash` renders."""
    code, data = report(run_tool, project, "render", EVERY_BLOCK)
    assert code == 0, data
    for binding in rendering_bindings():
        assert [path for path in data["files"] if f"/{binding}/" in path], binding


def test_render_with_other_parameters_shows_other_numbers(
    run_tool: Run, project: Path, tmp_path: Path
) -> None:
    args = ["--param", "until=2026-03-31", "--param", "min_quantity=4"]
    code, data = report(
        run_tool,
        project,
        *("render", EVERY_BLOCK, "--binding", "excel", *args, "--out", str(tmp_path / "out")),
    )
    assert code == 0, data
    path = file_of(data, project, "every_block.en.xlsx")
    assert path.is_relative_to(tmp_path / "out")
    (row,) = rows_of(grids(path)["Overview"], "Đà Nẵng")
    assert 512800000.12 in row and -250.25 not in row


def test_render_is_the_same_in_every_process(run_tool: Run, project: Path, tmp_path: Path) -> None:
    """Another hash seed, time zone and language of the machine change no byte."""
    trees = []
    for number, env in enumerate(
        (
            {"PYTHONHASHSEED": "1", "TZ": "UTC", "LC_ALL": "C.UTF-8"},
            {"PYTHONHASHSEED": "2", "TZ": "Asia/Ho_Chi_Minh", "LC_ALL": "C"},
        )
    ):
        out = tmp_path / str(number)
        args = ("render", EVERY_BLOCK, "--binding", "excel", "--out", str(out))
        code, data = report(run_tool, project, *args, env=env)
        assert code == 0, data
        trees.append(tree(out))
    assert trees[0] and trees[0] == trees[1]


@pytest.mark.parametrize("binding", full_bindings())
def test_test_passes_for_a_right_binding(binding: str, run_tool: Run, project: Path) -> None:
    code, data = report(run_tool, project, "test", EVERY_BLOCK, "--binding", binding)
    assert (code, data["ok"]) == (0, True), data


def test_what_a_rendering_tool_cannot_show_is_a_note(run_tool: Run, project: Path) -> None:
    """`unsupported.yaml` names the block with the reason; the command says so and passes."""
    code, data = report(run_tool, project, "test", EVERY_BLOCK, "--binding", "lightdash")
    (item,) = data["reports"]
    assert (code, item["ok"], item["problems"]) == (0, True, [])
    assert len(item["notes"]) == 2, "one per language"
    assert all("details/shops" in text for text in item["notes"])


def test_test_all_covers_every_report_of_the_project(run_tool: Run, project: Path) -> None:
    code, data = report(run_tool, project, "test", "--all", "--binding", "excel")
    assert code == 0, data
    assert {item["report"] for item in data["reports"]} == {
        EVERY_BLOCK,
        "rpt.retail.monthly_net_revenue",
    }


def test_a_report_that_cannot_be_computed_fails_and_the_others_are_still_tested(
    run_tool: Run, tmp_path: Path
) -> None:
    """Two rows share a cell that shows one value: a check failed, so exit 1."""

    def wrong(spec: Spec) -> None:
        block(spec, "details/line")["aggregation"] = "none"

    root = project_copy(tmp_path / "project", wrong)
    code, data = report(run_tool, root, "test", "--all", "--binding", "excel")
    assert (code, data["ok"]) == (1, False)
    by_id = {item["report"]: item for item in data["reports"]}
    assert "details/line" in " ".join(by_id[EVERY_BLOCK]["problems"])
    assert by_id["rpt.retail.monthly_net_revenue"]["ok"] is True


def test_a_report_that_does_not_compile_does_not_hide_the_others(
    run_tool: Run, tmp_path: Path
) -> None:
    """A misspelled field in one spec: `test --all` names it and still tests the other report."""
    root = project_copy(
        tmp_path / "project", lambda spec: block(spec, "details/line").update(y="tax")
    )
    code, data = report(run_tool, root, "test", "--all", "--binding", "excel")
    assert code in (1, 2)
    assert "tax" in json.dumps(data, ensure_ascii=False)
    assert "reports" in data, data
    assert {item["report"]: item["ok"] for item in data["reports"]} == {
        EVERY_BLOCK: False,
        "rpt.retail.monthly_net_revenue": True,
    }


USAGE = {
    "an unknown report": ("render", "rpt.retail.nothing"),
    "an unknown binding": ("render", EVERY_BLOCK, "--binding", "powerpoint"),
    "a planned binding": ("render", EVERY_BLOCK, "--binding", "superset"),
    "an unknown parameter": ("render", EVERY_BLOCK, "--param", "month=1"),
    "a parameter without a value": ("render", EVERY_BLOCK, "--param", "until"),
    "a parameter of another type": ("render", EVERY_BLOCK, "--param", "until=soon"),
    "an unknown environment": ("render", EVERY_BLOCK, "--env", "staging"),
    "no report to test": ("test",),
    "a report and all of them": ("test", EVERY_BLOCK, "--all"),
}


@pytest.mark.parametrize("name", sorted(USAGE))
def test_wrong_usage_exits_2(name: str, run_tool: Run, project: Path) -> None:
    code, data = report(run_tool, project, *USAGE[name])
    assert code == 2, data


def test_a_value_that_the_report_does_not_offer_exits_1(run_tool: Run, project: Path) -> None:
    args = ("render", EVERY_BLOCK, "--binding", "excel", "--param", "until=2026-02-27")
    code, data = report(run_tool, project, *args)
    assert code == 1, data
    assert "2026-02-28" in json.dumps(data)


@pytest.mark.parametrize("command", [("render", EVERY_BLOCK), ("test", EVERY_BLOCK)])
def test_marts_that_were_never_built_exit_3(
    command: tuple[str, ...], run_tool: Run, tmp_path: Path
) -> None:
    root = project_copy(tmp_path / "project")
    (root / DATABASE).unlink()
    code, data = report(run_tool, root, *command, "--binding", "excel")
    assert code == 3, data
