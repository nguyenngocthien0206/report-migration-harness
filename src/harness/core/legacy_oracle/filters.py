"""`legacy_filter`, `postfilter` and `legacy_expr` on the oracle's rows (SPEC 5.3, 5.8, Q-075).

They are canonical SQL (SPEC 7.1) whose names are the oracle's result columns, as the bundle
writes them. They run on the reference engine after the legacy answer is collected, so they mean
the same in every mode and also apply to a procedure. Before the check, each column gets a
snake_case stand-in (`c_1`, `c_2`, ...), which the reference engine table also uses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from harness.core.project import Project
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of, render_text
from harness.core.sql.fragments import renamed as _renamed
from harness.errors import CheckFailedError, ConfigError

TABLE = "oracle"
REFERENCE = "duckdb"  # the platform of the reference engine (D-024)


@dataclass(frozen=True, slots=True)
class Shaping:
    """What shapes the rows of a case: predicates, measure expressions, parameter values."""

    predicates: tuple[tuple[str, str], ...] = ()  # (field, canonical predicate)
    expressions: Mapping[str, str] = field(default_factory=dict)  # column -> legacy_expr
    parameters: Mapping[str, tuple[str, Any]] = field(default_factory=dict)  # name -> type, value

    @property
    def is_empty(self) -> bool:
        """Tell whether the rows stay as the legacy returned them."""
        return not self.predicates and not self.expressions

    def only_predicates(self) -> Shaping:
        """Return the part that chooses rows."""
        return replace(self, expressions={})

    def only_expressions(self) -> Shaping:
        """Return the part that computes measures."""
        return replace(self, predicates=())

    def computed(self, columns: Sequence[str]) -> tuple[str, ...]:
        """Return the measures that are no oracle column: the workbook computes them (Q-123)."""
        known = {name.lower() for name in columns}
        return tuple(name for name in self.expressions if name.lower() not in known)


def stand_in(position: int) -> str:
    """Return the snake_case name of the column at a position."""
    return f"c_{position + 1}"


def shaping_sql(
    project: Project, columns: Sequence[str], logical: Sequence[str], shaping: Shaping, label: str
) -> str:
    """Return the reference engine SQL that shapes the rows, after the canonical SQL check.

    A computed measure follows the oracle's columns, in the order of the manifest.
    """
    names = {name.lower(): stand_in(index) for index, name in enumerate(columns)}
    items = []
    for index, name in enumerate([*columns, *shaping.computed(columns)]):
        expression = _expression(shaping, name)
        text = stand_in(index)
        if expression is not None:
            text = _renamed(
                expression, names, columns, label, f"parity.measures.{name}.legacy_expr"
            )
        items.append(f"{text} as {stand_in(index)}")
    predicates = [
        f"({_renamed(text, names, columns, label, where)})" for where, text in shaping.predicates
    ]
    sql = f"select {', '.join(items)} from {TABLE}"  # noqa: S608 - checked as canonical SQL below
    if predicates:
        sql += f" where {' and '.join(predicates)}"
    context = SqlContext(
        path=label,
        layer="oracle",
        aliases=frozenset({TABLE}),
        parameters=frozenset(shaping.parameters),
        functions=catalog_of(project),
        columns={stand_in(i): kind for i, kind in enumerate(logical)},
    )
    findings = check_sql(sql, context)
    if findings:
        problems = "; ".join(_named_back(f.message, columns) for f in findings)
        raise ConfigError(f"{label}: the oracle filters are no canonical SQL: {problems}")
    return render_text(project, sql, REFERENCE, {TABLE: TABLE}, None, shaping.parameters)


def unique_rows(
    columns: Sequence[str], rows: Sequence[tuple[Any, ...]], keys: Sequence[str], label: str
) -> list[tuple[Any, ...]]:
    """Keep one row per key, as `legacy.oracle.deduplicate` declares (Q-122).

    Rows of one key that differ are an error: the manifest does not say which one the report keeps.
    """
    positions = {name.lower(): index for index, name in enumerate(columns)}
    unknown = sorted(name for name in keys if name.lower() not in positions)
    if unknown:
        raise ConfigError(
            f"{label}: `{unknown[0]}` of `legacy.oracle.deduplicate` is no oracle column. "
            f"Columns: {', '.join(columns)}."
        )
    at = [positions[name.lower()] for name in keys]
    kept: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    for row in rows:
        key = tuple(row[index] for index in at)
        first = kept.setdefault(key, row)
        if first != row:
            pairs = zip(columns, first, row, strict=True)
            differs = next(name for name, one, other in pairs if one != other)
            shown = ", ".join(f"{name}={value}" for name, value in zip(keys, key, strict=True))
            raise CheckFailedError(
                f"{label}: `legacy.oracle.deduplicate` finds rows of {shown} that differ in "
                f"`{differs}`, and nothing says which one the report keeps."
            )
    return list(kept.values())


def _expression(shaping: Shaping, column: str) -> str | None:
    for name, text in shaping.expressions.items():
        if name.lower() == column.lower():
            return text
    return None


def _named_back(message: str, columns: Sequence[str]) -> str:
    """Write the oracle names again in a message of the check."""
    for index in reversed(range(len(columns))):
        message = message.replace(f"`{stand_in(index)}`", f"`{columns[index]}`")
    return message
