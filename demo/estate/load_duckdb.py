"""Loads the legacy databases into DuckDB, the reference engine."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path

import duckdb

from estate.data import Estate
from estate.ddl import DATABASES, TableDefinition, tables
from estate.files import LOCAL, csv_text, write_text
from harness.errors import InfrastructureError

FOLDER = LOCAL / "legacy"


def database_file(root: Path, database: str) -> Path:
    """Return the DuckDB file of a legacy database."""
    return root / FOLDER / f"{database.lower()}.duckdb"


def csv_file(root: Path, database: str, table: str) -> Path:
    """Return the CSV file that both engines load."""
    return root / FOLDER / "load" / database / f"{table}.csv"


def planned_files(root: Path) -> list[Path]:
    """Return every file that `load` writes."""
    found = [database_file(root, database) for database in DATABASES]
    found += [path.with_name(f"{path.name}.wal") for path in found]
    for database in DATABASES:
        found += [csv_file(root, database, table.name) for table in tables(root, database)]
    return found


def write_csv(root: Path, estate: Estate) -> None:
    """Write the rows of every table, in the column order of its definition."""
    for database in DATABASES:
        for table in tables(root, database):
            rows = estate.rows(database, table.name)
            text = csv_text(table.columns, ([row[name] for name in table.columns] for row in rows))
            write_text(csv_file(root, database, table.name), text)


def load(root: Path) -> None:
    """Create the three databases from the CSV files."""
    for database in DATABASES:
        path = database_file(root, database)
        path.unlink(missing_ok=True)
        with duckdb.connect(str(path)) as connection:
            connection.execute("create schema dbo")
            for table in tables(root, database):
                _load_table(connection, table, csv_file(root, database, table.name))


def _load_table(
    connection: duckdb.DuckDBPyConnection, table: TableDefinition, source: Path
) -> None:
    connection.execute(table.duckdb)
    name = str(source).replace("'", "''")
    connection.execute(f"copy dbo.{table.name} from '{name}' (format csv, header, nullstr '')")


@contextmanager
def changed(root: Path, changes: Mapping[str, list[str]]) -> Iterator[None]:
    """Run statements in each database, and commit them only when the body succeeds."""
    with ExitStack() as stack:
        connections = []
        try:
            for database, statements in changes.items():
                path = database_file(root, database)
                if not path.exists():
                    raise InfrastructureError(f"{path} is missing. Run `harness demo setup`.")
                connection = stack.enter_context(duckdb.connect(str(path)))
                connections.append(connection)
                connection.execute("begin")
                for statement in statements:
                    connection.execute(statement)
        except duckdb.Error as error:
            raise InfrastructureError(f"DuckDB cannot change {database}: {error}") from error
        yield
        for connection in connections:
            connection.execute("commit")
