"""The generated SQL of `pattern: calendar`: canonical, and right on every day.

Expected rows follow the column descriptions of `packs/core/reference-contracts/calendar.odcs.yaml`
and are computed with `datetime` (`calendar_row` of the pattern suite), never with SQL.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

import duckdb
import pytest
from ruamel.yaml import YAML

from harness.core.artifacts.transform import TransformSpec
from harness.core.project import Project
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of, render_text
from harness.core.transform.calendar import calendar_sql
from harness.errors import ConfigError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance" / "transform"))

from pattern_model import calendar_row, calendar_rows

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "packs" / "core" / "reference-contracts" / "calendar.odcs.yaml"
CONFIG = YAML(typ="safe").load((ROOT / "harness.yaml").read_text(encoding="utf-8"))
ENABLED = tuple(CONFIG["platforms"]["enabled"])
HOLIDAYS = [
    {"holiday_date": dt.date(2027, 1, 1), "holiday_name": "New Year"},
    {"holiday_date": dt.date(2028, 2, 29), "holiday_name": "Leap Day"},
    {"holiday_date": dt.date(1999, 1, 1), "holiday_name": "Outside"},
]
RANGES = {
    "iso_year_edges": ("2024-12-28", "2028-01-05"),  # 2026 has 53 ISO weeks
    "leap_day": ("2028-02-27", "2028-03-02"),
    "one_day": ("2026-01-04", "2026-01-04"),
    "ten_days": ("2026-03-28", "2026-04-06"),  # both sides of a fiscal year, and two digits
    "before_2000": ("1999-12-20", "2000-03-01"),
}


def pack_columns() -> list[str]:
    data = YAML(typ="safe").load(PACK.read_text(encoding="utf-8"))
    return [item["name"] for item in data["schema"][0]["properties"]]


@pytest.fixture(scope="module")
def project() -> Project:
    return Project.load(ROOT)


def spec(**fields: Any) -> TransformSpec:
    return TransformSpec.model_validate(
        {
            "id": "tr.intermediate.sales.calendar",
            "layer": "intermediate",
            "pattern": "calendar",
            "description": "Synthetic calendar of a unit test.",
            "output": {"contract": "in.sales.calendar", "name": "int_calendar"},
            "materialization": "table",
            "grain": ["calendar_date"],
            "owner": "retail-owner@example.com",
            "start": "2026-01-01",
            "end": "2026-12-31",
            "fiscal_year_start_month": 1,
            "week_start": "monday",
            "holidays_ref": "ref.core.holidays",
            **fields,
        }
    )


def run(project: Project, sql: str) -> list[dict[str, Any]]:
    """Run canonical SQL on DuckDB, the reference engine."""
    text = render_text(project, sql, "duckdb", {"holidays": "listed"}, None, {})
    with duckdb.connect() as connection:
        connection.execute("create table listed (holiday_date date, holiday_name varchar)")
        for row in HOLIDAYS:
            connection.execute("insert into listed values (?, ?)", list(row.values()))
        found = connection.execute(text)
        names = [column[0] for column in found.description or []]
        return [dict(zip(names, row, strict=True)) for row in found.fetchall()]


@pytest.mark.parametrize("week_start", ["monday", "sunday"])
@pytest.mark.parametrize("fiscal", [1, 4, 10, 12])
@pytest.mark.parametrize("days", RANGES)
def test_every_column_follows_the_reference_contract_of_the_core_pack(
    project: Project, days: str, fiscal: int, week_start: str
) -> None:
    start, end = RANGES[days]
    fields = {
        "start": start,
        "end": end,
        "fiscal_year_start_month": fiscal,
        "week_start": week_start,
    }
    names = pack_columns()
    found = sorted(
        run(project, calendar_sql(spec(**fields), names)), key=lambda row: row["calendar_date"]
    )
    wanted = calendar_rows(fields, names, HOLIDAYS)
    assert len(found) == len(wanted)
    for left, right in zip(found, wanted, strict=True):
        assert left == right


@pytest.mark.parametrize("week_start", ["monday", "sunday"])
@pytest.mark.parametrize("fiscal", [1, 4, 10])
def test_the_sql_passes_the_canonical_checker_on_every_enabled_platform(
    project: Project, fiscal: int, week_start: str
) -> None:
    sql = calendar_sql(spec(fiscal_year_start_month=fiscal, week_start=week_start), pack_columns())
    context = SqlContext(
        path="transforms/intermediate/sales/calendar.sql",
        layer="intermediate",
        aliases=frozenset({"holidays"}),
        parameters=frozenset(),
        functions=catalog_of(project),
        enabled=ENABLED,
        columns={"holiday_date": "date", "holiday_name": "string"},
    )
    assert check_sql(sql, context) == []
    for platform in ENABLED:
        assert "2026-01-01" in render_text(project, sql, platform, {"holidays": "h"}, None, {})


def test_a_subset_keeps_the_order_of_the_contract(project: Project) -> None:
    names = ["holiday_name", "iso_week", "calendar_date"]
    (row,) = run(project, calendar_sql(spec(start="2027-01-01", end="2027-01-01"), names))
    assert list(row.items()) == [
        ("holiday_name", "New Year"),
        ("iso_week", 53),
        ("calendar_date", dt.date(2027, 1, 1)),
    ]


@pytest.mark.parametrize(
    ("names", "word"),
    [(["calendar_date", "lunar_month"], "lunar_month"), (["iso_week"], "calendar_date")],
)
def test_an_unknown_column_or_a_missing_date_is_a_config_error(names: list[str], word: str) -> None:
    with pytest.raises(ConfigError, match=word):
        calendar_sql(spec(), names)


def test_the_model_follows_the_examples_that_the_contract_gives() -> None:
    """The examples in the descriptions of the pack, so that the model is not trusted blindly."""

    def day(text: str, fiscal: int = 1, week_start: str = "monday") -> dict[str, Any]:
        return calendar_row(dt.date.fromisoformat(text), fiscal, week_start, [])

    assert day("2028-02-10")["month_end_date"] == dt.date(2028, 2, 29)
    assert day("2026-01-04")["week_start_date"] == dt.date(2025, 12, 29)
    assert day("2026-01-04", week_start="sunday")["week_start_date"] == dt.date(2026, 1, 4)
    assert day("2027-01-01")["iso_year"] == 2026
    assert day("2026-03-31", 4)["fiscal_year"] == 2026
    assert day("2026-04-01", 4)["fiscal_year"] == 2027
    assert day("2026-04-01", 4)["fiscal_month"] == 1
    assert day("2026-03-31", 4)["fiscal_month"] == 12
    assert list(day("2026-01-01")) == pack_columns()
