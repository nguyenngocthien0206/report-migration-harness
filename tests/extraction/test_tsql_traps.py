"""T-SQL that looks like something else. A wrong answer without a note is the worst result.

Every case was found by a review of `legacy-sql-extraction` with input unlike the demo estate.
"""

from __future__ import annotations

import pytest
from tsql_support import A, B, analyze, columns_of, proc, view

from harness.core.sql.tsql import Definition, SchemaCatalog

VIEW_OF_A = "CREATE VIEW dbo.vA AS SELECT ID, Val FROM dbo.A WHERE Val > 0"
JOINED = "CREATE VIEW dbo.vAB AS SELECT a.ID, b.Amt FROM dbo.A a JOIN dbo.B b ON b.AID = a.ID"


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
