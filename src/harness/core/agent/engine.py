"""Runs one checked query for an agent: limits, JSON values, and errors without data."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from harness.core.artifacts.config import AgentLimits
from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import QueryResult

DEFAULTS = AgentLimits(max_rows=1000, timeout_seconds=60, max_iterations=5, budget_minutes=45)
# Errors about names and syntax quote only what the query says. All others can quote a value.
SAFE = re.compile(r"(?:Binder|Catalog|Parser|Syntax) Error: .*", re.DOTALL)
KIND = re.compile(r"[A-Z][A-Za-z ]*? Error\b")
TOLD = re.compile(
    r"\b((?:Conversion|Invalid Input|Out of Range|Mismatch Type|Constraint|Invalid Type|Cast)"
    r" (?:Error|Exception)): .*",
    re.DOTALL,
)
# SQL Server quotes the value inside the sentence.
QUOTED = re.compile(
    r"(Conversion failed when converting the \w+ value |Truncated value: )'.*?'(?=[ .]|$)",
    re.DOTALL,
)
DUPLICATE = re.compile(r"(The duplicate key value is )\(.*?\)(?=\.|$)", re.DOTALL)
HIDDEN = r"\1: a value does not fit the query. Its text is left out."


def rows_allowed(asked: int | None, limits: AgentLimits) -> int:
    """Return how many rows a call gets: what it asks for, never more than the limit."""
    if asked is None:
        return limits.max_rows
    if isinstance(asked, bool) or not isinstance(asked, int) or asked <= 0:
        raise ConfigError(f"`max_rows` must be a number from 1 to {limits.max_rows}.")
    return min(asked, limits.max_rows)


def run(
    connector: Any,
    sql: str,
    params: Mapping[str, Any] | None,
    *,
    max_rows: int,
    limits: AgentLimits,
) -> QueryResult:
    """Run a query. What the engine says about it never holds a value or the rewritten SQL."""
    try:
        result: QueryResult = connector.query(
            sql, params, max_rows=max_rows, timeout_seconds=limits.timeout_seconds
        )
    except InfrastructureError as error:
        text = str(error)
        if "INTERRUPT" in text or "timeout" in text.lower():
            raise CheckFailedError(
                f"The query was stopped after {limits.timeout_seconds} seconds "
                "(`agent.limits.timeout_seconds`). Ask for less."
            ) from None
        raise CheckFailedError(_told(text)) from None
    return result


def _told(text: str) -> str:
    found = SAFE.search(text)
    if found is not None:
        # The engine quotes the query behind `LINE`: that is the rewritten one.
        said = re.split(r"\s*(?:LINE \d+:|Candidate bindings:)", found[0])[0]
        return f"The query does not fit the tables: {said.strip()}"
    kind = KIND.search(text)
    return (
        f"The engine could not run the query{f' ({kind[0].strip()})' if kind else ''}. "
        "Its message is not shown, because it can hold a value."
    )


def without_values(value: Any) -> Any:
    """Cut engine messages that can quote a value of a row out of a result, at any depth."""
    if isinstance(value, str):
        value = DUPLICATE.sub(r"\1(***)", QUOTED.sub(r"\1'***'", value))
        return TOLD.sub(HIDDEN, value)
    if isinstance(value, dict):
        return {key: without_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [without_values(item) for item in value]
    return value


def plain(value: Any) -> Any:
    """Return a value as JSON holds it. Decimals and dates are texts, so nothing is rounded."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, bytes | bytearray):
        return value.hex()
    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [plain(item) for item in value]
    return str(value)
