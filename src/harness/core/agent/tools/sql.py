"""Canonical SQL: check it, and see how a platform would run it."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.sql import check_file, render_file
from harness.core.sql.check import SqlContext
from harness.core.sql.check import check_sql as check_text
from harness.core.sql.files import catalog_of, context_of
from harness.errors import ConfigError


@tool()
def check_sql(
    call: Call,
    sql: str | None = None,
    path: str | None = None,
    inputs: list[str] | None = None,
) -> dict[str, Any]:
    """Check canonical SQL against the function catalog (NEU-002), before you verify.

    Give the `path` of a transform's SQL file; add `sql` to try another text in its place. For a
    text without a file, give `sql` and the aliases it reads as `inputs`.
    """
    if path is not None and sql is None:
        findings = check_file(call.project, path)
    elif path is not None and sql is not None:
        findings = check_text(sql, context_of(call.project, path))
    elif sql is not None:
        context = SqlContext(
            path="sql",
            layer="mart",
            aliases=frozenset(inputs or ()),
            parameters=frozenset(),
            functions=catalog_of(call.project),
        )
        findings = check_text(sql, context)
    else:
        raise ConfigError("Give the `path` of a SQL file, or a text in `sql`.")
    return {
        "status": "fail" if findings else "pass",
        "findings": [asdict(item) for item in findings],
    }


@tool()
def render_sql(call: Call, path: str, platform: str) -> dict[str, Any]:
    """Show the SQL that one platform would run for a transform. For reading only.

    You never write platform SQL: change the canonical file, and the harness renders it again.
    """
    return {
        "path": path,
        "platform": platform,
        "sql": render_file(call.project, path, platform),
    }
