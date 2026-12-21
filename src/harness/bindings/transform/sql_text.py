"""SQL text that both DuckDB transform bindings write, so they cast and filter alike."""

from __future__ import annotations

from harness.core.transform.models import TransformJob, Window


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

    An empty relation takes every row. `append` takes rows after the highest cursor; the other
    strategies take rows from the start of the window on.
    """
    cursor = quote(window.cursor)
    highest = f"(select max({cursor}) from {target})"
    if window.strategy == "append":
        return f"{highest} is null or {cursor} > {highest}"
    return f"{highest} is null or {cursor} >= {window_start(window, target)}"
