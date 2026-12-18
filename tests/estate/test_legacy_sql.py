"""The scripted T-SQL of the legacy servers holds every quirk of SPEC 15.5 where the spec says.

Solved when (legacy-estate): every quirk in SPEC 15.5 exists in the generated SQL or workbook at
the stated location. The checks look at the parsed statements, so a rule that only survives in a
comment does not count. Whether the T-SQL computes the right numbers is tested on SQL Server.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import sqlglot
from estate_support import (
    DATABASE_QUIRKS,
    ROOT,
    SQL_SERVER,
    readme_extra_objects,
    readme_results,
    readme_tables,
)
from sqlglot import exp
from sqlglot.optimizer.scope import walk_in_scope

from estate.catalog import REPORTS

KINDS = {"views": "VIEW", "procedures": "PROCEDURE", "functions": "FUNCTION", "tables": "TABLE"}


def object_file(database: str, name: str) -> Path:
    found = sorted((SQL_SERVER / database).glob(f"*/dbo.{name}.sql"))
    assert len(found) == 1, f"expected one file for {database}.dbo.{name}, found {found}"
    return found[0]


def without_comments(text: str) -> str:
    return re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)


class SqlObject:
    """The parsed statements of one file."""

    def __init__(self, database: str, name: str) -> None:
        self.path = object_file(database, name)
        self.text = without_comments(self.path.read_text(encoding="utf-8"))
        batches = re.split(r"^\s*GO\s*$", self.text, flags=re.M | re.I)
        parsed = [s for batch in batches for s in sqlglot.parse(batch, read="tsql")]
        self.statements = [statement for statement in parsed if statement is not None]

    def all[E: exp.Expr](self, *kinds: type[E]) -> list[E]:
        return [node for statement in self.statements for node in statement.find_all(*kinds)]

    def create(self) -> exp.Create:
        """The statement that creates the object itself, always the first one."""
        creates = [s for s in self.statements if isinstance(s, exp.Create)]
        assert creates, f"{self.path} creates nothing"
        return creates[0]

    def tables(self) -> set[str]:
        return {table.name for table in self.all(exp.Table)}

    def result(self) -> exp.Query:
        """The query that returns rows: the last one that is not a part of another statement."""
        queries = [
            query
            for query in self.all(exp.Select, exp.Union)
            if not query.args.get("into")
            and not query.find_ancestor(
                exp.Query, exp.CTE, exp.Insert, exp.Subquery, exp.Delete, exp.Update, exp.Set
            )
        ]
        assert queries, f"{self.path} returns no rows"
        return queries[-1]

    def selects_from(self, table: str) -> list[exp.Select]:
        """Queries that read a table directly, not through a subquery."""
        return [
            query
            for query in self.all(exp.Select)
            if table in {t.name for t in walk_in_scope(query) if isinstance(t, exp.Table)}
        ]


@functools.cache
def sql_object(database: str, name: str) -> SqlObject:
    return SqlObject(database, name)


# --- helpers for the quirk checks ---------------------------------------------------------------


def columns(node: exp.Expr) -> set[str]:
    return {column.name for column in node.find_all(exp.Column)}


def parameters(node: exp.Expr) -> set[str]:
    return {parameter.name for parameter in node.find_all(exp.Parameter)}


def strings(node: exp.Expr) -> set[str]:
    return {literal.name for literal in node.find_all(exp.Literal) if literal.is_string}


def numbers(node: exp.Expr) -> set[float]:
    literals = [literal for literal in node.find_all(exp.Literal) if not literal.is_string]
    return {float(literal.name) for literal in literals}


COMPARISONS = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.In, exp.Between)


def comparisons(source: SqlObject, column: str) -> Iterator[exp.Expr]:
    """Comparisons that mention a column, outside the select list aliases."""
    return (node for node in source.all(*COMPARISONS) if column in columns(node))


def excluded(source: SqlObject, column: str) -> set[str]:
    """Values that a column must not have: `<> 'C'` or `NOT IN ('C')`."""
    found = set()
    for node in comparisons(source, column):
        if isinstance(node, exp.NEQ) or isinstance(node.parent, exp.Not):
            found |= strings(node)
    return found


def required(source: SqlObject, column: str) -> set[str]:
    """Values that a column must have: `= 'F'` or `IN ('F', 'P')`."""
    found = set()
    for node in comparisons(source, column):
        if isinstance(node, exp.EQ | exp.In) and not isinstance(node.parent, exp.Not):
            found |= strings(node)
    return found


def day_window(source: SqlObject, column: str, size: int) -> bool:
    """A comparison with the column and a shift, or a difference, of exactly `size` days."""
    for node in comparisons(source, column):
        shifts = list(node.find_all(exp.DateAdd, exp.DateSub, exp.TsOrDsAdd))
        if any(size in numbers(s.expression) and s.text("unit").upper() == "DAY" for s in shifts):
            return True
        if any(d.text("unit").upper() == "DAY" for d in node.find_all(exp.DateDiff)):
            return size in numbers(node)
    return False


def latest_first(source: SqlObject) -> bool:
    """Newest touchpoint first, and on equal times the highest id."""
    wanted = [({"TouchedAt"}, True), ({"TouchpointID"}, True)]
    return any(
        [(columns(term), bool(term.args.get("desc"))) for term in order.expressions][-2:] == wanted
        for order in source.all(exp.Order)
    )


# --- one check per quirk ------------------------------------------------------------------------


def vat(s: SqlObject) -> bool:
    return any(
        columns(node.this) == {"AmountVND"} and numbers(node.expression) == {1.1}
        for node in s.all(exp.Div)
    )


def pending(s: SqlObject) -> bool:
    wanted = required(s, "Status")
    return "P" not in excluded(s, "Status") and (not wanted or {"F", "P"} <= wanted)


def cancelled(s: SqlObject) -> bool:
    wanted = required(s, "Status")
    return "C" in excluded(s, "Status") or (bool(wanted) and "C" not in wanted)


def deleted(s: SqlObject) -> bool:
    return any(
        isinstance(node, exp.EQ) and numbers(node) == {0} for node in comparisons(s, "IsDeleted")
    )


def region_trim(s: SqlObject) -> bool:
    trims = [node for node in s.all(exp.Trim) if columns(node) == {"RegionCode"}]
    grouped = [g for g in s.all(exp.Group) if any(t.find_ancestor(exp.Group) is g for t in trims)]
    return bool(grouped) and any(node.find_ancestor(exp.Alias) for node in trims)


def return_date(s: SqlObject) -> bool:
    """The query on returns filters by `ReturnDate` alone, the one on sales by `OrderDate`."""

    def dates(table: str) -> list[set[str]]:
        found = [columns(q.args["where"]) for q in s.selects_from(table) if q.args.get("where")]
        return [names & {"ReturnDate", "OrderDate"} for names in found]

    bounds = set().union(*(parameters(node) for node in comparisons(s, "ReturnDate")))
    return (
        dates("SalesReturn") == [{"ReturnDate"}]
        and {"OrderDate"} in dates("SalesOrderLine")
        and len(bounds) == 2
    )


def tie_by_code(s: SqlObject) -> bool:
    for order in s.all(exp.Order):
        terms = [(columns(o) or {o.this.name}, bool(o.args.get("desc"))) for o in order.expressions]
        if len(terms) >= 2 and terms[0][1] and terms[1] == ({"ProductCode"}, False):
            return True
    return False


def average_of_ends(s: SqlObject) -> bool:
    halves = (
        any(numbers(node.expression) == {2} for node in s.all(exp.Div))
        or any(0.5 in numbers(node) for node in s.all(exp.Mul))
        or bool(s.all(exp.Avg))
    )
    helper = any(node.name == "fn_QuarterStart" for node in s.all(exp.Anonymous))
    ends = any(isinstance(node, COMPARISONS) for node in comparisons(s, "SnapshotDate"))
    return "InventorySnapshot" in s.tables() and halves and helper and ends


def daily_actives(s: SqlObject) -> bool:
    """Rows of `UsageDaily` by days of the month, not a count of distinct subscribers."""
    distinct = any(node.find(exp.Distinct) for node in s.all(exp.Count))
    counted = any(not node.find(exp.Distinct) for node in s.all(exp.Count))
    month_length = bool(s.all(exp.LastDay, exp.DateDiff))
    return counted and not distinct and month_length and bool(s.all(exp.Div))


def no_recharge_90_days(s: SqlObject) -> bool:
    return day_window(s, "LastRechargeDate", 90)


def active_at_start(s: SqlObject) -> bool:
    """`SubscriberDaily` is read for two days, and the denominator needs `IsActive = 1`."""
    reads = [table for table in s.all(exp.Table) if table.name == "SubscriberDaily"]
    active = any(numbers(node) == {1} for node in comparisons(s, "IsActive"))
    return len(reads) >= 2 and len(list(comparisons(s, "SnapshotDate"))) >= 2 and active


def port_outs(s: SqlObject) -> bool:
    inserted = {node.this.find(exp.Table).name for node in s.all(exp.Insert)}
    literals = set().union(*(strings(statement) for statement in s.statements))
    return "PortOut" in s.tables() and "SubscriberDaily" in inserted and "PORT_OUT" in literals


def other_channel(s: SqlObject) -> bool:
    """A left join, so that the code survives, and a replacement of the missing name."""
    outer = [j.this.name for j in s.all(exp.Join) if j.side == "LEFT"]
    fallback = any(
        "OTHER" in strings(node) and "ChannelName" in columns(node)
        for node in s.all(exp.Coalesce, exp.Case)
    )
    return "RechargeChannel" in outer and fallback


def last_touch_7_days(s: SqlObject) -> bool:
    return day_window(s, "TouchedAt", 7) and latest_first(s)


def paused(s: SqlObject) -> bool:
    wanted = required(s, "StatusCode")
    return (
        "PAUSED" not in excluded(s, "StatusCode")
        and (not wanted or "PAUSED" in wanted)
        and ("DRAFT" in excluded(s, "StatusCode") or (bool(wanted) and "DRAFT" not in wanted))
    )


def direct_only_if_sole(s: SqlObject) -> bool:
    literals = set().union(*(strings(statement) for statement in s.statements))
    compared = any("DIRECT" in strings(node) for node in comparisons(s, "ChannelCode"))
    return compared and {"DIRECT", "UNKNOWN"} <= literals


def lookback_30_days(s: SqlObject) -> bool:
    return day_window(s, "TouchedAt", 30) and latest_first(s)


CHECKS: dict[str, Callable[[SqlObject], bool]] = {
    check.__name__: check
    for check in (
        vat,
        pending,
        cancelled,
        deleted,
        region_trim,
        return_date,
        tie_by_code,
        average_of_ends,
        daily_actives,
        no_recharge_90_days,
        active_at_start,
        port_outs,
        other_channel,
        last_touch_7_days,
        paused,
        direct_only_if_sole,
        lookback_30_days,
    )
}


@pytest.mark.parametrize(("report_id", "quirk_id"), DATABASE_QUIRKS)
def test_quirk_is_in_the_named_object(report_id: str, quirk_id: str) -> None:
    report = REPORTS[report_id]
    quirk = next(quirk for quirk in report.quirks if quirk.id == quirk_id)
    assert quirk_id in CHECKS, f"write a check for the new quirk {quirk_id}"
    source = sql_object(report.database, quirk.at)
    assert CHECKS[quirk_id](source), f"{quirk.rule}: not found in {source.path}"


# What each quirk looks like when somebody gets it wrong. The check must notice.
WRONG: list[tuple[str, str, str, str, str]] = [
    ("SalesDB", "vw_ExportMonthlyRevenue", "vat", "/ 1.1", "/ 1.0"),
    ("SalesDB", "vw_ExportMonthlyRevenue", "pending", "<> 'C'", "NOT IN ('C', 'P')"),
    ("SalesDB", "vw_ExportMonthlyRevenue", "cancelled", "<> 'C'", "<> 'X'"),
    ("SalesDB", "vw_ExportMonthlyRevenue", "deleted", "IsDeleted = 0", "IsDeleted = 1"),
    ("SalesDB", "vw_ExportMonthlyRevenue", "region_trim", "RTRIM(o.RegionCode)", "o.RegionCode"),
    ("SalesDB", "usp_ExportTopProducts", "return_date", "ReturnDate", "OrderDate"),
    ("BssDB", "usp_ExportChurn", "no_recharge_90_days", "90", "30"),
    ("BssDB", "usp_LoadSubscriberDaily", "port_outs", "PORT_OUT", "LEFT"),
    ("BssDB", "vw_ExportRechargeDaily", "other_channel", "LEFT ", "INNER "),
    ("MktDB", "usp_ExportCampaignSpendRevenue", "last_touch_7_days", "7", "30"),
    ("MktDB", "usp_ExportCampaignSpendRevenue", "paused", "'DRAFT'", "'PAUSED'"),
    ("MktDB", "vw_ExportTouchpointConversions", "lookback_30_days", "30", "7"),
]


@pytest.mark.parametrize(("database", "name", "quirk", "old", "new"), WRONG)
def test_the_check_notices_a_lost_quirk(
    monkeypatch: pytest.MonkeyPatch, database: str, name: str, quirk: str, old: str, new: str
) -> None:
    text = object_file(database, name).read_text(encoding="utf-8")
    assert old in without_comments(text), f"{name} no longer has {old!r}; adapt this test"
    monkeypatch.setattr(Path, "read_text", lambda *_, **__: text.replace(old, new))
    assert not CHECKS[quirk](SqlObject(database, name))


# --- objects ------------------------------------------------------------------------------------


def expected_objects() -> dict[tuple[str, str], str]:
    """Every documented object with the folder it belongs to."""
    found = {key: "tables" for key in readme_tables()}
    for report in REPORTS.values():
        found[report.database, report.object] = f"{report.kind}s"
    found["BssDB", "usp_LoadSubscriberDaily"] = "procedures"
    folders = {"fn": "functions", "vw": "views", "us": "procedures"}
    for text in readme_extra_objects():
        database, _, name = text.split(".")
        found[database, name] = folders[name[:2]]
    return found


def test_the_readme_names_five_objects_without_a_report() -> None:
    assert len(readme_extra_objects()) == 5


def test_files_are_exactly_the_documented_objects() -> None:
    found = {
        (path.parts[-3], path.stem.removeprefix("dbo.")): path.parts[-2]
        for path in SQL_SERVER.rglob("*.sql")
    }
    assert found == expected_objects()


@pytest.mark.parametrize(("database", "name"), sorted(expected_objects()))
def test_file_creates_the_object_it_is_named_after(database: str, name: str) -> None:
    """Read as text: sqlglot cannot parse every old style of T-SQL that SQL Server accepts."""
    source = without_comments(object_file(database, name).read_text(encoding="utf-8"))
    created = re.findall(r"\bCREATE\s+(?:OR\s+ALTER\s+)?(\w+)\s+dbo\.(\w+)", source, re.I)
    assert [(kind.upper(), found) for kind, found in created] == [
        (KINDS[expected_objects()[database, name]], name)
    ]


@pytest.mark.parametrize(("database", "table"), sorted(readme_tables()))
def test_table_has_the_columns_of_the_readme(database: str, table: str) -> None:
    schema = sql_object(database, table).create().this
    found = []
    for column in schema.expressions:
        if isinstance(column, exp.ColumnDef):
            constraints = [c.kind for c in column.constraints]
            refuses = [
                c
                for c in constraints
                if isinstance(c, exp.PrimaryKeyColumnConstraint)
                or (isinstance(c, exp.NotNullColumnConstraint) and not c.args.get("allow_null"))
            ]
            sql_type = re.search(rf"\b{column.name}\]?\s+\[?(\w+)\]?\s*(\([\d, ]+\))?", text(table))
            assert sql_type, column.name
            size = (sql_type[2] or "").replace(" ", "")
            found.append((column.name, f"{sql_type[1].lower()}{size}", not refuses))
    assert found == readme_tables()[database, table]


def text(table: str) -> str:
    """The types as written: sqlglot renames some, for example `int` to `INTEGER`."""
    database = next(database for database, name in readme_tables() if name == table)
    return sql_object(database, table).text


@pytest.mark.parametrize("report_id", sorted(REPORTS))
def test_result_columns_are_those_of_the_readme(report_id: str) -> None:
    report = REPORTS[report_id]
    source = sql_object(report.database, report.object)
    assert source.result().named_selects == readme_results()[report_id]


@pytest.mark.parametrize("report_id", [r.id for r in REPORTS.values() if r.kind == "procedure"])
def test_procedure_has_the_parameters_of_its_cases(report_id: str) -> None:
    report = REPORTS[report_id]
    header = sql_object(report.database, report.object).create().this
    found = [column.this.name for column in header.expressions]
    assert all(list(case.parameters) == found for case in report.cases)


def test_ret_001_is_the_view_of_the_examples() -> None:
    example = ROOT / "docs" / "examples" / "legacy" / "vw_ExportMonthlyRevenue.sql"
    found = object_file("SalesDB", "vw_ExportMonthlyRevenue")
    assert found.read_bytes() == example.read_bytes()


def test_ret_001_does_not_round() -> None:
    assert not sql_object("SalesDB", "vw_ExportMonthlyRevenue").all(exp.Round)


def test_excel_rules_are_not_hidden_in_sql_too() -> None:
    """An Excel quirk that SQL also applies would change nothing in the workbook."""
    for database, name, word in [
        ("SalesDB", "usp_ExportTopProducts", "GIFT"),
        ("MktDB", "usp_ExportCampaignSpendRevenue", "FxRateDaily"),
        ("BssDB", "vw_ExportArpu", "1000"),
    ]:
        assert word not in sql_object(database, name).text, (name, word)


def test_ret_002_uses_temp_tables() -> None:
    source = sql_object("SalesDB", "usp_ExportTopProducts")
    created = {
        table.name
        for node in source.all(exp.Into, exp.Create)
        for table in node.find_all(exp.Table)
        if isinstance(table.this, exp.Identifier) and table.this.args.get("temporary")
    }
    assert {"Sales", "Returns"} <= created


def writers(database: str, table: str) -> set[str]:
    """Objects that insert into, delete from, update or merge a table."""
    found = set()
    for path in (SQL_SERVER / database).glob("*/*.sql"):
        source = sql_object(database, path.stem.removeprefix("dbo."))
        for node in source.all(exp.Insert, exp.Delete, exp.Update, exp.Merge):
            target = node.this.find(exp.Table)
            if target is not None and target.name == table:
                found.add(path.stem.removeprefix("dbo."))
    return found


def test_only_the_etl_procedure_writes_subscriber_daily() -> None:
    assert writers("BssDB", "SubscriberDaily") == {"usp_LoadSubscriberDaily"}


def test_the_etl_procedure_replaces_one_day_in_a_transaction() -> None:
    source = sql_object("BssDB", "usp_LoadSubscriberDaily")
    deletes = source.all(exp.Delete)
    assert [parameters(node) for node in deletes] == [{"SnapshotDate"}]
    assert re.search(r"\bBEGIN\s+TRAN", source.text, re.I)
    assert re.search(r"\bCOMMIT\b", source.text, re.I)
    assert {"Subscriber", "Recharge", "PortOut"} <= source.tables()


def test_churn_reads_what_the_etl_procedure_wrote() -> None:
    tables = sql_object("BssDB", "usp_ExportChurn").tables()
    assert "SubscriberDaily" in tables
    assert "PortOut" not in tables


def test_the_unused_procedure_has_a_cursor_and_dynamic_sql() -> None:
    source = sql_object("SalesDB", "usp_ExportCustomerList_2019").text
    assert re.search(r"\bCURSOR\b", source, re.I)
    assert re.search(r"\bsp_executesql\b|\bEXEC(UTE)?\s*\(", source, re.I)


def test_the_old_view_overlaps_with_ret_001() -> None:
    old = sql_object("SalesDB", "vw_ExportMonthlyRevenue_OLD")
    assert "SalesOrder" in old.tables()
    assert set(old.result().named_selects) & set(readme_results()["RET-001"])


def test_files_hold_no_credentials_and_no_server_names() -> None:
    for path in SQL_SERVER.rglob("*.sql"):
        found = re.search(r"password\s*=|pwd\s*=|OPENROWSET|OPENQUERY", path.read_text("utf-8"))
        assert found is None, path
