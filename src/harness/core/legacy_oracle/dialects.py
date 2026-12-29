"""Legacy SQL dialects the oracle knows. Each brings its own corrections (owner, 2026-12-22).

The dialect comes from the legacy connection in `harness.yaml`. A dialect without an entry here
can still run `live` and `snapshot`, which need no translation; `emulated` refuses it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from harness.core.sql.tsql.emulation import TSQL
from harness.errors import ConfigError

# Columns of a reference engine table: name, type, nullable.
type Columns = Callable[[str, str], Sequence[tuple[str, str, bool]]]


class LegacyDialect(Protocol):
    """What the oracle needs from a legacy SQL dialect."""

    name: str

    def emulated_query(
        self,
        text: str,
        kind: str,
        parameters: Mapping[str, tuple[str, Any]],
        label: str,
        columns: Columns | None,
    ) -> str:
        """Return reference engine SQL for a definition (`view`, `procedure`, `emulation`)."""
        ...

    def transpile(self, sql: str, columns: Columns | None = None) -> str:
        """Return one legacy SELECT as reference engine SQL."""
        ...

    def emulation_problem(self, text: str) -> str | None:
        """Say why an `emulation.sql` is not exactly one SELECT, or None when it is."""
        ...

    def python_value(self, raw: Any, text: str) -> Any:
        """Return a result value as the Python value of a legacy type."""
        ...

    def parameter_value(self, value: Any, text: str, name: str) -> Any:
        """Return a case parameter as the Python value of a legacy type."""
        ...

    def engine_type(self, text: str) -> str:
        """Return the reference engine type of a legacy type."""
        ...

    def logical_type(self, text: str) -> str:
        """Return the ODCS logical type of a legacy type."""
        ...

    def is_text(self, text: str) -> bool:
        """Tell whether a legacy type holds text."""
        ...


DIALECTS: dict[str, LegacyDialect] = {TSQL.name: TSQL}


def dialect_of(name: str) -> LegacyDialect:
    """Return a dialect, or explain which ones the emulation knows."""
    found = DIALECTS.get(name)
    if found is None:
        known = ", ".join(sorted(DIALECTS))
        raise ConfigError(
            f"The legacy dialect `{name}` has no emulation (known: {known}). "
            "Use mode `live` or `snapshot`, or add its corrections to the oracle."
        )
    return found


def transpile(sql: str, dialect: str, columns: Columns | None = None) -> str:
    """Return one legacy SELECT, without variables, as reference engine SQL.

    With `columns`, what depends on a type is translated by it, such as `+` between texts.
    """
    return dialect_of(dialect).transpile(sql, columns)
