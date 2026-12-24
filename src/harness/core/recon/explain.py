"""Says in words why a comparison failed or could not run."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from harness.core.artifacts.operations import BridgeItem
from harness.core.recon.model import Line

VALUE_ERRORS = re.compile(r"(Conversion|Out of Range|Invalid Input|Constraint) Error")


def told(error: Exception) -> str:
    """Return what the engine says, without the values of the data that it repeats."""
    first = str(error).splitlines()[0]
    if kind := VALUE_ERRORS.search(first):
        return f"{kind[0]}, about a value of the data that is not shown"
    return re.sub(r"'[^']*'", "'...'", first)


def explained(line: Line, bridge: Sequence[BridgeItem], missing: str | None) -> Line:
    """Say in words why a line failed."""
    if line.passed or line.detail:
        return line
    wrong = [item.name for item in line.bridge if not item.passed]
    if wrong:
        expected = next(item.expected for item in bridge if item.name == wrong[0])
        detail = f"The bridge item `{wrong[0]}` was expected to be one that {expected} the total."
    elif missing:
        detail = f"The partition is missing on the {missing} side."
    elif line.left is None or line.right is None:
        side = "left" if line.left is None else "right"
        detail = f"The {side} side has rows, but no value: every one is null."
    else:
        detail = "The bridge does not explain the difference." if bridge else "The totals differ."
    return replace(line, detail=detail)
