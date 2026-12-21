"""What both DuckDB transform bindings share: what they can build, the cast and the window.

The cast of every column and the window of an incremental run are defined here once, so the two
bindings cannot drift apart on them; the conformance suite compares what each one builds.
"""

from __future__ import annotations

from harness.core.transform.models import BUILT_PATTERNS, LATER, TransformJob, Window
from harness.interfaces import Profile

PLATFORMS = ("duckdb",)


def quote(name: str) -> str:
    """Return a name in double quotes."""
    return '"' + name.replace('"', '""') + '"'


def relation(schema: str, name: str) -> str:
    """Return `schema.name`, both quoted."""
    return f"{quote(schema)}.{quote(name)}"


def typed_select(job: TransformJob, source: str) -> str:
    """Wrap a SELECT so every column has the type of the contract, in the contract's order."""
    columns = ",\n    ".join(
        f"cast({quote(column.name)} as {column.type}) as {quote(column.name)}"
        for column in job.columns
    )
    body = "\n".join(f"    {line}" if line else line for line in source.strip().splitlines())
    return f"select\n    {columns}\nfrom (\n{body}\n) as harness_query"


def interval(window: Window) -> str:
    """Return the lookback as a DuckDB interval, or nothing."""
    if window.lookback is None:
        return ""
    return f" - interval '{window.lookback.value} {window.lookback.unit}'"


def window_start(window: Window, target: str) -> str:
    """Return the first cursor value an incremental run reads again."""
    return f"(select max({quote(window.cursor)}) from {target}){interval(window)}"


def in_window(window: Window, target: str) -> str:
    """Return the condition that keeps the rows an incremental run writes.

    An empty relation takes every row. `append` takes rows after the highest cursor, or from the
    start of the lookback on, and only those whose key the relation does not hold yet (Q-042).
    The other strategies take rows from the start of the window on.
    """
    cursor = quote(window.cursor)
    highest = f"(select max({cursor}) from {target})"
    if window.strategy != "append":
        return f"{highest} is null or {cursor} >= {window_start(window, target)}"
    after = (
        f"{cursor} >= {window_start(window, target)}"
        if window.lookback
        else f"{cursor} > {highest}"
    )
    same = " and ".join(
        f"harness_old.{quote(key)} = harness_rows.{quote(key)}" for key in window.unique_key
    )
    new = f"not exists (select 1 from {target} as harness_old where {same})"
    return f"{highest} is null or ({after} and {new})"


def common_gaps(job: TransformJob, profile: Profile) -> dict[str, str]:
    """Return what neither DuckDB binding can build yet."""
    gaps = {}
    if profile.get("name") not in PLATFORMS:
        gaps["platform"] = f"rendering for {profile.get('name')} is not written yet"
    if job.pattern not in BUILT_PATTERNS:
        gaps["pattern"] = f"`{job.pattern}` is built with `{LATER}`"
    return gaps
