"""T-SQL that looks like something else. A wrong answer without a note is the worst result.

Every case was found by a review of `legacy-sql-extraction` with input unlike the demo estate.
"""

from __future__ import annotations

import pytest
from tsql_support import A, B, analyze, columns_of, proc, view

from harness.core.sql.tsql import Definition, SchemaCatalog

VIEW_OF_A = "CREATE VIEW dbo.vA AS SELECT ID, Val FROM dbo.A WHERE Val > 0"
JOINED = "CREATE VIEW dbo.vAB AS SELECT a.ID, b.Amt FROM dbo.A a JOIN dbo.B b ON b.AID = a.ID"


C = "CREATE TABLE dbo.C (ID int NOT NULL, BID int NULL);"
AB = "dbo.A a INNER JOIN dbo.B b ON b.AID = a.ID"


# --- sources --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "nullable"),
    [
        (f"({AB}) INNER JOIN dbo.C c ON c.BID = b.ID", (False, False, False)),
        (f"(({AB}) INNER JOIN dbo.C c ON c.BID = b.ID)", (False, False, False)),
        (f"({AB}) LEFT JOIN dbo.C c ON c.BID = b.ID", (False, False, True)),
        (f"({AB}) RIGHT JOIN dbo.C c ON c.BID = b.ID", (True, True, False)),
        (
            "dbo.A a LEFT JOIN (dbo.B b INNER JOIN dbo.C c ON c.BID = b.ID) ON b.AID = a.ID",
            (False, True, True),
        ),
        (
            "dbo.A a LEFT JOIN dbo.B b INNER JOIN dbo.C c ON c.BID = b.ID ON b.AID = a.ID",
            (False, True, True),
        ),
        (
            "((SELECT ID, AID FROM dbo.B) b INNER JOIN dbo.A a ON b.AID = a.ID), dbo.C c",
            (False, False, False),
        ),
    ],
)
def test_joins_in_parentheses(source: str, nullable: tuple[bool, ...]) -> None:
    """Microsoft Access writes them. They are no queries, so the aliases inside stay known."""
    facts = view(f"SELECT a.ID AS A, b.ID AS B, c.ID AS C FROM {source}", C)  # noqa: S608
    assert facts.reads == ("Db.dbo.A", "Db.dbo.B", "Db.dbo.C")
    assert (facts.parse_status, facts.review) == ("complete", ())
    assert tuple(column[2] for column in columns_of(facts)) == nullable


@pytest.mark.parametrize("verb", ["UPDATE a SET Val = b.Amt", "DELETE a"])
def test_a_write_to_an_alias_in_parentheses(verb: str) -> None:
    facts = proc(f"{verb} FROM ({AB})")
    assert (facts.writes, facts.reads) == (("Db.dbo.A",), ("Db.dbo.A", "Db.dbo.B"))
    assert facts.parse_status == "complete"


def test_the_rows_of_a_merge_as_a_source() -> None:
    facts = proc(
        "INSERT INTO dbo.B (ID, AID) SELECT ID, AID FROM (\n"
        "MERGE dbo.A t USING dbo.C s ON s.ID = t.ID WHEN MATCHED THEN UPDATE SET Val = 1\n"
        "OUTPUT inserted.ID, s.ID AS AID) x",
        C,
    )
    assert facts.parse_status == "partial"
    assert any("dbo.C" in note and "not followed" in note for note in facts.review)


def test_a_note_never_shows_a_text() -> None:
    """It ends up in `inventory.yaml`, and the text of a remote query can hold a password."""
    facts = proc(
        "INSERT INTO dbo.B (ID) SELECT ID FROM (MERGE dbo.A t\n"
        "USING OPENROWSET('SQLNCLI', 'UID=u;Pwd=HIDDEN', N'HIDDEN') s ON s.ID = t.ID\n"
        "WHEN MATCHED THEN DELETE OUTPUT deleted.ID) z (ID)"
    )
    assert facts.parse_status == "partial"
    assert "HIDDEN" not in " ".join(facts.review)


def test_print_uses_a_function() -> None:
    function = "CREATE FUNCTION dbo.f() RETURNS int AS BEGIN RETURN (SELECT MAX(ID) FROM dbo.B) END"
    facts = proc("PRINT dbo.f()\nPRINT 'done'", function)
    assert (facts.depends_on, facts.parse_status) == (("Db.dbo.f",), "complete")


def test_the_columns_of_a_pivot_over_a_query_are_open() -> None:
    facts = view(
        "SELECT * FROM (SELECT AID, ID, Amt FROM dbo.B) s PIVOT (SUM(Amt) FOR ID IN ([1], [2])) p"
    )
    assert facts.reads == ("Db.dbo.B",)
    assert "PIVOT or UNPIVOT: check the columns by hand." in facts.review
    assert facts.result_sets[0].columns == ()


def test_rows_made_of_columns() -> None:
    facts = view("SELECT a.ID, v.One FROM dbo.A a CROSS APPLY (VALUES (a.Val), (a.ID)) v (One)")
    assert columns_of(facts) == [("ID", "int", False), ("One", "int", True)]
    assert facts.review == ()


@pytest.mark.parametrize("function", ["CONTAINSTABLE(dbo.B, *, 'x')", "FREETEXTTABLE(B, Amt, 'x')"])
def test_a_full_text_search_reads_its_table(function: str) -> None:
    facts = view(f"SELECT a.ID FROM dbo.A a JOIN {function} k ON k.[KEY] = a.ID")  # noqa: S608
    assert facts.reads == ("Db.dbo.A", "Db.dbo.B")
    assert not any("KEY" in str(column) for column in facts.columns)


def test_check_option_is_no_part_of_the_query() -> None:
    facts = view("SELECT ID FROM dbo.A WHERE Val > 0\nWITH CHECK OPTION;")
    assert (facts.parse_status, facts.review) == ("complete", ())


def test_the_notes_of_a_used_object_name_it() -> None:
    inner = "CREATE VIEW dbo.vh AS SELECT ID, Srv.Far.dbo.f(ID) AS Q FROM Srv.Far.dbo.T"
    middle = "CREATE VIEW dbo.vm AS SELECT ID FROM dbo.vh"
    facts = view("SELECT ID FROM dbo.vm", inner, middle)
    notes = [note for note in facts.review if "linked server" in note]
    assert notes
    assert all(note.startswith("In `Db.dbo.vh`: ") for note in notes)


# --- writes ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "INSERT INTO dbo.vA (ID) SELECT ID FROM dbo.B",
        "UPDATE dbo.vA SET Val = 1",
        "UPDATE v SET Val = 1 FROM dbo.vA v",
        "DELETE FROM dbo.vA WHERE ID = 1",
        "WITH c AS (SELECT * FROM dbo.vA) DELETE FROM c",
    ],
)
def test_a_write_through_a_view_changes_its_table(body: str) -> None:
    facts = proc(body, VIEW_OF_A)
    assert facts.writes == ("Db.dbo.A",)
    assert facts.parse_status == "complete"


def test_a_write_through_a_view_of_two_tables_is_not_certain() -> None:
    facts = proc("UPDATE dbo.vAB SET Amt = 0", JOINED)
    assert facts.writes == ("Db.dbo.vAB",)
    assert facts.parse_status == "partial"
    assert any("not certain" in note for note in facts.review)


def test_a_write_to_an_object_without_definition() -> None:
    """It may be a synonym, so the table behind it is another one."""
    facts = proc("INSERT INTO dbo.Orders SELECT ID FROM dbo.A")
    assert facts.writes == ("Db.dbo.Orders",)
    assert "`Db.dbo.Orders` is not among the definitions." in facts.review
    new = proc("SELECT ID INTO dbo.New FROM dbo.A")
    assert not any("not among" in note for note in new.review)


def test_bulk_insert_writes_its_table() -> None:
    facts = proc("BULK INSERT dbo.A FROM 'c:\\x.csv' WITH (FIRSTROW = 2)\nSELECT ID FROM dbo.B")
    assert (facts.writes, facts.reads) == (("Db.dbo.A",), ("Db.dbo.B",))
    assert "Line 3: BULK INSERT loads a file." in facts.review


def test_update_statistics_writes_nothing() -> None:
    facts = proc("UPDATE STATISTICS dbo.A; SELECT ID FROM dbo.A")
    assert (facts.writes, facts.reads) == ((), ("Db.dbo.A",))
    assert len(facts.result_sets) == 1


def test_switch_moves_rows_into_the_other_table() -> None:
    facts = proc("ALTER TABLE dbo.B SWITCH PARTITION 2 TO dbo.A PARTITION 2")
    assert (facts.writes, facts.reads) == (("Db.dbo.A",), ("Db.dbo.B",))


def test_a_rename_is_not_followed() -> None:
    facts = proc("EXEC sp_rename 'dbo.A', 'A_old'")
    assert facts.parse_status == "partial"


def test_a_numbered_row_of_a_cte_is_known() -> None:
    facts = proc(
        "WITH c AS (SELECT ID, ROW_NUMBER() OVER (PARTITION BY Name ORDER BY ID) AS rn FROM dbo.A)"
        "\nDELETE FROM c WHERE rn > 1"
    )
    assert (facts.writes, facts.review) == (("Db.dbo.A",), ())


# --- other servers and databases ------------------------------------------------------------------

SOURCE = "OPENDATASOURCE('SQLNCLI', 'Data Source=x;User ID=u;Password=p').Far.dbo.Orders"


def test_a_data_source_is_another_server() -> None:
    facts = proc(f"SELECT o.ID FROM {SOURCE} o JOIN dbo.A a ON a.ID = o.ID")  # noqa: S608
    assert facts.reads == ("Db.dbo.A", "OPENDATASOURCE.Far.dbo.Orders")
    assert facts.features["linked_servers"] == ["OPENDATASOURCE (line 3)"]
    assert any("password" in note for note in facts.review)
    assert "Password=p" not in " ".join(facts.review)


@pytest.mark.parametrize(
    ("target", "written"),
    [
        (SOURCE, "OPENDATASOURCE.Far.dbo.Orders"),
        ("OPENQUERY(FARSRV, 'SELECT ID FROM t')", "FARSRV.OPENQUERY"),
    ],
)
def test_an_insert_into_another_server(target: str, written: str) -> None:
    facts = proc(f"INSERT INTO {target} (ID) SELECT ID FROM dbo.A")  # noqa: S608
    assert facts.writes == (written,)
    assert facts.features["linked_servers"]
    assert any("linked server" in note for note in facts.review)


def test_a_table_in_tempdb_is_read() -> None:
    facts = view("SELECT s.ID FROM tempdb.dbo.Stage s JOIN dbo.A a ON a.ID = s.ID")
    assert facts.reads == ("Db.dbo.A", "tempdb.dbo.Stage")
    assert view("SELECT name FROM sys.objects").reads == ()


def test_a_missing_procedure_with_a_system_prefix() -> None:
    mine = proc("EXEC dbo.sp_LoadAll")
    assert (mine.parse_status, mine.depends_on) == ("partial", ("Db.dbo.sp_LoadAll",))
    system = proc("EXEC msdb.dbo.sp_send_dbmail @subject = 'x'")
    assert (system.parse_status, system.depends_on) == ("complete", ())


# --- result sets ----------------------------------------------------------------------------------


def test_a_branch_that_returns_excludes_the_rest() -> None:
    same = "IF @x = 1 BEGIN SELECT ID FROM dbo.A; RETURN; END\nSELECT ID FROM dbo.B"
    facts = proc(same, parameters="@x int")
    assert (len(facts.result_sets), facts.review) == (1, ())
    other = "IF @x = 1 BEGIN SELECT ID FROM dbo.A; RETURN; END\nSELECT Amt FROM dbo.B"
    facts = proc(other, parameters="@x int")
    assert "The columns of the result depend on a condition." in facts.review


def test_both_branches_of_an_inner_if_return() -> None:
    inner = (
        "IF @y = 1 BEGIN SELECT ID FROM dbo.A; RETURN END\n"
        "ELSE BEGIN SELECT ID FROM dbo.B; RETURN END"
    )
    facts = proc(f"IF @x = 1 BEGIN {inner} END\nSELECT ID FROM dbo.A", parameters="@x int, @y int")
    assert (len(facts.result_sets), facts.review) == (1, ())


def test_rows_after_a_branch_without_return_are_a_second_result() -> None:
    facts = proc(
        "IF @x = 1 BEGIN SELECT ID FROM dbo.A; END\nSELECT ID FROM dbo.B", parameters="@x int"
    )
    assert len(facts.result_sets) == 2


def test_the_rows_of_a_catch_are_no_result_set() -> None:
    facts = proc(
        "BEGIN TRY\nSELECT ID FROM dbo.A;\nEND TRY\n"
        "BEGIN CATCH\nSELECT ERROR_NUMBER() AS Nr, ERROR_MESSAGE() AS Text;\nEND CATCH"
    )
    assert [column[0] for column in columns_of(facts)] == ["ID"]
    assert "Line 7: CATCH returns rows about an error." in facts.review


@pytest.mark.parametrize(
    ("query", "kind"),
    [
        # Answers of SQL Server 2019, 2026-12-20.
        ("(SELECT ',' + x.Name FROM dbo.A x FOR XML PATH(''))", "nvarchar(max)"),
        ("STUFF((SELECT ',' + x.Name FROM dbo.A x FOR XML PATH('')), 1, 1, '')", "nvarchar(max)"),
        ("(SELECT x.Name FROM dbo.A x FOR XML PATH(''), TYPE)", "xml"),
        ("(SELECT x.Name FROM dbo.A x FOR JSON PATH)", "nvarchar(max)"),
    ],
)
def test_rows_as_one_text(query: str, kind: str) -> None:
    facts = view(f"SELECT b.ID, {query} AS Names FROM dbo.B b")  # noqa: S608
    assert columns_of(facts)[1] == ("Names", kind, True)
    assert "Db.dbo.A" in facts.reads


# --- files with several objects -------------------------------------------------------------------


def test_every_object_of_a_file_is_read() -> None:
    text = f"{A}\n{B}\nGO\n{VIEW_OF_A}\nGO\nSET NOCOUNT ON\nGO\n{JOINED}\nGO\n"
    catalog = SchemaCatalog([Definition("Db", text)])
    assert catalog.modules == ["Db.dbo.vA", "Db.dbo.vAB"]
    assert catalog.analyze("Db.dbo.vAB").reads == ("Db.dbo.A", "Db.dbo.B")
    assert catalog.definition("Db.dbo.vA").text == f"{VIEW_OF_A}\n"
    assert (catalog.unread, catalog.repeated) == ([], [])


def test_the_last_version_in_a_file_counts() -> None:
    """Scripts often create a stub, and change it with ALTER."""
    stub = "CREATE VIEW dbo.X AS SELECT 1 AS One\nGO\nALTER VIEW dbo.X AS SELECT ID FROM dbo.A"
    assert analyze(A, stub).reads == ("Db.dbo.A",)


def test_a_constraint_after_a_table_is_no_new_table() -> None:
    text = f"{A}\nGO\nALTER TABLE dbo.A ADD CONSTRAINT c UNIQUE (ID)\nGO\n"
    facts = analyze(text, "CREATE VIEW dbo.X AS SELECT ID FROM dbo.A")
    assert columns_of(facts) == [("ID", "int", False)]
