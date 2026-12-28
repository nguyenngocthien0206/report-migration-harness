"""Built-in rule plugins. Importing this package registers them with `@rule`."""

from __future__ import annotations

from harness.core.standards.rules import (
    contracts,
    dimensions,
    governance,
    legacy,
    masking,
    modeling,
    naming,
    pipeline,
    presentation,
    recon,
    refdata,
    sql_style,
    text_rules,
    wrapped,
)

__all__ = [
    "contracts",
    "dimensions",
    "governance",
    "legacy",
    "masking",
    "modeling",
    "naming",
    "pipeline",
    "presentation",
    "recon",
    "refdata",
    "sql_style",
    "text_rules",
    "wrapped",
]
