"""A condition that the defaults of the parameters switch off drops no row (SPEC 25.1)."""

from __future__ import annotations

import pytest

from harness.core.sql.expressions import always_true


@pytest.mark.parametrize("condition", ["true", "true or status <> 'P'", "status <> 'P' or true"])
def test_a_condition_that_holds_for_every_row(condition: str) -> None:
    assert always_true(condition)


@pytest.mark.parametrize(
    "condition",
    [
        "false or status <> 'P'",
        "status <> 'P'",
        "true and status <> 'P'",
        "false",
        "is_deleted = is_deleted",  # unknown when the column is null, so it can drop a row
    ],
)
def test_a_condition_that_can_drop_a_row(condition: str) -> None:
    assert not always_true(condition)
