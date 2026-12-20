"""T-SQL is cut into single statements, with or without semicolons (SPEC 6.3).

sqlglot reads a procedure wrongly without an error, so everything else depends on this step.
"""

from __future__ import annotations

import pytest
from estate_table import STATEMENTS, source_file
from tsql_support import flat, kinds

from harness.core.sql.tsql import split_statements


def test_the_trap_of_usp_export_top_products() -> None:
    """`IF` without BEGIN owns one statement only. The queries after it always run."""
    sql = """
    IF OBJECT_ID('tempdb..#Sales') IS NOT NULL DROP TABLE #Sales;
    IF OBJECT_ID('tempdb..#Returns') IS NOT NULL DROP TABLE #Returns

    SELECT l.ProductID INTO #Sales FROM dbo.SalesOrderLine l
    SELECT ProductID FROM #Sales
    """
    statements = split_statements(sql)
    assert [(s.kind, s.line, flat(s)) for s in statements] == [
        ("IF", 2, "IF OBJECT_ID('tempdb..#Sales') IS NOT NULL"),
        ("DROP", 2, "DROP TABLE #Sales"),
        ("IF", 3, "IF OBJECT_ID('tempdb..#Returns') IS NOT NULL"),
        ("DROP", 3, "DROP TABLE #Returns"),
        ("SELECT", 5, "SELECT l.ProductID INTO #Sales FROM dbo.SalesOrderLine l"),
        ("SELECT", 6, "SELECT ProductID FROM #Sales"),
    ]


# Statement kinds by hand. None of these has a semicolon unless T-SQL asks for one.
SPLITS = {
    "nothing": ("", ""),
    "only terminators": (";;\n;", ""),
    "only comments": ("-- SELECT 1\n/* DELETE FROM t */", ""),
    "no semicolons": (
        "SET NOCOUNT ON DECLARE @a int SET @a = 1 SELECT @a PRINT 'x' RETURN",
        "SET, DECLARE, SET, SELECT, PRINT, RETURN",
    ),
    "lower case": ("set nocount on select 1 execute dbo.p", "SET, SELECT, EXEC"),
    "set options": (
        "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED SET ROWCOUNT 0 SELECT 1",
        "SET, SET, SELECT",
    ),
    "identity insert": ("SET IDENTITY_INSERT t ON INSERT t (a) VALUES (1)", "SET, INSERT"),
    "cte": (
        ";WITH c AS (SELECT 1 AS a), d AS (SELECT a FROM c) SELECT a FROM d SELECT 2",
        "SELECT, SELECT",
    ),
    "cte insert": ("WITH c AS (SELECT 1 AS a) INSERT INTO t SELECT a FROM c", "INSERT"),
    "cte update": ("WITH c AS (SELECT a FROM t) UPDATE c SET a = 1 SELECT 1", "UPDATE, SELECT"),
    "cte delete": ("WITH c AS (SELECT a FROM t) DELETE FROM c WHERE a = 1", "DELETE"),
    "cte merge": (
        "WITH c AS (SELECT 1 AS a) MERGE t USING c ON t.a = c.a WHEN MATCHED THEN DELETE;",
        "MERGE",
    ),
    "if else": ("IF @a = 1 SELECT 1 ELSE SELECT 2 SELECT 3", "IF, SELECT, ELSE, SELECT, SELECT"),
    "else if": (
        "IF @a = 1 SELECT 1 ELSE IF @a = 2 SELECT 2 ELSE SELECT 3",
        "IF, SELECT, ELSE, IF, SELECT, ELSE, SELECT",
    ),
    "if with blocks": (
        "IF @a = 1 BEGIN SELECT 1 SELECT 2 END ELSE BEGIN SELECT 3 END SELECT 4",
        "IF, BEGIN, SELECT, SELECT, END, ELSE, BEGIN, SELECT, END, SELECT",
    ),
    "query in a condition": (
        "IF EXISTS (SELECT 1 FROM t) SELECT 2 IF (SELECT COUNT(*) FROM t) > 0 PRINT 'x'",
        "IF, SELECT, IF, PRINT",
    ),
    "while": (
        "WHILE @i < 3 SET @i = @i + 1 SELECT @i WHILE 1 = 1 BEGIN BREAK CONTINUE END",
        "WHILE, SET, SELECT, WHILE, BEGIN, BREAK, CONTINUE, END",
    ),
    "early return": ("IF @a IS NULL RETURN -1 SELECT 1", "IF, RETURN, SELECT"),
    "bare return": ("RETURN\nSELECT 1", "RETURN, SELECT"),
    "insert select": (
        "INSERT INTO t (a) SELECT a FROM s SELECT a FROM t",
        "INSERT, SELECT",
    ),
    "insert values": ("INSERT t VALUES (1), (2) SELECT 1", "INSERT, SELECT"),
    "insert defaults": ("INSERT INTO t DEFAULT VALUES SELECT 1", "INSERT, SELECT"),
    "insert exec": ("INSERT INTO #t (a) EXEC dbo.p @x = 1 SELECT a FROM #t", "INSERT, SELECT"),
    "insert output": (
        "INSERT INTO t (a) OUTPUT inserted.a INTO @o SELECT 1 SELECT a FROM @o",
        "INSERT, SELECT",
    ),
    "insert union": ("INSERT t SELECT 1 UNION ALL SELECT 2 SELECT 3", "INSERT, SELECT"),
    "set operators": (
        "SELECT 1 UNION ALL SELECT 2 UNION SELECT 3 SELECT 4 EXCEPT SELECT 5 INTERSECT SELECT 6",
        "SELECT, SELECT",
    ),
    "query in parentheses": ("(SELECT 1) UNION ALL (SELECT 2)", "SELECT"),
    "update set": (
        "UPDATE x SET a = 1, b = 2 FROM t x JOIN s ON s.a = x.a WHERE x.b = 3 SET @a = 1",
        "UPDATE, SET",
    ),
    "delete": ("DELETE FROM t WHERE a IN (SELECT a FROM s) DELETE s", "DELETE, DELETE"),
    "merge": (
        "MERGE INTO t USING s ON s.a = t.a WHEN MATCHED AND s.b = 1 THEN UPDATE SET b = s.b "
        "WHEN NOT MATCHED THEN INSERT (a, b) VALUES (s.a, s.b) "
        "WHEN NOT MATCHED BY SOURCE THEN DELETE OUTPUT $action; SELECT 1",
        "MERGE, SELECT",
    ),
    "case in a block": (
        "BEGIN SELECT CASE WHEN a = 1 THEN CASE b WHEN 1 THEN 2 END ELSE 3 END AS x FROM t END",
        "BEGIN, SELECT, END",
    ),
    "case in an assignment": (
        "SET @x = CASE WHEN @a = 1 THEN 1 ELSE 2 END SET @y = 1",
        "SET, SET",
    ),
    "nested blocks": ("BEGIN BEGIN SELECT 1 END END", "BEGIN, BEGIN, SELECT, END, END"),
    "try catch": (
        # T-SQL asks for a semicolon before THROW.
        "BEGIN TRY SELECT 1 END TRY BEGIN CATCH PRINT ERROR_MESSAGE(); THROW END CATCH SELECT 2",
        "BEGIN TRY, SELECT, END TRY, BEGIN CATCH, PRINT, THROW, END CATCH, SELECT",
    ),
    "throw with arguments": ("THROW 50001, 'no rows', 1; SELECT 1", "THROW, SELECT"),
    "raiserror": ("RAISERROR('x', 16, 1) WITH NOWAIT SELECT 1", "RAISERROR, SELECT"),
    "transactions": (
        "BEGIN TRAN SAVE TRANSACTION p ROLLBACK TRAN p COMMIT BEGIN TRANSACTION COMMIT TRANSACTION",
        "BEGIN TRANSACTION, SAVE, ROLLBACK, COMMIT, BEGIN TRANSACTION, COMMIT",
    ),
    "cursor": (
        "DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT a FROM t ORDER BY a OPEN c "
        "FETCH NEXT FROM c INTO @a CLOSE c DEALLOCATE c SELECT 1",
        "DECLARE, OPEN, FETCH, CLOSE, DEALLOCATE, SELECT",
    ),
    "cursor for update": (
        "DECLARE c CURSOR FOR SELECT a FROM t FOR UPDATE OF a OPEN c",
        "DECLARE, OPEN",
    ),
    "cursor variable": ("SET @c = CURSOR FOR SELECT a FROM t OPEN @c", "SET, OPEN"),
    "declare": (
        "DECLARE @a int = (SELECT 1), @b int = 2 DECLARE @t TABLE (a int) INSERT @t SELECT 1",
        "DECLARE, DECLARE, INSERT",
    ),
    "drop if exists": ("DROP TABLE IF EXISTS #a, #b SELECT 1", "DROP, SELECT"),
    "truncate": ("TRUNCATE TABLE t SELECT 1", "TRUNCATE, SELECT"),
    "create table": (
        "CREATE TABLE #t (a int REFERENCES s (a) ON DELETE SET NULL ON UPDATE CASCADE) SELECT 1",
        "CREATE, SELECT",
    ),
    "alter table": (
        "ALTER TABLE #t ADD b int ALTER TABLE #t DROP COLUMN a SELECT 1",
        "ALTER, ALTER, SELECT",
    ),
    "create index": ("CREATE INDEX ix ON #t (a) WITH (ONLINE = OFF) SELECT 1", "CREATE, SELECT"),
    "offset fetch": (
        "SELECT a FROM t ORDER BY a OFFSET 10 ROWS FETCH NEXT 5 ROWS ONLY SELECT 1",
        "SELECT, SELECT",
    ),
    "table hints": (
        "SELECT a FROM t WITH (NOLOCK) SELECT b FROM s (NOLOCK) SELECT 3",
        "SELECT, SELECT, SELECT",
    ),
    "with inside a query": (
        "SELECT TOP (5) WITH TIES a FROM t GROUP BY a WITH ROLLUP ORDER BY a SELECT 1",
        "SELECT, SELECT",
    ),
    "openjson with": ("SELECT a FROM OPENJSON(@j) WITH (a int '$.a') SELECT 1", "SELECT, SELECT"),
    "query hints": (
        "SELECT a FROM t OPTION (RECOMPILE) SELECT a FROM t FOR XML PATH('') SELECT 1",
        "SELECT, SELECT, SELECT",
    ),
    "select into": ("SELECT a INTO #x FROM t SELECT a FROM #x", "SELECT, SELECT"),
    "apply": (
        "SELECT t.a FROM t CROSS APPLY (SELECT TOP 1 b FROM s WHERE s.a = t.a) x SELECT 1",
        "SELECT, SELECT",
    ),
    "exec": (
        "EXEC dbo.p @a = 1, @b = @c OUTPUT EXEC @rc = dbo.q EXECUTE (@sql) EXEC sp_executesql @sql",
        "EXEC, EXEC, EXEC, EXEC",
    ),
    "goto": ("IF @@ERROR <> 0 GOTO failed SELECT 1", "IF, GOTO, SELECT"),
    "keyword in a string": ("PRINT 'it''s END; SELECT 1' SELECT 2", "PRINT, SELECT"),
    "keyword in a unicode string": ("SET @s = N'SELECT 1; DELETE t' EXEC (@s)", "SET, EXEC"),
    "comment signs in a string": ("SELECT '--', '/*' SELECT '*/'", "SELECT, SELECT"),
    "keyword in brackets": (
        "SELECT t.[end], [select] AS [drop ]] table] FROM [from;] t SELECT 1",
        "SELECT, SELECT",
    ),
    "keyword in double quotes": ('SELECT "begin", "a;b" FROM "update" SELECT 1', "SELECT, SELECT"),
    "keyword in comments": (
        "SELECT 1 -- ; SELECT 'a\n /* DELETE /* nested */ ; UPDATE t */ , 2 AS b SELECT 3",
        "SELECT, SELECT",
    ),
    "names that hold keywords": (
        "SET @begin = @@FETCH_STATUS SELECT end_date, t.selected, #drop.x FROM #drop, t",
        "SET, SELECT",
    ),
}


@pytest.mark.parametrize("case", SPLITS)
def test_statement_kinds(case: str) -> None:
    sql, expected = SPLITS[case]
    assert kinds(sql) == [kind for kind in expected.split(", ") if kind]


def test_text_has_no_terminator_and_only_its_own_tokens() -> None:
    statements = split_statements("SELECT 1 AS a ;\nUPDATE t\nSET a = 1\nWHERE b = 2;;SELECT 3")
    assert [flat(s) for s in statements] == [
        "SELECT 1 AS a",
        "UPDATE t SET a = 1 WHERE b = 2",
        "SELECT 3",
    ]


def test_if_and_while_hold_only_the_condition() -> None:
    sql = "IF (@a = 1 OR EXISTS (SELECT 1 FROM t))\nBEGIN\nWHILE @@FETCH_STATUS = 0 FETCH c\nEND"
    assert [(s.kind, flat(s)) for s in split_statements(sql)] == [
        ("IF", "IF (@a = 1 OR EXISTS (SELECT 1 FROM t))"),
        ("BEGIN", "BEGIN"),
        ("WHILE", "WHILE @@FETCH_STATUS = 0"),
        ("FETCH", "FETCH c"),
        ("END", "END"),
    ]


def test_a_cte_stays_with_its_statement() -> None:
    (statement,) = split_statements(";WITH c AS (SELECT 1 AS a)\nSELECT a FROM c;")
    assert flat(statement) == "WITH c AS (SELECT 1 AS a) SELECT a FROM c"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_lines_count_comments_strings_and_blank_lines(newline: str) -> None:
    sql = newline.join(
        ["-- one", "/* two", "three */", "SELECT 'four", "five'", "", "  /* x */ SELECT", "8"]
    )
    assert [(s.kind, s.line) for s in split_statements(sql)] == [("SELECT", 4), ("SELECT", 7)]


@pytest.mark.parametrize("name", STATEMENTS)
def test_every_statement_of_the_estate(name: str) -> None:
    """Kinds and lines counted by hand in the file. The header before the body is blanked out."""
    first, expected = STATEMENTS[name]
    lines = source_file(name).read_text(encoding="utf-8").splitlines()
    body = "\n" * (first - 1) + "\n".join(lines[first - 1 :])
    found = [f"{statement.kind} {statement.line}" for statement in split_statements(body)]
    assert found == expected.split(", ")
