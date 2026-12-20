"""Reads legacy T-SQL: views, procedures and functions of SQL Server.

`SchemaCatalog` takes the scripted definitions and tells for every object which columns it
returns, what it reads and writes, and which procedural features it uses. What cannot be read is
reported for review, never guessed.
"""

from harness.core.sql.tsql.catalog import SchemaCatalog
from harness.core.sql.tsql.facts import NO_NAME, ModuleFacts, ResultColumn
from harness.core.sql.tsql.script import Definition, read_scripts
from harness.core.sql.tsql.statements import Statement, split_statements

__all__ = [
    "NO_NAME",
    "Definition",
    "ModuleFacts",
    "ResultColumn",
    "SchemaCatalog",
    "Statement",
    "read_scripts",
    "split_statements",
]
