"""V11 `over_budget`: the only decision of the step that does not depend on the machine."""

from __future__ import annotations

import pytest

from harness.core.verify.performance import over_budget


@pytest.mark.parametrize(
    ("seconds", "allowed", "over"),
    [
        (4.999, 5, False),
        (5.0, 5, False),  # a budget of 5 seconds allows 5 seconds
        (5.001, 5, True),
        (0.0, 0.5, False),
        (0.51, 0.5, True),
        (3600.0, 5, True),
    ],
)
def test_over_budget(seconds: float, allowed: float, over: bool) -> None:
    assert over_budget(seconds, allowed) is over
