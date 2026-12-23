"""Transforms that must be refused, with every full transform binding (SPEC 5.6, 7, 31, 32).

Each scenario breaks one thing in a copy of the project. Checks of the core hold for every binding,
so every scenario runs with each of them. Exit 1 is a failed contract check, exit 2 a spec or usage
error.

`history_without_open_versions` replaces a scenario of `transforms` which pinned that patterns of
`modeling-patterns` were refused. Since that problem they are built; what is still refused of them
is in `test_pattern_negative.py`.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from transform_fixtures import (
    APPEND,
    CYCLE_A,
    CYCLE_B,
    MERGE,
    OVERWRITE,
    SCD2,
    STAGING,
    TABLE,
    add_cycle,
    add_scd2,
)
from transform_support import (
    build,
    edit_transform,
    failed,
    full_bindings,
    read,
    relation,
    schemas,
    sql_file,
    workspace,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}


@dataclass(frozen=True, slots=True)
class Scenario:
    """How to break a copy, what to build, and how it must fail."""

    change: Callable[[Project], None]
    ids: tuple[str, ...]
    code: int
    words: tuple[str, ...]
    env: str | None = None
    built: str | None = None  # a transform that must not exist after the run


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a refused build did. Read inside the job, so that its copy can go at once."""

    done: Done
    schemas_before: set[str]
    schemas_after: set[str]
    left_behind: str | None  # the relation that must not exist, when it does


def replace_sql(name: str, old: str, new: str) -> Callable[[Project], None]:
    def change(project: Project) -> None:
        path = sql_file(project, name)
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{old!r} in {path}"
        path.write_text(text.replace(old, new), encoding="utf-8")

    return change


def edit(name: str, change: Callable[[Any], None]) -> Callable[[Project], None]:
    return lambda project: edit_transform(project, name, change)


def nothing(project: Project) -> None:
    """Leave the project as it is."""


def drop_optional(data: Any) -> None:
    data["physical"].pop("optional")


def drop_default(data: Any) -> None:
    data["parameters"]["min_amount"].pop("default")


def keys_not_required(data: Any) -> None:
    data["keys"] = ["order_id", "ordered_on"]


def key_without_the_period(data: Any) -> None:
    data["incremental"]["unique_key"] = ["region"]


def snapshot_appended(data: Any) -> None:
    data["incremental"]["strategy"] = "append"
    data["incremental"]["unique_key"] = ["order_date", "region"]


def monthly_period(data: Any) -> None:
    data["snapshot_period"] = "month"


def no_unique_key(data: Any) -> None:
    data["incremental"]["unique_key"] = []


def other_unique_key(data: Any) -> None:
    data["incremental"]["unique_key"] = ["order_status"]


def cursor_not_in_output(data: Any) -> None:
    data["incremental"]["cursor"]["column"] = "modified_at"


def string_cursor(data: Any) -> None:
    data["incremental"]["cursor"]["column"] = "region_code"


SCENARIOS: dict[str, Scenario] = {
    "select_misses_a_contract_column": Scenario(
        replace_sql(TABLE, "order_id, region_code, gross_amount", "order_id, gross_amount"),
        (TABLE,),
        1,
        ("region_code",),
    ),
    "varchar_for_an_integer_is_refused_not_cast": Scenario(
        replace_sql(TABLE, "select order_id,", "select cast(order_id as string) as order_id,"),
        (TABLE,),
        1,
        ("order_id",),
        built=TABLE,
    ),
    "grain_has_duplicates": Scenario(
        replace_sql(
            TABLE,
            "where gross_amount >= :min_amount\n",
            "where gross_amount >= :min_amount\nunion all\n"
            "select order_id, region_code, gross_amount from orders\n"
            "where gross_amount >= :min_amount\n",
        ),
        (TABLE,),
        1,
        ("grain",),
    ),
    "required_column_holds_null": Scenario(
        replace_sql(TABLE, "region_code,", "nullif(region_code, 'HN') as region_code,"),
        (TABLE,),
        1,
        ("region_code",),
    ),
    "dependency_cycle": Scenario(add_cycle, (), 2, (CYCLE_A, CYCLE_B)),
    "dependency_cycle_by_id": Scenario(add_cycle, (CYCLE_A,), 2, (CYCLE_A, CYCLE_B)),
    "history_without_open_versions": Scenario(
        add_scd2, (SCD2,), 2, ("valid_to", "not required"), built=SCD2
    ),
    "env_uat": Scenario(nothing, (), 2, ("uat",), env="uat", built=STAGING),
    "env_prod": Scenario(nothing, (), 2, ("prod",), env="prod", built=STAGING),
    "unknown_env": Scenario(nothing, (), 2, ("qa",), env="qa", built=STAGING),
    "unknown_transform": Scenario(nothing, ("tr.mart.sales.nothing_here",), 2, ("nothing_here",)),
    "parameter_without_default": Scenario(
        edit(TABLE, drop_default), (TABLE,), 2, ("min_amount",), built=TABLE
    ),
    "append_without_unique_key": Scenario(
        edit(APPEND, no_unique_key), (APPEND,), 2, ("unique_key",), built=APPEND
    ),
    "function_outside_the_canonical_catalog": Scenario(
        replace_sql(TABLE, "region_code,", "isnull(region_code, 'x') as region_code,"),
        (TABLE,),
        1,
        ("isnull",),
        built=TABLE,
    ),
    "fact_keys_name_no_required_output_column": Scenario(
        edit(APPEND, keys_not_required), (APPEND,), 2, ("ordered_on",), built=APPEND
    ),
    "snapshot_is_not_replaced_by_period": Scenario(
        edit(OVERWRITE, key_without_the_period), (OVERWRITE,), 2, ("order_date",), built=OVERWRITE
    ),
    "snapshot_cannot_be_appended": Scenario(
        edit(OVERWRITE, snapshot_appended), (OVERWRITE,), 2, ("append",), built=OVERWRITE
    ),
    "snapshot_period_values_are_not_period_starts": Scenario(
        edit(OVERWRITE, monthly_period), (OVERWRITE,), 1, ("first day",)
    ),
    "merge_without_unique_key": Scenario(
        edit(MERGE, no_unique_key), (MERGE,), 2, ("unique_key",), built=MERGE
    ),
    "merge_key_is_not_the_grain": Scenario(
        edit(MERGE, other_unique_key), (MERGE,), 2, ("unique_key",), built=MERGE
    ),
    "cursor_is_not_an_output_column": Scenario(
        edit(APPEND, cursor_not_in_output), (APPEND,), 2, ("modified_at",), built=APPEND
    ),
    "cursor_is_not_a_date_or_timestamp": Scenario(
        edit(APPEND, string_cursor), (APPEND,), 2, ("region_code",), built=APPEND
    ),
    "required_physical_item_unsupported": Scenario(
        edit(OVERWRITE, drop_optional), (OVERWRITE,), 2, ("partition_by",), built=OVERWRITE
    ),
}
CASES = [
    pytest.param(
        binding,
        name,
        marks=pytest.mark.skipif(not INSTALLED[binding], reason=f"{binding} is not installed"),
        id=f"{binding}-{name}",
    )
    for binding in BINDINGS
    for name in SCENARIOS
]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "transform-negative")


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Results[tuple[str, str], Outcome]:
    def run(binding: str, name: str) -> Outcome:
        scenario = SCENARIOS[name]
        project = pristine.copy(pristine.root.with_name(f"{name}-{binding}"))
        scenario.change(project)
        before = schemas(project)
        done = build(project, *scenario.ids, binding=binding, env=scenario.env)
        left = None
        if scenario.built is not None:
            where = relation(project, scenario.built, binding)
            left = where if read(project, where) is not None else None
        outcome = Outcome(done, before, schemas(project), left)
        shutil.rmtree(project.root, ignore_errors=True)
        shutil.rmtree(project.home, ignore_errors=True)
        return outcome

    jobs = {
        (b, n): (lambda b=b, n=n: run(b, n)) for b in BINDINGS if INSTALLED[b] for n in SCENARIOS
    }
    return parallel(jobs, workers=8)


@pytest.mark.parametrize(("binding", "name"), CASES)
def test_the_build_is_refused(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    scenario = SCENARIOS[name]
    outcome = outcomes[binding, name]
    failed(outcome.done, scenario.code, *scenario.words)
    if scenario.code == 1:  # a report that did not pass, or an error document
        data = outcome.done.data
        assert data.get("passed") is False or "error" in data, data
    assert outcome.left_behind is None, f"{outcome.left_behind} was built anyway"


@pytest.mark.parametrize(
    "binding",
    [
        pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
        for b in BINDINGS
    ],
)
def test_an_environment_other_than_dev_writes_nothing(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    for name in ("env_uat", "env_prod", "unknown_env"):
        outcome = outcomes[binding, name]
        assert outcome.schemas_after == outcome.schemas_before, f"{name} changed the target"


def test_an_unknown_binding_is_a_usage_error(pristine: Project, tmp_path: Path) -> None:
    project = pristine.copy(tmp_path / "project")
    failed(build(project, binding="no_such_binding"), 2, "no_such_binding")
