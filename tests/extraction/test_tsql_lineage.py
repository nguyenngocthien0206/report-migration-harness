"""What a T-SQL object reads, writes, uses and depends on (SPEC 5.4 `lineage`).

Solved when (legacy-sql-extraction): `harness extract <ID>` matches golden object bundles. The
lineage of the estate is compared with the table written by hand.
"""

from __future__ import annotations

import pytest
from estate_table import OBJECTS, expected_columns, full_names
from tsql_support import A, analyze, estate, proc, view

from harness.core.sql.tsql import Definition, SchemaCatalog

READ_A, READ_B = ("Db.dbo.A",), ("Db.dbo.B",)
BOTH = (*READ_A, *READ_B)

# Body of a procedure -> tables it reads, tables it writes.
CASES: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "join": ("SELECT a.ID FROM dbo.A a JOIN dbo.B b ON b.AID = a.ID;", BOTH, ()),
    "comma join": ("SELECT a.ID FROM dbo.A a, dbo.B b WHERE b.AID = a.ID;", BOTH, ()),
    "subquery": ("SELECT x.ID FROM (SELECT ID FROM dbo.B) x;", READ_B, ()),
    "exists": (
        "SELECT ID FROM dbo.A a WHERE EXISTS (SELECT 1 FROM dbo.B b WHERE b.AID = a.ID);",
        BOTH,
        (),
    ),
    "scalar subquery": ("SELECT ID, (SELECT MAX(Amt) FROM dbo.B) AS m FROM dbo.A;", BOTH, ()),
    "apply": (
        "SELECT a.ID FROM dbo.A a OUTER APPLY (SELECT TOP 1 Amt FROM dbo.B WHERE AID = a.ID) t;",
        BOTH,
        (),
    ),
    "union": ("SELECT ID FROM dbo.A UNION ALL SELECT ID FROM dbo.B;", BOTH, ()),
    "condition of if": ("IF EXISTS (SELECT 1 FROM dbo.B) SELECT ID FROM dbo.A;", BOTH, ()),
    "condition of while": ("WHILE (SELECT COUNT(*) FROM dbo.B) > 9 BREAK;", READ_B, ()),
    "set from a query": ("DECLARE @m int; SET @m = (SELECT MAX(ID) FROM dbo.B);", READ_B, ()),
    "declare from a query": ("DECLARE @m int = (SELECT MAX(ID) FROM dbo.B);", READ_B, ()),
    "variable from a query": ("DECLARE @m int; SELECT @m = MAX(ID) FROM dbo.B;", READ_B, ()),
    "after if without begin": (
        "IF OBJECT_ID('tempdb..#T') IS NOT NULL DROP TABLE #T\nSELECT ID INTO #T FROM dbo.A\n"
        "SELECT t.ID FROM #T t JOIN dbo.B b ON b.ID = t.ID",
        BOTH,
        (),
    ),
    # Names that are no tables.
    "cte named like a table": ("WITH A AS (SELECT ID FROM dbo.B) SELECT ID FROM A;", READ_B, ()),
    "cte over the table of that name": (
        "WITH A AS (SELECT ID FROM dbo.A) SELECT ID FROM A;",
        READ_A,
        (),
    ),
    "qualified table beside a cte": (
        "WITH A AS (SELECT ID FROM dbo.B) SELECT x.ID FROM A x JOIN dbo.A y ON y.ID = x.ID;",
        BOTH,
        (),
    ),
    "cte ends with its statement": (
        "WITH A AS (SELECT ID FROM dbo.B) SELECT ID FROM A;\nSELECT Val FROM A;",
        BOTH,
        (),
    ),
    "alias with the name of a table": ("SELECT B.ID FROM dbo.A AS B;", READ_A, ()),
    "table variable": (
        "DECLARE @A TABLE (ID int); INSERT @A SELECT ID FROM dbo.B; SELECT ID FROM @A;",
        READ_B,
        (),
    ),
    "temp table": (
        "CREATE TABLE #A (ID int); INSERT #A SELECT ID FROM dbo.B; SELECT ID FROM tempdb..#A;",
        READ_B,
        (),
    ),
    "names in text": ("SELECT 'SELECT 1 FROM dbo.A' AS a; /* FROM dbo.B */ -- FROM dbo.B", (), ()),
    # Writes.
    "insert": ("INSERT INTO dbo.A (ID, Name) SELECT ID, 'x' FROM dbo.B;", READ_B, READ_A),
    "insert without into": ("INSERT dbo.A (ID, Name) VALUES (1, 'x');", (), READ_A),
    "update": ("UPDATE dbo.A SET Val = (SELECT MAX(ID) FROM dbo.B);", READ_B, READ_A),
    "delete": (
        "DELETE FROM dbo.A WHERE EXISTS (SELECT 1 FROM dbo.B WHERE AID = 1);",
        READ_B,
        READ_A,
    ),
    "truncate": ("TRUNCATE TABLE dbo.A;", (), READ_A),
    "merge": (
        "MERGE INTO dbo.A AS t USING dbo.B AS s ON s.AID = t.ID WHEN MATCHED THEN "
        "UPDATE SET Val = s.ID WHEN NOT MATCHED THEN INSERT (ID, Name) VALUES (s.ID, 'x');",
        READ_B,
        READ_A,
    ),
    "select into a table": ("SELECT ID INTO dbo.New FROM dbo.B;", READ_B, ("Db.dbo.New",)),
    "output into": (
        "INSERT INTO dbo.A (ID, Name) OUTPUT inserted.ID INTO dbo.B (ID) VALUES (1, 'x');",
        (),
        BOTH,
    ),
    "alias of a temp table": (
        "SELECT ID INTO #T FROM dbo.A; UPDATE A SET ID = b.ID FROM #T A JOIN dbo.B b ON b.ID = 1;",
        BOTH,
        (),
    ),
}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_reads_and_writes(case: str) -> None:
    body, reads, writes = CASES[case]
    facts = proc(body)
    assert (facts.reads, facts.writes) == (reads, writes)
    assert facts.parse_status == "complete", facts.review


# The target is found through its alias or CTE. Whether it also counts as read is left open.
TARGETS = {
    "update alias": "UPDATE x SET Val = b.ID FROM dbo.A x JOIN dbo.B b ON b.AID = x.ID;",
    "update table with alias": "UPDATE dbo.A SET Val = b.ID FROM dbo.A x JOIN dbo.B b ON b.ID = 1;",
    "delete alias": "DELETE x FROM dbo.A AS x JOIN dbo.B b ON b.AID = x.ID;",
    "delete from alias": "DELETE FROM x FROM dbo.A x INNER JOIN dbo.B b ON b.AID = x.ID;",
    "update cte": (
        "WITH c AS (SELECT a.Val FROM dbo.A a JOIN dbo.B b ON b.AID = a.ID) UPDATE c SET Val = 1;"
    ),
}


@pytest.mark.parametrize("case", TARGETS)
def test_target_behind_an_alias(case: str) -> None:
    facts = proc(TARGETS[case])
    assert "Db.dbo.B" in facts.reads
    assert "Db.dbo.A" in facts.writes
    assert all(table in BOTH for table in (*facts.reads, *facts.writes)), "an alias is no table"


def test_delete_duplicates_through_a_cte() -> None:
    body = """
    WITH d AS (SELECT ROW_NUMBER() OVER (PARTITION BY Name ORDER BY ID) AS n FROM dbo.A)
    DELETE FROM d WHERE n > 1;
    """
    assert proc(body).writes == READ_A


# --- names ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "full"),
    [
        ("dbo.A", "Db.dbo.A"),
        ("A", "Db.dbo.A"),
        ("[dbo].[A]", "Db.dbo.A"),
        ('"dbo"."A"', "Db.dbo.A"),
        ("DBO.a", "Db.dbo.A"),
        ("Db.dbo.A", "Db.dbo.A"),
        ("DB..A", "Db.dbo.A"),
        ("dbo . A", "Db.dbo.A"),
        ("Other.dbo.T", "Other.dbo.T"),
        ("[Other]..T", "Other.dbo.T"),
        ("sales.Orders", "Db.sales.Orders"),
        ("dbo.[order lines]", "Db.dbo.order lines"),
        ("dbo.Missing", "Db.dbo.Missing"),
    ],
)
def test_table_names_are_complete(written: str, full: str) -> None:
    facts = view(f"SELECT COUNT(*) AS n FROM {written}")  # noqa: S608 - no database here
    assert facts.reads == (full,)


def test_names_are_resolved_in_the_database_of_the_object() -> None:
    texts = ("CREATE TABLE dbo.T (ID int NOT NULL)", "CREATE VIEW dbo.X AS SELECT ID FROM dbo.T")
    catalog = SchemaCatalog(Definition(db, text) for db in ("One", "Two") for text in texts)
    assert catalog.modules == ["One.dbo.X", "Two.dbo.X"]
    assert catalog.analyze("One.dbo.X").reads == ("One.dbo.T",)
    assert catalog.analyze("Two.dbo.X").reads == ("Two.dbo.T",)


def test_a_view_of_another_database() -> None:
    catalog = SchemaCatalog(
        [
            Definition("One", "CREATE TABLE dbo.T (ID int NOT NULL)"),
            Definition("One", "CREATE VIEW dbo.V AS SELECT ID FROM dbo.T"),
            Definition("Two", "CREATE VIEW dbo.X AS SELECT v.ID FROM One.dbo.V v"),
        ]
    )
    facts = catalog.analyze("Two.dbo.X")
    assert (facts.reads, facts.depends_on) == (("One.dbo.T",), ("One.dbo.V",))


# --- objects that use other objects --------------------------------------------------------------

V1 = "CREATE VIEW dbo.V1 AS SELECT ID, Val FROM dbo.A"
V2 = "CREATE VIEW dbo.V2 AS SELECT v.ID, b.Amt FROM dbo.V1 v JOIN dbo.B b ON b.AID = v.ID"


def test_reads_go_through_views() -> None:
    facts = view("SELECT ID FROM dbo.V2", V1, V2)
    assert facts.reads == BOTH, "base tables only, never the view itself"
    assert "Db.dbo.V2" in facts.depends_on
    assert set(facts.depends_on) <= {"Db.dbo.V1", "Db.dbo.V2"}


def test_functions_are_dependencies() -> None:
    scalar = (
        "CREATE FUNCTION dbo.fn_Max (@n int) RETURNS int AS BEGIN\n"
        "DECLARE @r int; SELECT @r = MAX(Val) FROM dbo.A; RETURN @r; END"
    )
    table = "CREATE FUNCTION dbo.fn_Lines () RETURNS TABLE AS RETURN SELECT Amt FROM dbo.B"
    facts = view("SELECT dbo.fn_Max(1) AS m, l.Amt FROM dbo.fn_Lines() l", scalar, table)
    assert facts.depends_on == ("Db.dbo.fn_Lines", "Db.dbo.fn_Max")
    assert facts.reads == BOTH


def test_a_function_that_fills_a_table_variable_writes_nothing() -> None:
    facts = analyze(
        A,
        "CREATE FUNCTION dbo.X (@n int) RETURNS @r TABLE (ID int) AS BEGIN\n"
        "INSERT INTO @r SELECT ID FROM dbo.A; RETURN; END",
    )
    assert (facts.type, facts.reads, facts.writes) == ("function", READ_A, ())


def test_called_procedures_are_dependencies() -> None:
    called = "CREATE PROCEDURE dbo.p AS SELECT ID FROM dbo.A"
    facts = proc("DECLARE @rc int; INSERT INTO #T EXEC dbo.p; EXEC @rc = dbo.P;", called)
    assert facts.depends_on == ("Db.dbo.p",)


def test_system_procedures_and_functions_are_no_dependencies() -> None:
    facts = proc("EXEC sp_executesql N'SELECT 1'; SELECT ISNULL(MAX(ID), 0) AS m FROM dbo.A;")
    assert (facts.depends_on, facts.reads) == ((), READ_A)


def test_views_that_use_each_other_do_not_hang() -> None:
    facts = view("SELECT ID FROM dbo.Y", "CREATE VIEW dbo.Y AS SELECT ID FROM dbo.X")
    assert facts.depends_on


# --- columns -------------------------------------------------------------------------------------

COLUMNS = {
    "every clause counts": (
        "SELECT a.ID FROM dbo.A a JOIN dbo.B b ON b.AID = a.ID WHERE b.Amt > 0 ORDER BY a.Name",
        "A.ID A.Name B.AID B.Amt",
    ),
    "names without a table": ("SELECT Name, Amt FROM dbo.A, dbo.B", "A.Name B.Amt"),
    "star": ("SELECT * FROM dbo.A", "A.ID A.Name A.Val"),
    "star of one table": ("SELECT b.*, a.Val FROM dbo.A a, dbo.B b", "A.Val B.AID B.Amt B.ID"),
    "through a subquery": ("SELECT s.n FROM (SELECT Name AS n FROM dbo.A) s", "A.Name"),
    "through a cte": ("WITH c AS (SELECT Val AS v FROM dbo.A) SELECT v FROM c", "A.Val"),
    "through a temp table": (
        "SELECT ID AS k INTO #T FROM dbo.A; SELECT t.k, b.Amt FROM #T t JOIN dbo.B b ON b.ID = t.k",
        "A.ID B.Amt B.ID",
    ),
    "case as defined": ("SELECT a.NAME FROM dbo.A a", "A.Name"),
    "outer table in a subquery": (
        "SELECT 1 AS x FROM dbo.A WHERE EXISTS (SELECT 1 FROM dbo.B WHERE AID = Val)",
        "A.Val B.AID",
    ),
    "aliases are no columns": (
        "SELECT ID AS shown FROM dbo.A ORDER BY shown",
        "A.ID",
    ),
}


@pytest.mark.parametrize("case", COLUMNS)
def test_used_columns(case: str) -> None:
    body, expected = COLUMNS[case]
    assert list(proc(body).columns) == expected.split()


def test_columns_outside_dbo_name_their_schema() -> None:
    orders = "CREATE TABLE sales.Orders (ID int NOT NULL)"
    facts = view("SELECT o.ID FROM sales.Orders o", orders)
    assert facts.columns == ("sales.Orders.ID",)


# --- the demo estate -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", OBJECTS)
def test_lineage_of_the_estate(name: str) -> None:
    facts, expected = estate().analyze(name), OBJECTS[name]
    assert list(facts.reads) == full_names(name, expected.reads)
    assert list(facts.writes) == full_names(name, expected.writes)
    assert facts.depends_on == expected.depends_on
    # Columns of a written table are left open: the statement names them, but does not read them.
    read = [c for c in facts.columns if c.partition(".")[0] not in expected.writes]
    assert read == expected_columns(name)
