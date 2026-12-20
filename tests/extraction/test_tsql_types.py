"""Types and nullability of result columns, by the rules of T-SQL (SPEC 5.4 `result_sets`).

Solved when (legacy-sql-extraction): `harness extract <ID>` matches golden object bundles. The
rules: data type precedence, "Precision, scale, and length", and what a function returns. Where the
documentation leaves a doubt, `server_answers.json` settles it for the same kind of expression.
"""

from __future__ import annotations

from typing import Any

import pytest
from estate_shapes import NO_RESULT_SET, SHAPES, Column
from tsql_support import analyze, columns_of, estate

T = """CREATE TABLE dbo.T
(
    I int NOT NULL, I2 int NOT NULL, Big bigint NOT NULL, Small smallint NOT NULL,
    Tiny tinyint NOT NULL, Flag bit NOT NULL, Cash money NOT NULL, F float NOT NULL,
    D2 decimal(10,2) NOT NULL, D3 decimal(5,3) NOT NULL, D18 decimal(18,2) NOT NULL,
    D25 decimal(25,10) NOT NULL, D38 decimal(38,10) NOT NULL, D382 decimal(38,2) NOT NULL,
    C3 char(3) NOT NULL, V20 varchar(20) NOT NULL, N10 nvarchar(10) NOT NULL,
    VMax varchar(max) NOT NULL, Nul varchar(20) NULL, NulI int NULL,
    Dt date NOT NULL, Dtm datetime NOT NULL, Dt2 datetime2(3) NOT NULL, Uid uniqueidentifier NULL
);"""


def result(expression: str, *definitions: str) -> Column:
    """The one column of `SELECT <expression> AS x FROM dbo.T`."""
    facts = analyze(T, *definitions, f"CREATE VIEW dbo.X AS SELECT {expression} AS x FROM dbo.T")  # noqa: S608
    assert (facts.parse_status, facts.review) == ("complete", ())
    (column,) = columns_of(facts)
    return Column(*column)


# Expression -> type. Types follow from the documented rules.
TYPES = {
    # plain columns
    "I": "int", "Big": "bigint", "Small": "smallint", "Tiny": "tinyint", "Flag": "bit",
    "Cash": "money", "F": "float", "D2": "decimal(10,2)", "C3": "char(3)", "VMax": "varchar(max)",
    "Dt": "date", "Dtm": "datetime", "Dt2": "datetime2(3)", "Uid": "uniqueidentifier",
    # literals
    "1": "int", "'abc'": "varchar(3)", "N'abc'": "nvarchar(3)", "1.10": "decimal(3,2)",
    "3000000000": "decimal(10,0)", "1e0": "float",
    # decimal arithmetic: + and -, *, /, then what is cut when 38 digits are not enough
    "D2 + D3": "decimal(12,3)",
    "D2 - D3": "decimal(12,3)",
    "D2 * D3": "decimal(16,5)",
    "D2 / D3": "decimal(19,8)",
    "D18 / 1.1": "decimal(23,6)",
    "D25 * D25": "decimal(38,7)",
    "D38 * D38": "decimal(38,6)",
    "D38 / D2": "decimal(38,8)",
    # int counts as decimal(10,0) next to a decimal
    "I * D2": "decimal(21,2)",
    "I + D2": "decimal(13,2)",
    "I / D2": "decimal(23,11)",
    "(D2 + D3) * D3": "decimal(18,6)",
    # a literal has only the digits it shows, and an addition keeps the whole digits
    "D2 * 2": "decimal(12,2)", "D382 + D38": "decimal(38,2)",
    # the type with the higher precedence wins
    "I / I2": "int", "I + Big": "bigint", "Small + I": "int", "Small + Tiny": "smallint",
    "D2 * F": "float", "D2 * Cash": "decimal(30,6)", "I * Cash": "money",
    # aggregates
    "SUM(I)": "int", "SUM(Tiny)": "int", "SUM(Big)": "bigint", "SUM(D2)": "decimal(38,2)",
    "SUM(Cash)": "money", "SUM(F)": "float", "AVG(I)": "int", "AVG(D2)": "decimal(38,6)",
    "AVG(D25)": "decimal(38,10)",
    "MIN(V20)": "varchar(20)", "MAX(Dt)": "date", "COUNT(*)": "int", "COUNT(DISTINCT I)": "int",
    "COUNT_BIG(*)": "bigint", "SUM(D18 / 1.1)": "decimal(38,6)",
    "SUM(CASE WHEN I = 1 THEN 1 ELSE 0 END)": "int", "SUM(I * D18) / 2.0": "decimal(38,6)",
    # window functions
    "ROW_NUMBER() OVER (ORDER BY I)": "bigint", "RANK() OVER (ORDER BY I)": "bigint",
    "SUM(D2) OVER (PARTITION BY I)": "decimal(38,2)", "LAG(V20) OVER (ORDER BY I)": "varchar(20)",
    # ISNULL keeps its first type, also when the second does not fit; COALESCE and CASE do not
    "ISNULL(C3, 'LONGER')": "char(3)",
    "ISNULL(Nul, 'x')": "varchar(20)",
    "ISNULL(SUM(D2), 0)": "decimal(38,2)",
    "COALESCE(Nul, 'x')": "varchar(20)",
    "COALESCE(NulI, D2)": "decimal(12,2)",
    "NULLIF(I, 0)": "int",
    "NULLIF(V20, '')": "varchar(20)",
    "CASE WHEN I = 1 THEN 'AB' ELSE 'ABCDE' END": "varchar(5)",
    "CASE WHEN I = 1 THEN I ELSE D2 END": "decimal(12,2)",
    "CASE I WHEN 1 THEN V20 ELSE N10 END": "nvarchar(20)",
    "CASE WHEN I = 1 THEN Dt ELSE Dtm END": "datetime",
    "IIF(I = 1, 1, 0)": "int",
    "CASE WHEN I = 1 THEN 1 ELSE 2.5 END": "decimal(2,1)",
    "CASE WHEN I = 1 THEN 'CLOSED' ELSE 'OPEN' END": "varchar(6)",
    "NULL": "int",
    # conversions
    "CAST(I AS varchar(6))": "varchar(6)",
    "CAST(I AS varchar)": "varchar(30)",
    "CAST(F AS Decimal (18, 4))": "decimal(18,4)",
    "CAST(F AS decimal)": "decimal(18,0)",
    "CAST(V20 AS nvarchar(MAX))": "nvarchar(max)",
    "CAST(Dt2 AS date)": "date",
    "CONVERT(char(7), Dtm, 120)": "char(7)",
    "CONVERT(date, V20, 23)": "date",
    "TRY_CAST(V20 AS int)": "int",
    "TRY_CONVERT(decimal(9,2), V20)": "decimal(9,2)",
    "CAST(Dt AS datetime2(0))": "datetime2(0)",
    # text
    "RTRIM(C3)": "varchar(3)", "UPPER(V20)": "varchar(20)", "V20 + 'abc'": "varchar(23)",
    "V20 + N10": "nvarchar(30)", "LEN(V20)": "int", "DATALENGTH(V20)": "int",
    "CHARINDEX('a', V20)": "int", "LEN(VMax)": "bigint", "LEFT(V20, 5)": "varchar(5)",
    "SUBSTRING(V20, 1, 4)": "varchar(4)", "C3 + C3": "char(6)",
    "REPLACE(V20, 'a', 'b')": "varchar(8000)", "CONCAT(V20, 'abc')": "varchar(23)",
    # dates
    "DATEADD(day, 1, Dt)": "date", "DATEADD(hour, 7, Dtm)": "datetime",
    "DATEADD(hour, 7, Dt2)": "datetime2(3)", "DATEADD(hour, 1, 0)": "datetime",
    "DATEDIFF(day, Dt, Dtm)": "int", "YEAR(Dtm)": "int", "DATEPART(week, Dt)": "int",
    "EOMONTH(Dtm)": "date", "DATEFROMPARTS(2026, 1, 1)": "date", "GETDATE()": "datetime",
}  # fmt: skip


@pytest.mark.parametrize("expression", TYPES)
def test_type(expression: str) -> None:
    assert result(expression).type == TYPES[expression]


NOT_NULL = [
    "I",
    "1",
    "'abc'",
    "ISNULL(Nul, 'x')",
    "ISNULL(MAX(NulI), 0)",
    "ISNULL(NulI, I)",
    "CASE WHEN I = 1 THEN 'CLOSED' ELSE 'OPEN' END",
    "CONCAT(Nul, 'x')",
]
CAN_BE_NULL = [
    "Nul",
    "NulI",
    "ISNULL(Nul, Nul)",
    "SUM(I)",
    "MAX(I)",
    "SUM(D2 / 1.1)",
    "NULLIF(I, 0)",
    "D2 / D3",
    "CASE WHEN I = 1 THEN 1 END",
    "CASE WHEN I = 1 THEN 1 ELSE NulI END",
    "TRY_CAST(V20 AS int)",
    "(SELECT TOP 1 I FROM dbo.T)",
    "CAST(Nul AS varchar(6))",
    "Nul + 'x'",
    "LAG(I) OVER (ORDER BY I)",
    # over columns that are NOT NULL
    "COUNT(*)",
    "I + I2",
    "ISNULL(I, 0) - ISNULL(I2, 0)",
    "CAST(I AS int)",
    "CAST(ISNULL(D2, 0) AS decimal(38,2))",
    "CONVERT(char(7), Dtm, 120)",
    "RTRIM(C3)",
    "LEFT(V20, 5)",
    "YEAR(Dtm)",
    "CAST(Dt2 AS date)",
    "ROW_NUMBER() OVER (ORDER BY I)",
    "COALESCE(Nul, 'x')",
]


@pytest.mark.parametrize("expression", NOT_NULL)
def test_column_is_never_null(expression: str) -> None:
    assert result(expression).nullable is False


@pytest.mark.parametrize("expression", CAN_BE_NULL)
def test_column_can_be_null(expression: str) -> None:
    assert result(expression).nullable is True


# --- shapes that pass through other queries -------------------------------------------------------

ONE, NULI = ("I", "int", False), ("NulI", "int", True)
QUERIES: dict[str, tuple[str, list[tuple[str, str, bool]]]] = {
    "left join": (
        "SELECT a.I, b.I2, b.NulI FROM dbo.T a LEFT JOIN dbo.T b ON b.I = a.I",
        [ONE, ("I2", "int", True), NULI],
    ),
    "right join": (
        "SELECT a.I, b.I2 FROM dbo.T a RIGHT JOIN dbo.T b ON b.I = a.I",
        [("I", "int", True), ("I2", "int", False)],
    ),
    "full join": (
        "SELECT a.I, b.I2 FROM dbo.T a FULL JOIN dbo.T b ON b.I = a.I",
        [("I", "int", True), ("I2", "int", True)],
    ),
    "outer apply": (
        "SELECT a.I, b.I2 FROM dbo.T a OUTER APPLY (SELECT TOP 1 I2 FROM dbo.T) b",
        [ONE, ("I2", "int", True)],
    ),
    "cross apply": (
        "SELECT a.I, b.I2 FROM dbo.T a CROSS APPLY (SELECT TOP 1 I2 FROM dbo.T) b",
        [ONE, ("I2", "int", False)],
    ),
    "subquery and cte": (
        "WITH c AS (SELECT I, NulI FROM dbo.T) SELECT s.* FROM (SELECT * FROM c) s",
        [ONE, NULI],
    ),
    "cte with column names": (
        "WITH c (one, two) AS (SELECT I, Nul FROM dbo.T) SELECT two, one FROM c",
        [("two", "varchar(20)", True), ("one", "int", False)],
    ),
    "select into": (
        "SELECT I, SUM(D2) AS s INTO #x FROM dbo.T GROUP BY I; SELECT * FROM #x",
        [ONE, ("s", "decimal(38,2)", True)],
    ),
    "created temp table": (
        "CREATE TABLE #x (b varchar(5), a int NOT NULL, c int PRIMARY KEY); SELECT * FROM #x",
        [("b", "varchar(5)", True), ("a", "int", False), ("c", "int", False)],
    ),
    "table variable": (
        "DECLARE @x TABLE (a char(2) NOT NULL, b date); SELECT x.b, x.a FROM @x x",
        [("b", "date", True), ("a", "char(2)", False)],
    ),
    "union takes the wider type": (
        "SELECT 'abc' AS a, I, I2 FROM dbo.T UNION ALL SELECT 'abcdef', D2, NulI FROM dbo.T",
        [("a", "varchar(6)", False), ("I", "decimal(12,2)", False), ("I2", "int", True)],
    ),
    "variable": ("DECLARE @d date = '2026-01-01'; SELECT @d AS d", [("d", "date", True)]),
    "value list": (
        "SELECT v.a FROM (VALUES (1), (2)) v (a)",
        [("a", "int", False)],
    ),
    "star with another column": (
        "SELECT x.*, 1 AS one FROM (SELECT I FROM dbo.T) x",
        [ONE, ("one", "int", False)],
    ),
}


@pytest.mark.parametrize("case", QUERIES)
def test_shape(case: str) -> None:
    body, expected = QUERIES[case]
    facts = analyze(T, f"CREATE PROCEDURE dbo.X AS\n{body}")
    assert columns_of(facts) == expected
    assert facts.review == ()


def test_star_keeps_the_order_of_the_table() -> None:
    facts = analyze(T, "CREATE VIEW dbo.X AS SELECT * FROM dbo.T")
    names = [name for name, *_ in columns_of(facts)]
    assert names[:4] == ["I", "I2", "Big", "Small"] and names[-1] == "Uid"
    assert len(names) == 24


def test_shape_of_a_view_and_a_function_is_known_to_its_users() -> None:
    low = "CREATE VIEW dbo.V AS SELECT I AS k, Nul AS n FROM dbo.T"
    day = "CREATE FUNCTION dbo.fn_Day (@a int) RETURNS date AS BEGIN RETURN NULL END"
    facts = analyze(
        T, low, day, "CREATE VIEW dbo.X AS SELECT v.*, dbo.fn_Day(v.k) AS d FROM dbo.V v"
    )
    assert columns_of(facts) == [
        ("k", "int", False),
        ("n", "varchar(20)", True),
        ("d", "date", True),
    ]  # fmt: skip


def test_table_scripts_as_the_server_writes_them() -> None:
    script = """USE [Db]\nGO\nSET ANSI_NULLS ON\nGO
    CREATE TABLE [dbo].[S](
        [ID] [int] IDENTITY(1,1) NOT NULL,
        [Amount] [decimal](18, 2) NOT NULL CONSTRAINT [DF_S] DEFAULT ((0)),
        [Note] [nvarchar](max) COLLATE Latin1_General_CI_AS NULL,
        [Code] [varchar](5),
     CONSTRAINT [PK_S] PRIMARY KEY CLUSTERED ([ID] ASC) WITH (PAD_INDEX = OFF) ON [PRIMARY]
    ) ON [PRIMARY]\nGO
    ALTER TABLE [dbo].[S] ADD CONSTRAINT [CK_S] CHECK ([Amount] >= (0))\nGO"""
    facts = analyze(script, "CREATE VIEW dbo.X AS SELECT * FROM dbo.S")
    assert columns_of(facts) == [
        ("ID", "int", False),
        ("Amount", "decimal(18,2)", False),
        ("Note", "nvarchar(max)", True),
        ("Code", "varchar(5)", True),
    ]


@pytest.mark.parametrize(
    "query",
    [
        "SELECT m.Val AS x FROM dbo.Missing m",
        "SELECT dbo.fn_Missing(1) AS x FROM dbo.T",
        "SELECT NoSuchColumn AS x FROM dbo.T",
        "SELECT m.Val + 1 AS x FROM dbo.Missing m",
    ],
)
def test_a_type_that_cannot_be_inferred_is_unknown(query: str) -> None:
    facts = analyze(T, f"CREATE VIEW dbo.X AS {query}")
    assert columns_of(facts) == [("x", "unknown", True)]
    assert facts.review


# --- the demo estate ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", SHAPES)
def test_result_columns_of_the_estate(name: str) -> None:
    facts: Any = estate().analyze(name)
    assert len(facts.result_sets) == 1
    assert [Column(*column) for column in columns_of(facts)] == SHAPES[name]


@pytest.mark.parametrize("name", NO_RESULT_SET)
def test_objects_without_a_result_set(name: str) -> None:
    assert list(estate().analyze(name).result_sets) == []
