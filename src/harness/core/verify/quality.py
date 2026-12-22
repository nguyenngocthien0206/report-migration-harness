"""ODCS quality rules measured on a built relation (V7, SPEC 11; semantics in docs/REFERENCES.md).

How ODCS leaves the counting open is decided in Q-056 (SQL placeholders), Q-057 (Between bounds)
and Q-058 (what the metrics count). The SQL is written for the reference engine, DuckDB.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from harness.errors import ConfigError

type Query = Callable[[str], list[tuple[Any, ...]]]

METRICS = ("nullValues", "missingValues", "invalidValues", "duplicateValues", "rowCount")
OPERATORS = (
    "mustBe",
    "mustNotBe",
    "mustBeGreaterThan",
    "mustBeGreaterOrEqualTo",
    "mustBeLessThan",
    "mustBeLessOrEqualTo",
    "mustBeBetween",
    "mustNotBeBetween",
)
# Q-056: the placeholders of the official sources, per level.
TABLE_TOKENS = ("${table}", "{table}", "{object}")
COLUMN_TOKENS = ("${column}", "{column}", "{property}")
# A name in braces, outside string literals: `'^[A-Z]{2}$'` and struct literals are SQL, not tokens.
PLACEHOLDER = re.compile(r"\$?\{[A-Za-z_][A-Za-z0-9_]*\}")
LITERAL = re.compile(r"'(?:[^']|'')*'")


@dataclass(frozen=True, slots=True)
class QualityResult:
    """The measured value of one rule, and whether it meets its operator."""

    passed: bool
    value: float | int
    detail: str = ""


def check_rule(
    query: Query, rule: Mapping[str, Any], table: str, column: str | None
) -> QualityResult:
    """Measure one `library` or `sql` rule on `table` (quoted), for a column or the object."""
    kind = rule.get("type") or ("library" if "metric" in rule or "rule" in rule else None)
    if kind == "library":
        value = _library(query, rule, table, column)
    elif kind == "sql":
        value = _number(_first(query(substitute(str(rule.get("query", "")), table, column))))
    else:
        raise ConfigError(f"Quality rule `{rule.get('id')}` of type `{kind}` is not measured here.")
    passed, wanted = compare(rule, value)
    unit = " percent" if rule.get("unit") == "percent" else ""
    detail = "" if passed else f"measured {_shown(value)}{unit}, expected {wanted}"
    return QualityResult(passed, value, detail)


def substitute(text: str, table: str, column: str | None) -> str:
    """Replace the placeholders of a SQL rule; any other placeholder is an error (Q-056)."""
    for token in TABLE_TOKENS:
        text = text.replace(token, table)
    if column is not None:
        for token in COLUMN_TOKENS:
            text = text.replace(token, _quote(column))
    if left := PLACEHOLDER.search(LITERAL.sub("''", text)):
        where = "on an object" if column is None else "here"
        raise ConfigError(
            f"`{left.group(0)}` is no placeholder a SQL quality rule may use {where}. "
            f"Use {', '.join(TABLE_TOKENS)}"
            + (f", or {', '.join(COLUMN_TOKENS)} on a property." if column is None else ".")
        )
    return text


def compare(rule: Mapping[str, Any], value: float | int) -> tuple[bool, str]:
    """Apply the operators of a rule; return whether all hold and what they ask for."""
    found = [name for name in OPERATORS if name in rule]
    if not found:
        raise ConfigError(f"Quality rule `{rule.get('id')}` has no operator such as `mustBe`.")
    checks = [_holds(name, rule[name], value, rule) for name in found]
    wanted = " and ".join(f"{name} {rule[name]}" for name in found)
    return all(checks), wanted


def _holds(name: str, bound: Any, value: float | int, rule: Mapping[str, Any]) -> bool:
    if name in ("mustBeBetween", "mustNotBeBetween"):
        if not isinstance(bound, list) or len(bound) != 2:
            raise ConfigError(f"`{name}` of `{rule.get('id')}` needs two numbers, smallest first.")
        low, high = (_number(item) for item in bound)
        inside = low < value < high  # Q-057: exclusive, as the ODCS docs describe it
        return inside if name == "mustBeBetween" else not inside
    limit = _number(bound)
    return {
        "mustBe": value == limit,
        "mustNotBe": value != limit,
        "mustBeGreaterThan": value > limit,
        "mustBeGreaterOrEqualTo": value >= limit,
        "mustBeLessThan": value < limit,
        "mustBeLessOrEqualTo": value <= limit,
    }[name]


def _library(query: Query, rule: Mapping[str, Any], table: str, column: str | None) -> float | int:
    metric = rule.get("metric") or rule.get("rule")
    arguments = rule.get("arguments") or {}
    if metric not in METRICS:
        raise ConfigError(f"`{metric}` of `{rule.get('id')}` is no ODCS library metric.")
    if metric == "rowCount":
        return _count(query, f"select count(*) from {table}")  # noqa: S608
    if metric == "duplicateValues" and column is None:
        names = arguments.get("properties")
        if not isinstance(names, list) or not names:
            raise ConfigError(f"`{rule.get('id')}` on an object names `arguments.properties`.")
        count = _duplicates(query, table, [str(name) for name in names])
    elif column is None:
        raise ConfigError(f"`{metric}` of `{rule.get('id')}` belongs on a property.")
    elif metric == "duplicateValues":
        count = _duplicates(query, table, [column])
    else:
        condition = _condition(str(metric), arguments, _quote(column), rule)
        count = _count(query, f"select count(*) from {table} where {condition}")  # noqa: S608
    if rule.get("unit", "rows") != "percent":
        return count
    total = _count(query, f"select count(*) from {table}")  # noqa: S608
    return 100 * count / total if total else 0  # Q-058: percent of the rows of the object


def _condition(metric: str, arguments: Mapping[str, Any], column: str, rule: Any) -> str:
    """The rows a property metric counts (Q-058)."""
    if metric == "nullValues":
        return f"{column} is null"
    if metric == "missingValues":
        values = arguments.get("missingValues")
        if not isinstance(values, list):
            raise ConfigError(f"`{rule.get('id')}` lists `arguments.missingValues`.")
        known = [value for value in values if value is not None]
        parts = [f"{column} in ({_literals(known)})"] if known else []
        if None in values:
            parts.append(f"{column} is null")
        return " or ".join(parts) or "false"
    valid, pattern = arguments.get("validValues"), arguments.get("pattern")
    if valid is None and pattern is None:
        raise ConfigError(f"`{rule.get('id')}` needs `arguments.validValues` or `pattern`.")
    failing = []
    if isinstance(valid, list):
        failing.append(f"{column} not in ({_literals(valid)})" if valid else "true")
    if pattern is not None:
        failing.append(f"not regexp_full_match(cast({column} as varchar), {_literal(pattern)})")
    return f"{column} is not null and ({' or '.join(failing)})"


def _duplicates(query: Query, table: str, names: Sequence[str]) -> int:
    """Rows whose value, or key, occurs more than once; a null in any key part skips the row."""
    keys = ", ".join(_quote(name) for name in names)
    where = " where " + " and ".join(f"{_quote(name)} is not null" for name in names)
    groups = f"select count(*) as n from {table}{where} group by {keys} having count(*) > 1"  # noqa: S608
    return _count(query, f"select coalesce(sum(n), 0) from ({groups})")  # noqa: S608


def _count(query: Query, sql: str) -> int:
    return int(_number(_first(query(sql))))


def _first(rows: list[tuple[Any, ...]]) -> Any:
    if not rows or not rows[0]:
        raise ConfigError("A quality query returned no value; it must return one number.")
    return rows[0][0]


def _number(value: Any) -> float | int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float):
        return value
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise ConfigError(f"A quality rule compares {value!r}, which is no number.") from error


def _shown(value: float | int) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.4g}"


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _literals(values: Sequence[Any]) -> str:
    return ", ".join(_literal(value) for value in values)
