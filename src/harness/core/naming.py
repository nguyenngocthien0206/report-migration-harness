"""Names on the target side."""

from __future__ import annotations

import re


def snake(name: str) -> str:
    """Return a name in snake_case: `AmountVND` becomes `amount_vnd`."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return re.sub(r"[^a-z0-9_]+", "_", spaced.lower()).strip("_") or "name"
