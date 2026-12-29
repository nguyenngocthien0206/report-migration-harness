"""The sandbox of a migration on the reference engine, and comparisons of its relations."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from harness.core.reference import LOCAL, open_target, quote


def clear(root: Path, databases: Iterable[str], prefix: str) -> list[str]:
    """Drop every schema of the sandbox; never anything outside `.local/` or the prefix."""
    dropped: list[str] = []
    for database in sorted(set(databases)):
        path = (root / database).resolve()
        if not path.is_relative_to((root / LOCAL).resolve()) or not path.is_file():
            continue
        target = open_target(root, database, read_only=False)
        try:
            rows = target.query(
                "select schema_name from information_schema.schemata", max_rows=100_000
            ).rows
            for (schema,) in rows:
                if str(schema).startswith(prefix):
                    target.execute(f"drop schema {quote(str(schema))} cascade")
                    dropped.append(str(schema))
        finally:
            target.close()
    return sorted(dropped)


def differences(
    root: Path, database: str, left: str, right: str, columns: Sequence[str]
) -> tuple[int, int]:
    """Rows of `left` missing in `right` and the other way round, counting duplicates."""
    listed = ", ".join(quote(name) for name in columns)
    target = open_target(root, database)
    try:

        def missing(a: str, b: str) -> int:
            sql = (
                f"select count(*) from (select {listed} from {a} "  # noqa: S608
                f"except all select {listed} from {b})"
            )
            return int(target.query(sql, max_rows=1).rows[0][0])

        return missing(left, right), missing(right, left)
    finally:
        target.close()


def columns_of(root: Path, database: str, schema: str, name: str) -> list[str]:
    """The columns of a relation, in order; empty when it does not exist."""
    target = open_target(root, database)
    try:
        return [item.name for item in target.describe(schema, name)]
    finally:
        target.close()


# DuckDB errors that come from the statement, not from the file or the machine: the SQL or the
# data is wrong, so verify reports a finding instead of an infrastructure error (exit 3).
SQL_ERRORS = (
    "Binder Error",
    "Catalog Error",
    "Conversion Error",
    "Invalid Input Error",
    "Mismatch Type Error",
    "Not implemented Error",
    "Out of Range Error",
    "Parser Error",
)


def refused(error: Exception) -> bool:
    """Tell whether the engine refused a statement, as opposed to failing to run it."""
    text = str(error)
    return any(kind in text for kind in SQL_ERRORS)
