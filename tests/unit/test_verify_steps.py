"""`--steps` of `harness verify`: ranges and lists of step ids, in the order of SPEC 11."""

from __future__ import annotations

import pytest

from harness.core.verify.steps import parse_steps
from harness.errors import ConfigError

CANONICAL = (
    "V1",
    "V2",
    "V3",
    "V4",
    "V5",
    "V5b",
    "V6",
    "V7",
    "V8",
    "V9",
    "V10",
    "V11",
    "V12",
    "V13",
    "V14",
)


def test_a_range_follows_the_canonical_order_and_includes_v5b() -> None:
    assert parse_steps("V1-V7") == ("V1", "V2", "V3", "V4", "V5", "V5b", "V6", "V7")


def test_the_whole_range_is_every_step() -> None:
    assert parse_steps("V1-V14") == CANONICAL


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("V5-V5b", ("V5", "V5b")),
        ("V5b-V6", ("V5b", "V6")),
        ("V7-V7", ("V7",)),
        ("V9-V11", ("V9", "V10", "V11")),
    ],
)
def test_ranges_compare_steps_by_position_not_by_text(text: str, expected: tuple[str, ...]) -> None:
    """`V10` comes after `V9`, and `V5b` between `V5` and `V6`."""
    assert parse_steps(text) == expected


def test_a_list_keeps_only_the_named_steps() -> None:
    assert parse_steps("V3,V6") == ("V3", "V6")


def test_a_list_comes_back_in_canonical_order() -> None:
    assert parse_steps("V6,V3,V5b") == ("V3", "V5b", "V6")


def test_a_single_step_is_a_selection_of_its_own() -> None:
    assert parse_steps("V5b") == ("V5b",)
    assert parse_steps("V14") == ("V14",)


def test_a_step_named_twice_is_selected_once() -> None:
    assert parse_steps("V3,V3") == ("V3",)
    assert parse_steps("V6,V3,V6") == ("V3", "V6")


@pytest.mark.parametrize(
    "text",
    ["", "X1", "V0", "V15", "V5c", "V9-V2", "V6-V5b", "V1-", "-V7", "V1-X3", "V1--V3", "V3,,V6"],
)
def test_anything_else_is_a_configuration_error(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_steps(text)


def test_the_error_names_what_was_wrong() -> None:
    with pytest.raises(ConfigError) as caught:
        parse_steps("V9-V2")
    assert "V9" in str(caught.value)
    assert "V2" in str(caught.value)
