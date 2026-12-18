"""The canonical function catalog (SPEC 7.1, 7.2, D-038, D-047). Needs no engine.

Solved when (canonical-sql): the catalog behind `uv run pytest tests/conformance/sql` holds every
function SPEC 7.1 names, with well-formed vectors, and the example excerpt is a true excerpt.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from sql_catalog import (
    CATALOG,
    EXCERPT,
    KINDS,
    PLATFORMS,
    REFERENCE,
    ROOT,
    catalog,
    functions,
    kind_of,
    raw_functions,
    read_yaml,
    typed_problem,
)

from harness.core.sql import SqlContext, check_sql, vector_sql

# Named in SPEC 7.1 (functions bullet and fixed semantics).
SPEC_FUNCTIONS = (
    "coalesce", "round", "round_half_even", "abs", "date_trunc", "date_trunc_week",
    "week_of_year", "format_year_month", "date_add", "date_diff", "to_local", "to_utc",
    "trim", "lower", "upper", "concat", "nullif", "greatest", "least", "safe_divide",
)  # fmt: skip
# From the approved plan: the example staging SQL and the aggregates and windows marts need.
AGGREGATES = ("sum", "count", "min", "max", "avg")
WINDOWS = ("row_number", "rank", "dense_rank", "lag", "lead")
# Non-deterministic (SPEC 7.1) or vendor-specific: never in the catalog.
FORBIDDEN = (
    "now", "current_date", "current_timestamp", "getdate", "random", "rand", "ifnull", "nvl",
    "isnull", "iif", "dateadd", "datediff", "date_format", "strftime", "to_char", "format",
    "convert_timezone", "from_utc_timestamp",
)  # fmt: skip


def section_7_1() -> str:
    text = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    start = text.index("### 7.1 Definition")
    return text[start : text.index("### 7.2", start)]


def test_catalog_exists_and_is_valid() -> None:
    assert CATALOG.is_file(), "platforms/_canonical/functions.yaml is missing"
    names = [function.name for function in catalog().functions]
    assert len(names) == len(set(names)), "a function is listed twice"
    assert len(raw_functions()) == len(names)


@pytest.mark.parametrize("name", SPEC_FUNCTIONS)
def test_every_function_named_in_spec_7_1_is_in_the_catalog(name: str) -> None:
    assert name in functions()


def test_the_list_above_covers_every_call_written_in_spec_7_1() -> None:
    # Calls such as `date_trunc_week(x, 'sunday')` and the plain names of the functions bullet.
    section = section_7_1()
    # `number(p,s)` is a type name of CAST, not a function.
    called = set(re.findall(r"`([a-z_]+)\(", section)) - {"number"}
    bullet = next(line for line in section.splitlines() if "**Functions:**" in line)
    named = set(re.findall(r"`([a-z_]+)`", bullet.split("(e.g.", 1)[1]))
    named |= set(re.findall(r"`(round_half_even|week_of_year)`", section))
    assert called | named <= set(SPEC_FUNCTIONS)
    assert called, "SPEC 7.1 changed its wording; update this test"


@pytest.mark.parametrize("name", AGGREGATES)
def test_aggregates_are_in_the_catalog_with_their_kind(name: str) -> None:
    raw = {entry["name"]: entry for entry in raw_functions()}
    assert name in raw
    assert kind_of(raw[name]) == "aggregate"


@pytest.mark.parametrize("name", WINDOWS)
def test_window_functions_are_in_the_catalog_with_their_kind(name: str) -> None:
    raw = {entry["name"]: entry for entry in raw_functions()}
    assert name in raw
    assert kind_of(raw[name]) == "window"


def test_surrogate_key_of_the_example_is_in_the_catalog() -> None:
    assert "surrogate_key" in functions()


@pytest.mark.parametrize("name", FORBIDDEN)
def test_no_vendor_or_non_deterministic_function_in_the_catalog(name: str) -> None:
    assert name not in functions()


def test_kinds_are_known() -> None:
    catalog()
    unknown = {entry["name"]: kind_of(entry) for entry in raw_functions()}
    assert {name: kind for name, kind in unknown.items() if kind not in KINDS} == {}


def test_unsupported_on_names_real_platforms_and_never_the_reference() -> None:
    for function in catalog().functions:
        assert set(function.unsupported_on) <= set(PLATFORMS), function.name
        # The reference engine runs every vector (SPEC 7.3).
        assert REFERENCE not in function.unsupported_on, function.name


def walk_values(raw: dict[str, Any]) -> list[Any]:
    values: list[Any] = []
    for vector in raw.get("vectors") or []:
        for item in [*vector["in"], vector["out"]]:
            values.extend(item if isinstance(item, list) else [item])
    return values


def test_typed_vector_values_are_well_formed() -> None:
    catalog()
    problems = [
        f"{entry['name']}: {problem}"
        for entry in raw_functions()
        for value in walk_values(entry)
        if (problem := typed_problem(value))
    ]
    assert problems == []


def test_aggregate_and_window_vectors_have_their_shape() -> None:
    catalog()
    for entry in raw_functions():
        kind = kind_of(entry)
        for index, vector in enumerate(entry.get("vectors") or []):
            where = f"{entry['name']}.vectors[{index}]"
            if kind == "scalar":
                assert not any(isinstance(item, list) for item in vector["in"]), where
                continue
            assert vector["in"] and isinstance(vector["in"][0], list), f"{where}: in[0] is x"
            assert not any(isinstance(item, list) for item in vector["in"][1:]), where
            if kind == "window":
                assert isinstance(vector["out"], list), f"{where}: out lists the results"
                assert len(vector["out"]) == len(vector["in"][0]), f"{where}: one out per row"
            else:
                assert not isinstance(vector["out"], list), where


def test_rounding_has_vectors_that_tell_the_modes_apart() -> None:
    # D-038: half away from zero; a half-even vector set that would also pass is no proof.
    by_name = {entry["name"]: entry for entry in raw_functions()}
    halves = [v for v in by_name["round"]["vectors"] if v["in"][0] in ({"number": "2.5"}, 2.5)]
    negatives = [v for v in by_name["round"]["vectors"] if v["in"][0] in ({"number": "-2.5"}, -2.5)]
    assert halves and negatives, "round needs vectors for 2.5 and -2.5 (D-038)"
    assert by_name["round_half_even"]["vectors"], "round_half_even needs vectors"


def test_time_zone_functions_have_vectors_in_both_directions() -> None:
    by_name = functions()
    for name in ("to_local", "to_utc"):
        assert any(None not in v.in_ for v in by_name[name].vectors), name
        assert any(v.out is None for v in by_name[name].vectors), f"{name}: null in, null out"


def test_example_excerpt_equals_the_repository_catalog() -> None:
    # docs/examples shows an excerpt: each function in it is exactly the catalog entry.
    excerpt = read_yaml(EXCERPT)["functions"]
    repository = {entry["name"]: entry for entry in raw_functions()}
    assert excerpt, "the excerpt has no function"
    for entry in excerpt:
        assert entry["name"] in repository, entry["name"]
        assert entry == repository[entry["name"]], entry["name"]


def test_every_vector_query_is_canonical_sql() -> None:
    # The suite runs what vector_sql writes; it must itself pass NEU-002.
    by_name = functions()
    problems = []
    for name, function in sorted(by_name.items()):
        for index, vector in enumerate(function.vectors):
            context = SqlContext(
                path=f"{name}.vectors[{index}]",
                layer="mart",
                aliases=frozenset(),
                parameters=frozenset(),
                functions=by_name,
                enabled=(REFERENCE,),
                business_timezone=None,
            )
            problems.extend(check_sql(vector_sql(function, vector), context))
    assert problems == []
