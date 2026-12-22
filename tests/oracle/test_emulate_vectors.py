# ruff: noqa: S608 (the vectors are SQL text built from constants)
"""T-SQL corrections of the emulated oracle, executed on the reference engine (SPEC 6.6).

`transpile(sql, dialect)` turns one legacy SELECT (parameters already bound as literals) into
DuckDB SQL. Each vector runs the result on an in-memory DuckDB and checks the value that SQL
Server gives. A transpile that only parses would not do: `CONVERT(char(7), d, 120)` must give
`2026-01`, `7 / 2` must give 3, and a decimal division must keep the scale of SQL Server.

Sources of the expected values (Microsoft Learn):
- [ms-cast] https://learn.microsoft.com/en-us/sql/t-sql/functions/cast-and-convert-transact-sql
- [ms-eomonth] https://learn.microsoft.com/en-us/sql/t-sql/functions/eomonth-transact-sql
- [ms-dateadd] https://learn.microsoft.com/en-us/sql/t-sql/functions/dateadd-transact-sql
- [ms-datediff] https://learn.microsoft.com/en-us/sql/t-sql/functions/datediff-transact-sql
- [ms-isnull] https://learn.microsoft.com/en-us/sql/t-sql/functions/isnull-transact-sql
- [ms-from] https://learn.microsoft.com/en-us/sql/t-sql/queries/from-transact-sql (APPLY)
- [ms-top] https://learn.microsoft.com/en-us/sql/t-sql/queries/top-transact-sql
- [ms-hints] https://learn.microsoft.com/en-us/sql/t-sql/queries/hints-transact-sql-table
- [ms-divide] https://learn.microsoft.com/en-us/sql/t-sql/language-elements/divide-transact-sql
- [ms-precision] https://learn.microsoft.com/en-us/sql/t-sql/data-types/precision-scale-and-length-transact-sql
- [ms-concat] https://learn.microsoft.com/en-us/sql/t-sql/language-elements/string-concatenation-transact-sql
- [ms-datefromparts] https://learn.microsoft.com/en-us/sql/t-sql/functions/datefromparts-transact-sql
- [ms-avg] https://learn.microsoft.com/en-us/sql/t-sql/functions/avg-transact-sql
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import duckdb
import pytest

from harness.errors import ConfigError

D = "(SELECT CAST('2026-01-15 10:20:30' AS datetime) AS d) AS t"

# name, T-SQL, rows that SQL Server returns
VECTORS: list[tuple[str, str, list[tuple[Any, ...]]]] = [
    # [ms-cast]: style 120 is `yyyy-mm-dd hh:mi:ss`; char(7) keeps the first 7 characters.
    ("convert_120_month", f"SELECT CONVERT(char(7), d, 120) AS v FROM {D}", [("2026-01",)]),
    ("convert_23_day", f"SELECT CONVERT(varchar(10), d, 23) AS v FROM {D}", [("2026-01-15",)]),
    ("convert_112_compact", f"SELECT CONVERT(char(8), d, 112) AS v FROM {D}", [("20260115",)]),
    # [ms-cast]: style 126 is `yyyy-mm-ddThh:mi:ss.mmm`; varchar(19) cuts the milliseconds.
    (
        "convert_126_iso",
        f"SELECT CONVERT(varchar(19), d, 126) AS v FROM {D}",
        [("2026-01-15T10:20:30",)],
    ),
    ("convert_to_date_23", "SELECT CONVERT(date, '2026-06-01', 23) AS v", [(dt.date(2026, 6, 1),)]),
    # [ms-concat]: `+` joins strings (MKT-001 builds its month start this way).
    (
        "convert_concatenated_text",
        "SELECT CONVERT(date, '2026-06' + '-01', 23) AS v",
        [(dt.date(2026, 6, 1),)],
    ),
    # [ms-cast]: a string cast to a shorter varchar is truncated, without an error.
    ("cast_truncates_text", "SELECT CAST('abcdefgh' AS varchar(6)) AS v", [("abcdef",)]),
    ("cast_left", "SELECT CAST(LEFT('84001234', 6) AS varchar(6)) AS v", [("840012",)]),
    ("rtrim", "SELECT RTRIM('HN ') + '|' AS v", [("HN|",)]),
    # [ms-eomonth]: the last day of the month of the date.
    ("eomonth_day", "SELECT DAY(EOMONTH(CAST('2026-02-10' AS date))) AS v", [(28,)]),
    ("eomonth_leap_year", "SELECT DAY(EOMONTH(CAST('2024-02-10' AS date))) AS v", [(29,)]),
    (
        "eomonth_is_a_date",
        "SELECT EOMONTH(CAST('2026-06-10' AS date)) AS v",
        [(dt.date(2026, 6, 30),)],
    ),
    # [ms-dateadd]
    (
        "dateadd_month_start",
        "SELECT DATEADD(day, 1 - DAY(CAST('2026-06-30' AS date)), CAST('2026-06-30' AS date)) AS v",
        [(dt.date(2026, 6, 1),)],
    ),
    (
        "dateadd_month",
        "SELECT DATEADD(month, 3, CAST('2026-04-01' AS date)) AS v",
        [(dt.date(2026, 7, 1),)],
    ),
    # [ms-datediff]: DATEDIFF counts the boundaries crossed.
    ("datediff_day", "SELECT DATEDIFF(day, '2026-01-01', '2026-03-01') AS v", [(59,)]),
    ("datediff_month_boundary", "SELECT DATEDIFF(month, '2026-01-31', '2026-02-01') AS v", [(1,)]),
    # [ms-dateadd], [ms-datediff]: the integer 0 is the datetime 1900-01-01 00:00:00, so this
    # cuts a time to its hour (TEL-003).
    (
        "hour_of_a_time",
        "SELECT CAST(DATEADD(hour, DATEDIFF(hour, 0, d), 0) AS datetime2(0)) AS v FROM " + D,
        [(dt.datetime(2026, 1, 15, 10, 0, 0),)],
    ),
    # [ms-datefromparts]
    (
        "datefromparts",
        "SELECT DATEFROMPARTS(2026, (2 - 1) * 3 + 1, 1) AS v",
        [(dt.date(2026, 4, 1),)],
    ),
    (
        "substring_cast_int",
        "SELECT CAST(SUBSTRING('2026Q2', 6, 1) AS int) AS v",
        [(2,)],
    ),
    # [ms-isnull]
    ("isnull", "SELECT ISNULL(NULL, 0) AS v", [(0,)]),
    ("isnull_keeps_a_value", "SELECT ISNULL(5, 0) AS v", [(5,)]),
    # [ms-divide]: an integer divided by an integer is an integer, the fraction cut off.
    ("integer_division", "SELECT 7 / 2 AS v", [(3,)]),
    ("integer_division_negative", "SELECT -7 / 2 AS v", [(-3,)]),
    # [ms-precision]: decimal(18,2) / decimal(2,1) has scale max(6, s1 + p2 + 1) = 6.
    (
        "decimal_division_scale",
        "SELECT CAST(10 AS decimal(18,2)) / 1.1 AS v",
        [(Decimal("9.090909"),)],
    ),
    # [ms-cast]: a decimal cast to a lower scale is rounded.
    ("decimal_cast_rounds", "SELECT CAST(2.00005 AS decimal(18,4)) AS v", [(Decimal("2.0001"),)]),
    (
        "average_daily_actives",
        "SELECT CAST(CAST(31 AS decimal(18,4)) / 30 AS decimal(18,4)) AS v",
        [(Decimal("1.0333"),)],
    ),
]

# Tables of the vectors that read rows; the names follow the demo (schema dbo).
TABLES = (
    "create table dbo.Visitor (VisitorID integer, Name varchar)",
    "create table dbo.Touch"
    " (TouchID integer, VisitorID integer, Channel varchar, TouchedAt timestamp)",
    "insert into dbo.Visitor values (1, 'one'), (2, 'two'), (3, 'three')",
    "insert into dbo.Touch values"
    " (10, 1, 'SEARCH', '2026-01-01 08:00:00'),"
    " (11, 1, 'SOCIAL', '2026-01-03 08:00:00'),"
    " (12, 1, 'EMAIL', '2026-01-02 08:00:00'),"
    " (20, 2, 'DIRECT', '2026-01-05 08:00:00'),"
    " (21, 2, 'AFFILIATE', '2026-01-05 08:00:00')",
)

# Whole numbers of two groups; `g` sorts the rows.
INTS = (
    "(SELECT CAST(1 AS int) AS x, 'a' AS g UNION ALL SELECT CAST(2 AS int), 'a'"
    " UNION ALL SELECT CAST(4 AS int), 'b') AS t"
)
DECIMALS = (
    "(SELECT CAST(1.00 AS decimal(9,2)) AS x, 'a' AS g UNION ALL"
    " SELECT CAST(2.00 AS decimal(9,2)), 'a') AS t"
)

ROW_VECTORS: list[tuple[str, str, list[tuple[Any, ...]]]] = [
    # [ms-avg]: AVG of an int is an int, also over a window: (1 + 2) / 2 = 1.
    (
        "avg_int_over_window",
        f"SELECT g, AVG(x) OVER (PARTITION BY g) AS a FROM {INTS} ORDER BY g, x",
        [("a", 1), ("a", 1), ("b", 4)],
    ),
    # [ms-avg]: AVG of decimal(9,2) has scale 6.
    (
        "avg_decimal_over_window",
        f"SELECT AVG(x) OVER (PARTITION BY g) AS a FROM {DECIMALS}",
        [(Decimal("1.500000"),), (Decimal("1.500000"),)],
    ),
    # [ms-from]: CROSS APPLY drops outer rows without a match; TOP 1 ... DESC takes the latest.
    (
        "cross_apply_latest",
        "SELECT v.VisitorID, x.Channel FROM dbo.Visitor AS v CROSS APPLY ("
        " SELECT TOP 1 t.Channel FROM dbo.Touch AS t WHERE t.VisitorID = v.VisitorID"
        " ORDER BY t.TouchedAt DESC, t.TouchID DESC) AS x ORDER BY v.VisitorID",
        [(1, "SOCIAL"), (2, "AFFILIATE")],
    ),
    # [ms-from]: OUTER APPLY keeps them, with nulls.
    (
        "outer_apply_keeps_rows",
        "SELECT v.VisitorID, ISNULL(x.Channel, 'UNKNOWN') AS Channel FROM dbo.Visitor AS v"
        " OUTER APPLY (SELECT TOP (1) t.Channel FROM dbo.Touch AS t"
        " WHERE t.VisitorID = v.VisitorID ORDER BY t.TouchedAt DESC, t.TouchID DESC) AS x"
        " ORDER BY v.VisitorID",
        [(1, "SOCIAL"), (2, "AFFILIATE"), (3, "UNKNOWN")],
    ),
    # [ms-top]
    (
        "top_parenthesized",
        "SELECT TOP (3) t.TouchID FROM dbo.Touch AS t ORDER BY t.TouchID DESC",
        [(21,), (20,), (12,)],
    ),
    ("top_plain", "SELECT TOP 2 t.TouchID FROM dbo.Touch t ORDER BY t.TouchID", [(10,), (11,)]),
    # [ms-hints]: table hints change locking only.
    (
        "nolock_with",
        "SELECT COUNT(*) AS v FROM dbo.Touch AS t WITH (NOLOCK) WHERE t.VisitorID = 1",
        [(3,)],
    ),
    (
        "nolock_without_with",
        "SELECT COUNT(*) AS v FROM dbo.Touch t (NOLOCK)"
        " JOIN dbo.Visitor v (NOLOCK) ON v.VisitorID = t.VisitorID WHERE v.Name = 'two'",
        [(2,)],
    ),
    (
        "isnull_after_left_join",
        "SELECT v.VisitorID, ISNULL(t.Channel, 'OTHER') AS Channel FROM dbo.Visitor AS v"
        " WITH (NOLOCK) LEFT JOIN dbo.Touch AS t WITH (NOLOCK) ON t.VisitorID = v.VisitorID"
        " AND t.TouchID = 10 ORDER BY v.VisitorID",
        [(1, "SEARCH"), (2, "OTHER"), (3, "OTHER")],
    ),
    (
        "between_dateadd",
        "SELECT COUNT(*) AS v FROM dbo.Touch AS t WHERE t.TouchedAt BETWEEN"
        " DATEADD(day, -7, CAST('2026-01-05 08:00:00' AS datetime2(0)))"
        " AND CAST('2026-01-05 08:00:00' AS datetime2(0))",
        [(5,)],
    ),
]


@pytest.fixture
def engine() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    connection.execute("create schema dbo")
    for statement in TABLES:
        connection.execute(statement)
    yield connection
    connection.close()


def _run(engine: duckdb.DuckDBPyConnection, sql: str) -> list[tuple[Any, ...]]:
    from harness.core.legacy_oracle import transpile

    rendered = transpile(sql, "tsql")
    assert isinstance(rendered, str)
    rows: list[tuple[Any, ...]] = engine.execute(rendered).fetchall()
    return rows


def _same(found: list[tuple[Any, ...]], expected: list[tuple[Any, ...]]) -> bool:
    """Equal values of equal kinds (a Decimal is not a float, a date is not a string)."""
    if len(found) != len(expected):
        return False
    for got_row, want_row in zip(found, expected, strict=True):
        if len(got_row) != len(want_row):
            return False
        for got, want in zip(got_row, want_row, strict=True):
            if isinstance(want, Decimal):
                if not isinstance(got, Decimal) or got != want:
                    return False
            elif isinstance(want, dt.datetime):
                if not isinstance(got, dt.datetime) or got != want:
                    return False
            elif isinstance(want, dt.date):
                if type(got) is not dt.date or got != want:
                    return False
            elif type(got) is not type(want) or got != want:
                return False
    return True


@pytest.mark.parametrize(
    ("sql", "expected"), [pytest.param(s, e, id=n) for n, s, e in VECTORS + ROW_VECTORS]
)
def test_vector(
    engine: duckdb.DuckDBPyConnection, sql: str, expected: list[tuple[Any, ...]]
) -> None:
    found = _run(engine, sql)
    assert _same(found, expected), f"{found!r} != {expected!r}"


@pytest.mark.parametrize("dialect", ["postgres", "nosuch"])
def test_unknown_dialect_is_a_configuration_error(dialect: str) -> None:
    from harness.core.legacy_oracle import transpile

    with pytest.raises(ConfigError) as error:
        transpile("SELECT 1 AS v", dialect)
    assert dialect in str(error.value)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("DECLARE @n int; SELECT @n = COUNT(*) FROM dbo.Visitor; SELECT @n AS v;", "from a query"),
        ("IF 1 = 1 SELECT 1 AS v ELSE SELECT 2 AS v;", "`IF`"),
        ("SELECT 1 AS v; SELECT 2 AS w;", "after the result"),
    ],
)
def test_procedure_bodies_that_are_not_emulated(body: str, message: str) -> None:
    from harness.core.sql.tsql.emulation.procedure import query_of

    text = f"CREATE PROCEDURE dbo.usp_Probe AS\nBEGIN\nSET NOCOUNT ON;\n{body}\nEND"
    with pytest.raises(ConfigError, match=message) as error:
        query_of(text, "procedure", {}, "usp_Probe.sql")
    assert "emulation.sql" in str(error.value)


def test_a_variable_set_by_a_plain_select_is_inlined(engine: duckdb.DuckDBPyConnection) -> None:
    from harness.core.sql.tsql.emulation.procedure import query_of

    text = (
        "CREATE PROCEDURE dbo.usp_Probe AS\nBEGIN\nDECLARE @n int; SELECT @n = 7 / 2;\n"
        "SELECT @n AS v;\nEND"
    )
    tree = query_of(text, "procedure", {}, "usp_Probe.sql")
    rendered = _transpiled(tree.sql(dialect="tsql"))
    assert engine.execute(rendered).fetchall() == [(3,)]


def _transpiled(sql: str) -> str:
    from harness.core.legacy_oracle import transpile

    rendered = transpile(sql, "tsql")
    assert isinstance(rendered, str)
    return rendered
