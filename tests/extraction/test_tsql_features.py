"""Header, parameters, result sets and procedural features of one T-SQL object (SPEC 5.4, 6.3).

Solved when (legacy-sql-extraction): `harness extract <ID>` matches golden object bundles. This
checks the parts of a bundle on small modules, and on the estate against the table written by hand.
"""

from __future__ import annotations

from typing import Any

import pytest
from estate_table import FEATURES, LIST_FEATURES, OBJECTS
from tsql_support import A, analyze, columns_of, entries, estate, proc, view

from harness.core.sql.tsql import Definition, SchemaCatalog

# --- one feature at a time -----------------------------------------------------------------------

# Body -> the only feature it has, the text that names it, and its line. The body starts at line 3.
FEATURE_CASES = {
    "create temp table": ("\nCREATE TABLE #T (ID int);", "temp_tables", "#T", 4),
    "select into": ("SELECT ID INTO #T FROM dbo.A;", "temp_tables", "#T", 3),
    "global temp table": ("SELECT ID INTO ##T FROM dbo.A;", "temp_tables", "##T", 3),
    "table variable": ("DECLARE @T TABLE (ID int);", "table_variables", "@T", 3),
    "cursor": ("\nDECLARE cur CURSOR FOR SELECT ID FROM dbo.A;", "cursors", "cur", 4),
    "cursor variable": ("DECLARE @c CURSOR;", "cursors", "@c", 3),
    "loop": ("DECLARE @i int = 0;\nWHILE @i < 3 SET @i += 1;", "loops", "WHILE", 4),
    "exec of a string": ("EXEC ('SELECT 1 AS a');", "dynamic_sql", "EXEC", 3),
    "exec of a variable": ("DECLARE @s nvarchar(99) = N'';\nEXECUTE (@s);", "dynamic_sql", "", 4),
    "sp_executesql": ("EXEC sys.sp_executesql N'SELECT 1';", "dynamic_sql", "sp_executesql", 3),
    "procedure name in a variable": (
        "DECLARE @p sysname = 'dbo.p';\nEXEC @p;",
        "dynamic_sql",
        "",
        4,
    ),
    "transaction": ("BEGIN TRAN;", "transactions", "", 3),
    "insert": ("INSERT INTO dbo.A (ID, Name) VALUES (1, 'x');", "writes", "A", 3),
    "update": ("UPDATE dbo.A SET Val = 1;", "writes", "A", 3),
    "delete": ("DELETE FROM dbo.A;", "writes", "A", 3),
    "merge": (
        "MERGE dbo.A AS t USING (SELECT 1 AS ID) AS s ON s.ID = t.ID WHEN MATCHED THEN DELETE;",
        "writes",
        "A",
        3,
    ),
    "truncate": ("TRUNCATE TABLE dbo.A;", "writes", "A", 3),
    "return code": ("SELECT 1 AS a;\nRETURN 1;", "return_codes", "", 4),
    "negative return code": ("IF 1 = 0 RETURN -1;", "return_codes", "-1", 3),
    "try catch": ("BEGIN TRY PRINT 1 END TRY BEGIN CATCH THROW END CATCH", "error_handling", "", 3),
    "four part name": ("SELECT x.ID FROM SRV1.Db.dbo.Far x;", "linked_servers", "SRV1", 3),
    "openquery": ("SELECT ID FROM OPENQUERY(SRV1, 'SELECT 1 AS ID');", "linked_servers", "SRV1", 3),
}  # fmt: skip


@pytest.mark.parametrize("case", FEATURE_CASES)
def test_feature_is_found_with_its_line(case: str) -> None:
    body, feature, what, line = FEATURE_CASES[case]
    features = proc(body).features
    found = entries(features[feature])
    hits = [n for text, n in found if what.casefold() in text.casefold()]
    assert hits and min(hits) == line, found
    others = {name for name in LIST_FEATURES if features[name]} - {feature}
    assert not others, f"also reports {others}"
    assert features["multiple_result_sets"] is False


# Looks like a feature, but is none.
PLAIN = {
    "bare return": "SELECT 1 AS a; RETURN;",
    "words in a string": "SELECT 'BEGIN TRAN; EXEC (@x); #T' AS a;",
    "words in a comment": "/* CREATE TABLE #T */ SELECT 1 AS a; -- WHILE 1 = 1 DELETE dbo.A",
    "return code of a called procedure": "DECLARE @rc int;\nEXEC @rc = dbo.p;",
    "offset fetch": "SELECT ID FROM dbo.A ORDER BY ID OFFSET 1 ROWS FETCH NEXT 1 ROWS ONLY;",
    "hash inside a name": "SELECT ID AS [#T] FROM dbo.A;",
}


@pytest.mark.parametrize("case", PLAIN)
def test_plain_code_has_no_feature(case: str) -> None:
    facts = proc(PLAIN[case], "CREATE PROCEDURE dbo.p AS SELECT 1 AS a;")
    assert {name: facts.features[name] for name in LIST_FEATURES if facts.features[name]} == {}


def test_writes_to_temp_objects_are_no_writes() -> None:
    body = """
    DECLARE @T TABLE (ID int);
    CREATE TABLE #T (ID int);
    INSERT INTO #T SELECT ID FROM dbo.A;
    INSERT INTO @T SELECT ID FROM #T;
    UPDATE t SET ID = 1 FROM #T t JOIN dbo.A a ON a.ID = t.ID;
    DELETE FROM @T;
    TRUNCATE TABLE #T;
    """
    facts = proc(body)
    assert list(facts.features["writes"]) == []
    assert facts.writes == ()


def test_return_value_of_a_function_is_no_return_code() -> None:
    facts = analyze("CREATE FUNCTION dbo.X (@a int) RETURNS int AS BEGIN RETURN @a + 1; END")
    assert list(facts.features["return_codes"]) == []


def test_lines_are_those_of_the_file() -> None:
    """`GO`, SET options, comments and CRLF before the object count too."""
    text = "SET ANSI_NULLS ON\nGO\n-- old\nCREATE PROCEDURE dbo.X\nAS\nSELECT 1 AS a INTO #T;\nGO\n"
    for variant in (text, text.replace("\n", "\r\n")):
        assert entries(analyze(variant).features["temp_tables"])[0][1] == 6


# --- result sets ---------------------------------------------------------------------------------


def names(facts: Any) -> list[list[str]]:
    return [[column.name for column in result.columns] for result in facts.result_sets]


def test_several_result_sets() -> None:
    facts = proc("SELECT ID, Val FROM dbo.A;\nSELECT Amt FROM dbo.B;")
    assert names(facts) == [["ID", "Val"], ["Amt"]]
    assert [result.index for result in facts.result_sets] == [0, 1]
    assert facts.features["multiple_result_sets"] is True


def test_select_without_a_result() -> None:
    """Only the last query sends rows to the caller."""
    body = """
    DECLARE @a int, @b int, @T TABLE (ID int);
    SELECT @a = ID, @b = Val FROM dbo.A;
    SELECT ID INTO #T FROM dbo.A;
    INSERT INTO @T SELECT ID FROM dbo.A;
    DECLARE cur CURSOR FOR SELECT ID FROM dbo.A;
    SET @a = (SELECT MAX(ID) FROM dbo.A);
    IF EXISTS (SELECT 1 FROM dbo.B) PRINT 'x';
    WITH c AS (SELECT ID FROM #T) SELECT ID AS Final FROM c;
    """
    facts = proc(body)
    assert names(facts) == [["Final"]]
    assert facts.features["multiple_result_sets"] is False


@pytest.mark.parametrize(
    "query",
    [
        "SELECT ID AS First, Val AS [Second one] FROM dbo.A",
        "SELECT First = ID, [Second one] = Val FROM dbo.A",
    ],
)
def test_both_ways_to_name_a_column(query: str) -> None:
    assert names(view(query)) == [["First", "Second one"]]


def test_a_union_is_one_result_set_named_by_its_first_query() -> None:
    facts = proc("SELECT ID AS First FROM dbo.A UNION ALL SELECT AID FROM dbo.B ORDER BY First;")
    assert names(facts) == [["First"]]


# --- parameters and header -----------------------------------------------------------------------


def test_parameters() -> None:
    facts = proc(
        "SELECT @a AS a;",
        parameters="""(
            @a INT, -- comment, with a comma
            @b varchar(10) = 'x,y',
            @c Decimal (18, 2) = NULL OUTPUT,
            @d int = -1 OUT,
            @e nvarchar(MAX) = N''
        ) WITH RECOMPILE""",
    )
    assert [(p.name, p.type, p.is_output) for p in facts.parameters] == [
        ("@a", "int", False),
        ("@b", "varchar(10)", False),
        ("@c", "decimal(18,2)", True),
        ("@d", "int", True),
        ("@e", "nvarchar(max)", False),
    ]
    assert facts.parameters[0].default is None
    # Quotes around a text default are the choice of the implementation.
    assert str(facts.parameters[1].default).strip("'") == "x,y"
    assert str(facts.parameters[3].default) == "-1"


def test_declared_variables_are_no_parameters() -> None:
    assert list(proc("DECLARE @v int = 1; SELECT @v AS v;").parameters) == []


HEADERS = {
    "create": "CREATE PROCEDURE dbo.X AS SELECT 1 AS a",
    "short": "create proc dbo.X as select 1 as a",
    "create or alter": "CREATE OR ALTER PROCEDURE [dbo].[X] AS SELECT 1 AS a",
    "alter": "ALTER PROCEDURE dbo.X AS SELECT 1 AS a",
    "no schema": "CREATE PROCEDURE X AS SELECT 1 AS a",
    "options": "CREATE PROCEDURE dbo.X WITH RECOMPILE, EXECUTE AS OWNER AS SELECT 1 AS a",
    "script with GO": (
        "SET ANSI_NULLS ON\nGO\nSET QUOTED_IDENTIFIER ON\ngo\n/* CREATE VIEW dbo.Y AS */\n"
        "CREATE PROCEDURE dbo.X AS SELECT 1 AS a\nGO\nGRANT EXECUTE ON dbo.X TO reader\nGO"
    ),
}


@pytest.mark.parametrize("case", HEADERS)
def test_header(case: str) -> None:
    facts = analyze(HEADERS[case])
    assert (facts.database, facts.schema, facts.name, facts.type) == ("Db", "dbo", "X", "procedure")
    assert names(facts) == [["a"]]
    assert (facts.parse_status, facts.review) == ("complete", ())


def test_object_types_and_names() -> None:
    catalog = SchemaCatalog(
        Definition("Db", text)
        for text in (
            A,
            "CREATE VIEW sales.[Open orders] AS SELECT ID FROM dbo.A",
            "CREATE FUNCTION dbo.Rows (@a int) RETURNS TABLE AS RETURN (SELECT ID FROM dbo.A)",
            "CREATE PROCEDURE dbo.Run AS SELECT 1 AS a",
        )
    )
    assert catalog.modules == ["Db.dbo.Rows", "Db.dbo.Run", "Db.sales.Open orders"]
    found = {name: catalog.analyze(name).type for name in catalog.modules}
    assert list(found.values()) == ["function", "procedure", "view"]
    assert catalog.analyze("DB.SALES.OPEN ORDERS").name == "Open orders"


# --- code that cannot be read completely ----------------------------------------------------------

BROKEN = {
    "misspelled verb": "SELCT ID FROM dbo.A;",
    "cut off query": "SELECT ID FROM WHERE ((;",
    "open string": "SELECT 'abc FROM dbo.A",
    "open comment": "SELECT 1 AS a /* never closed",
    "open bracket": "SELECT [ID FROM dbo.A",
    "open block": "BEGIN SELECT ID FROM dbo.A",
    "too many ends": "SELECT 1 AS a; END END",
    "noise": "%%% ??? )(",
}


@pytest.mark.parametrize("case", BROKEN)
def test_unreadable_code_needs_a_person(case: str) -> None:
    """Never an exception, and never a guess that looks complete."""
    facts = proc(BROKEN[case])
    assert facts.parse_status == "partial"
    assert facts.review and all(text.strip() for text in facts.review)


def test_one_unreadable_statement_does_not_hide_the_others() -> None:
    facts = proc("SELECT ID INTO #T FROM dbo.A;\nSELCT ID FROM #T;\nSELECT Amt FROM dbo.B;")
    assert facts.parse_status == "partial"
    assert facts.reads == ("Db.dbo.A", "Db.dbo.B")
    assert entries(facts.features["temp_tables"])[0][0].endswith("#T")


def test_a_file_that_is_no_definition_does_not_stop_the_others() -> None:
    texts = ("not sql at all (", "", A, "CREATE VIEW dbo.X AS SELECT ID FROM dbo.A")
    catalog = SchemaCatalog(Definition("Db", text) for text in texts)
    assert catalog.modules == ["Db.dbo.X"]
    assert columns_of(catalog.analyze("Db.dbo.X")) == [("ID", "int", False)]


@pytest.mark.parametrize("body", ["EXEC (@x);", "EXEC sp_executesql @x;"])
def test_dynamic_sql_is_partial(body: str) -> None:
    facts = proc(body, parameters="@x nvarchar(max)")
    assert facts.parse_status == "partial"
    assert facts.review


def test_cursor_is_partial() -> None:
    facts = proc("DECLARE cur CURSOR FOR SELECT ID FROM dbo.A; SELECT Amt FROM dbo.B;")
    assert (facts.parse_status, facts.reads) == ("partial", ("Db.dbo.A", "Db.dbo.B"))
    assert facts.review


# --- the demo estate ------------------------------------------------------------------------------


def test_modules_of_the_estate() -> None:
    assert estate().modules == sorted(OBJECTS)


@pytest.mark.parametrize("name", OBJECTS)
def test_features_of_the_estate(name: str) -> None:
    features = estate().analyze(name).features
    assert set(features) == {*LIST_FEATURES, "multiple_result_sets"}
    assert features["multiple_result_sets"] is False
    for feature in LIST_FEATURES:
        expected = FEATURES.get(name, {}).get(feature, [])
        found = entries(features[feature])
        for what, first, last in expected:
            hits = [n for text, n in found if what.casefold() in text.casefold()]
            assert any(first <= n <= last for n in hits), f"{feature}: no {what!r} in {found}"
        if not expected:
            assert found == [], feature
        if feature == "temp_tables":
            assert len(found) == len(expected), found


@pytest.mark.parametrize("name", OBJECTS)
def test_facts_of_the_estate(name: str) -> None:
    facts, expected = estate().analyze(name), OBJECTS[name]
    assert f"{facts.database}.{facts.schema}.{facts.name}" == name
    assert facts.type == expected.kind
    assert tuple((p.name, p.type) for p in facts.parameters) == expected.parameters
    assert all(p.default is None and not p.is_output for p in facts.parameters)
    assert facts.parse_status == expected.parse_status
    assert bool(facts.review) == (expected.parse_status == "partial"), facts.review
    assert facts.joins in expected.joins
    assert facts.statements == 1 if expected.kind == "view" else facts.statements > 1


def test_definitions_can_come_in_any_order() -> None:
    texts = [
        A,
        "CREATE VIEW dbo.V AS SELECT * FROM dbo.A",
        "CREATE VIEW dbo.X AS SELECT * FROM dbo.V",
    ]
    assert analyze(*texts) == analyze(*reversed(texts))
