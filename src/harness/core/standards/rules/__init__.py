"""Built-in rule plugins. Importing this package registers them with `@rule`."""

from __future__ import annotations

from harness.core.standards.rules import (
    contracts,
    governance,
    legacy,
    modeling,
    naming,
    pipeline,
    presentation,
    sql_style,
    text_rules,
    wrapped,
)

__all__ = [
    "contracts",
    "governance",
    "legacy",
    "modeling",
    "naming",
    "pipeline",
    "presentation",
    "sql_style",
    "text_rules",
    "wrapped",
]
