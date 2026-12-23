"""`harness metrics test` (Solved when 1, SPEC 24 criterion 7), on copies of the example project.

Exit codes: 0 every fixture passes and the bindings agree; 1 a fixture fails or two bindings
disagree; 2 usage and configuration, a binding that is unknown, not built or not installed
included (BindingNotInstalledError is a ConfigError, the convention of the repository).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from semantic_support import (
    DEFAULT_BINDINGS,
    EXAMPLE_CASES,
    METRICFLOW,
    PACK,
    SQL_VIEWS,
    Done,
    example_copy,
    harness,
    hidden_module,
    replace_in,
)

NET = "retail-ecommerce/net_revenue@1"
ORDERS = "retail-ecommerce/orders_count@1"
ROUNDING = f"{PACK}/metrics/fixtures/net_revenue/rounding_after_sum.yaml"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return example_copy(tmp_path / "project")


def cases_of(done: Done) -> set[tuple[str, str, str]]:
    return {(c["metric"], c["case"], c["binding"]) for c in done.data["cases"]}


def wanted(
    bindings: list[str], refs: tuple[str, ...] = tuple(EXAMPLE_CASES)
) -> set[tuple[str, ...]]:
    return {(ref, case, b) for ref in refs for case in EXAMPLE_CASES[ref] for b in bindings}


def assert_green(done: Done, bindings: list[str]) -> None:
    assert done.code == 0, done.text
    data = done.data
    assert data["passed"] is True
    assert data["bindings"] == bindings
    assert data["disagreements"] == []
    assert [c for c in data["cases"] if not c["passed"] or c["problems"]] == []


# --- green ----------------------------------------------------------------------------------------


def test_all_example_metrics_pass_through_sql_views(root: Path) -> None:
    done = harness(root, "metrics", "test", "--all", "--binding", SQL_VIEWS)
    assert_green(done, [SQL_VIEWS])
    assert cases_of(done) == wanted([SQL_VIEWS])


def test_all_example_metrics_pass_through_metricflow(root: Path) -> None:
    done = harness(root, "metrics", "test", "--all", "--binding", METRICFLOW)
    assert_green(done, [METRICFLOW])
    assert cases_of(done) == wanted([METRICFLOW])


def test_the_default_bindings_are_both_full_bindings_and_they_agree(root: Path) -> None:
    """Solved when: `metrics test --all` is green through both bindings."""
    done = harness(root, "metrics", "test", "--all")
    assert_green(done, DEFAULT_BINDINGS)
    assert cases_of(done) == wanted(DEFAULT_BINDINGS)


def test_named_bindings_run_in_the_order_given(root: Path) -> None:
    done = harness(
        root, "metrics", "test", "--all", "--binding", METRICFLOW, "--binding", SQL_VIEWS
    )
    assert_green(done, [METRICFLOW, SQL_VIEWS])


def test_named_metrics_run_only_their_own_fixtures(root: Path) -> None:
    done = harness(root, "metrics", "test", "retail-ecommerce/net_revenue", "--binding", SQL_VIEWS)
    assert_green(done, [SQL_VIEWS])
    assert cases_of(done) == wanted([SQL_VIEWS], (NET,))


def test_a_reference_with_its_major_version_is_accepted(root: Path) -> None:
    done = harness(root, "metrics", "test", NET, ORDERS, "--binding", SQL_VIEWS)
    assert_green(done, [SQL_VIEWS])
    assert cases_of(done) == wanted([SQL_VIEWS])


def test_text_output_lists_each_case_and_a_summary(root: Path) -> None:
    done = harness(root, "metrics", "test", "--all", "--binding", SQL_VIEWS, json_output=False)
    assert done.code == 0, done.text
    lines = done.out.splitlines()
    for ref, cases in EXAMPLE_CASES.items():
        for case in cases:
            assert f"ok {ref} {case} ({SQL_VIEWS})" in lines, done.out
    assert lines[-1] == f"6/6 cases passed with {SQL_VIEWS}."


def test_metrics_test_writes_only_below_build(root: Path) -> None:
    before = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    harness(root, "metrics", "test", "--all", "--binding", SQL_VIEWS)
    after = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert {name for name in after - before if not name.startswith("build/")} == set()


# --- exit 1: a fixture fails ----------------------------------------------------------------------


@pytest.mark.parametrize("binding", [SQL_VIEWS, METRICFLOW])
def test_a_wrong_expected_value_fails_with_exit_1_naming_row_and_values(
    root: Path, binding: str
) -> None:
    replace_in(root / ROUNDING, "net_revenue: 277}", "net_revenue: 278}")
    done = harness(root, "metrics", "test", NET, "--binding", binding)
    assert done.code == 1, done.text
    data = done.data
    assert data["passed"] is False
    (failed,) = [c for c in data["cases"] if not c["passed"]]
    assert (failed["metric"], failed["case"], failed["binding"]) == (
        NET,
        "rounding_after_sum",
        binding,
    )
    text = " ".join(failed["problems"])
    assert "2026-02-01" in text
    assert "277" in text
    assert "278" in text
    others = [c for c in data["cases"] if c["case"] != "rounding_after_sum"]
    assert others and all(c["passed"] for c in others)


def test_a_failed_case_is_marked_in_text_output_with_exit_1(root: Path) -> None:
    replace_in(root / ROUNDING, "net_revenue: 277}", "net_revenue: 278}")
    done = harness(root, "metrics", "test", NET, "--binding", SQL_VIEWS, json_output=False)
    assert done.code == 1, done.text
    assert f"FAILED {NET} rounding_after_sum ({SQL_VIEWS})" in done.out
    assert f"ok {NET} basic ({SQL_VIEWS})" in done.out
    assert f"2/3 cases passed with {SQL_VIEWS}." in done.out


def test_a_missing_expected_row_fails(root: Path) -> None:
    path = root / f"{PACK}/metrics/fixtures/orders_count/basic.yaml"
    replace_in(path, 'expected:\n  - {order_date: "2026-02-01", orders_count: 2}', "expected: []")
    done = harness(root, "metrics", "test", ORDERS, "--binding", SQL_VIEWS)
    assert done.code == 1, done.text
    (failed,) = [c for c in done.data["cases"] if not c["passed"]]
    assert failed["case"] == "basic"


# --- exit 2: usage and configuration --------------------------------------------------------------


def refused(done: Done) -> str:
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    message: str = done.data["error"]["message"]
    assert message
    return message


def test_refs_and_all_together_are_refused(root: Path) -> None:
    refused(harness(root, "metrics", "test", NET, "--all", "--binding", SQL_VIEWS))


def test_neither_refs_nor_all_is_refused(root: Path) -> None:
    refused(harness(root, "metrics", "test", "--binding", SQL_VIEWS))


def test_an_unknown_metric_is_refused_and_the_known_ones_are_listed(root: Path) -> None:
    message = refused(
        harness(root, "metrics", "test", "retail-ecommerce/nope", "--binding", SQL_VIEWS)
    )
    assert "retail-ecommerce/nope" in message
    assert "retail-ecommerce/net_revenue" in message


def test_a_bad_reference_is_refused(root: Path) -> None:
    refused(harness(root, "metrics", "test", "net_revenue", "--binding", SQL_VIEWS))


def test_another_major_version_is_refused(root: Path) -> None:
    refused(
        harness(root, "metrics", "test", "retail-ecommerce/net_revenue@2", "--binding", SQL_VIEWS)
    )


def test_an_unknown_binding_is_refused(root: Path) -> None:
    message = refused(harness(root, "metrics", "test", "--all", "--binding", "nope"))
    assert "nope" in message


def test_a_stub_binding_is_refused(root: Path) -> None:
    message = refused(harness(root, "metrics", "test", "--all", "--binding", "cube"))
    assert "cube" in message


def test_a_binding_that_is_not_installed_is_refused_and_names_its_extra(
    root: Path, tmp_path: Path
) -> None:
    env = hidden_module(tmp_path / "hide", "metricflow")
    message = refused(harness(root, "metrics", "test", "--all", "--binding", METRICFLOW, env=env))
    assert "uv sync --extra metricflow" in message


def test_a_refused_run_writes_nothing(root: Path) -> None:
    refused(harness(root, "metrics", "test", "retail-ecommerce/nope", "--binding", SQL_VIEWS))
    assert not (root / "build").exists()
