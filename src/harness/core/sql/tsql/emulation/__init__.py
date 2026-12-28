"""T-SQL (SQL Server) for the oracle: emulation on the reference engine and value types."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from harness.core.sql.tsql.emulation import values
from harness.core.sql.tsql.emulation.inference import Columns, annotate
from harness.core.sql.tsql.emulation.procedure import emulation_problem, query_of
from harness.core.sql.tsql.emulation.rewrite import expand, mark
from harness.core.sql.tsql.parser import Legacy, parse
from harness.core.sql.tsql.types import SqlType
from harness.errors import ConfigError

ENGINE = "duckdb"  # the reference engine (D-024)


class TsqlDialect:
    """SQL Server: what the oracle needs to know about its SQL and its types."""

    name = "tsql"

    def emulated_query(
        self,
        text: str,
        kind: str,
        parameters: Mapping[str, tuple[str, Any]],
        label: str,
        columns: Columns | None,
    ) -> str:
        """Return the reference engine SQL of a definition, with parameters bound.

        `parameters` maps a name without `@` to its declared type and value.
        """
        literals = {
            name.lower().lstrip("@"): values.literal(value, values.sql_type(kind_text))
            for name, (kind_text, value) in parameters.items()
        }
        return self.emulate(query_of(text, kind, literals, label), columns)

    def emulate(self, tree: exp.Expr, columns: Columns | None) -> str:
        """Return one T-SQL query as reference engine SQL, with the corrections."""
        marked = mark(tree, annotate(tree, columns))
        text = marked.sql(dialect=Legacy)
        try:
            translated = sqlglot.parse_one(text, read="tsql")
        except ParseError as error:
            raise ConfigError(f"The emulated query cannot be translated: {error}") from error
        return expand(translated).sql(dialect=ENGINE)

    def transpile(self, sql: str, columns: Columns | None = None) -> str:
        """Return one T-SQL SELECT, without variables, as reference engine SQL."""
        tree = parse(sql)
        if tree is None:
            raise ConfigError("The legacy SQL cannot be read as one statement.")
        return self.emulate(tree, columns)

    def emulation_problem(self, text: str) -> str | None:
        """Say why an `emulation.sql` is not exactly one SELECT, or None (LGC-001)."""
        return emulation_problem(text)

    def sql_type(self, text: str) -> SqlType:
        """Read a legacy type."""
        return values.sql_type(text)

    def python_value(self, raw: Any, text: str) -> Any:
        """Return a result value as the Python value of its legacy type."""
        return values.python_value(raw, values.sql_type(text))

    def parameter_value(self, value: Any, text: str, name: str) -> Any:
        """Return a case parameter as the Python value of its legacy type."""
        return values.parameter_value(value, values.sql_type(text), name)

    def engine_type(self, text: str) -> str:
        """Return the reference engine type of a legacy type."""
        return values.engine_type(values.sql_type(text))

    def logical_type(self, text: str) -> str:
        """Return the ODCS logical type of a legacy type."""
        return values.logical_type(values.sql_type(text))

    def is_text(self, text: str) -> bool:
        """Tell whether a legacy type holds text."""
        return values.sql_type(text).is_text


TSQL = TsqlDialect()
