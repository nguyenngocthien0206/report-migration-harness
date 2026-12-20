"""Short ways to analyze small T-SQL modules."""

from __future__ import annotations

import functools
import re
from typing import Any

from estate_table import SQL_SERVER

from harness.core.sql.tsql import Definition, SchemaCatalog, Statement, split_statements

# Two tables for most small cases. They live in the database `Db`.
A = "CREATE TABLE dbo.A (ID int NOT NULL, Val int NULL, Name varchar(20) NOT NULL);"
B = "CREATE TABLE dbo.B (ID int NOT NULL, AID int NOT NULL, Amt decimal(10,2) NULL);"

ENTRY = re.compile(r"(?P<what>.+) \(line (?P<line>\d+)\)", re.S)


@functools.cache
def estate() -> Any:
    """The catalog of the demo estate, read once."""
    files = sorted(SQL_SERVER.glob("*/*/*.sql"))
    assert len(files) == 32, "18 tables and 14 objects"
    return SchemaCatalog(
        Definition(database=file.parts[-3], text=file.read_text(encoding="utf-8")) for file in files
    )


def analyze(*definitions: str, name: str = "Db.dbo.X") -> Any:
    """Facts of one object. All definitions are in the database `Db`."""
    return SchemaCatalog(Definition("Db", text) for text in definitions).analyze(name)


def proc(body: str, *definitions: str, parameters: str = "") -> Any:
    """Facts of a procedure `dbo.X` that can use the tables A and B. The body starts at line 3."""
    return analyze(A, B, *definitions, f"CREATE PROCEDURE dbo.X {parameters}\nAS\n{body}")


def view(query: str, *definitions: str) -> Any:
    """Facts of a view `dbo.X` that can use the tables A and B."""
    return analyze(A, B, *definitions, f"CREATE VIEW dbo.X\nAS\n{query}")


def entries(values: Any) -> list[tuple[str, int]]:
    """Split the entries of a feature, `<what> (line N)`."""
    found = []
    for value in values:
        match = ENTRY.fullmatch(value)
        assert match, f"{value!r} does not read `<what> (line N)`"
        found.append((match["what"], int(match["line"])))
    return found


def kinds(sql: str) -> list[str]:
    """Kinds of the statements, in source order."""
    return [statement.kind for statement in split_statements(sql)]


def flat(statement: Statement) -> str:
    """Text of a statement on one line."""
    return " ".join(statement.text.split())


def columns_of(facts: Any, index: int = 0) -> list[tuple[str, str, bool]]:
    """Columns of one result set as tuples."""
    return [(c.name, c.type, c.nullable) for c in facts.result_sets[index].columns]
