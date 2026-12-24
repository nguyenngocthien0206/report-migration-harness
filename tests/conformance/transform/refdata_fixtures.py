"""Synthetic reference tables of the transform conformance suite, and the transforms that read them.

Every cell is written twice: as the text of the CSV, and as the value that the table must hold. The
values come from the rules of SPEC 33 (an empty cell is null, everything else is taken as written),
so the suite never asks a CSV reader what the right answer is.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from estate_project import Project, create
from pattern_fixtures import (
    CALENDAR_FIELDS,
    CALENDAR_VIEW,
    HOLIDAYS,
    REFERENCE_SCHEMA,
    SHORT_CALENDAR,
    calendar_files,
    pattern_files,
    select,
)
from ruamel.yaml import YAML
from transform_fixtures import OWNER, column, contract, dump, write_files

EVERY_TYPE = "ref.sales.every_type"
MARKS = "ref.sales.mark_list"
UNREAD = "ref.sales.unread_list"
COPY = "tr.intermediate.sales.every_type_copy"
ACTIVE = "tr.intermediate.sales.every_type_active"
MARKED = "tr.intermediate.sales.marked_items"
READERS = (COPY, ACTIVE, MARKED, CALENDAR_VIEW)

type Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Cell:
    """A cell of a CSV and the value it stands for."""

    text: str
    value: Any


EMPTY = Cell("", None)


def text_cell(value: str) -> Cell:
    """A text, in quotes only where the format needs them."""
    quoted = '"' + value.replace('"', '""') + '"' if set(value) & set(',"\n') else value
    return Cell(quoted, value)


def number(text: str) -> Cell:
    return Cell(text, Decimal(text))


def integer(text: str) -> Cell:
    return Cell(text, int(text))


def day(text: str) -> Cell:
    return Cell(text, dt.date.fromisoformat(text))


def moment(text: str) -> Cell:
    """A time in UTC, with or without the `Z` that says so."""
    return Cell(text, dt.datetime.fromisoformat(text.removesuffix("Z")))


TRUE, FALSE = Cell("true", True), Cell("false", False)


@dataclass(frozen=True, slots=True)
class RefTable:
    """A reference table: its contract, its spec and its rows."""

    id: str
    columns: tuple[dict[str, Any], ...]
    rows: tuple[tuple[Cell, ...], ...]
    key: tuple[str, ...]
    physical: str
    schema: str | None = None

    @property
    def stem(self) -> str:
        """The path of its files without their endings."""
        _, domain, name = self.id.split(".")
        return f"reference_data/{domain}/{name}"

    @property
    def csv(self) -> str:
        """The text of the data file."""
        header = ",".join(item["name"] for item in self.columns)
        lines = [",".join(cell.text for cell in row) for row in self.rows]
        return "\n".join([header, *lines, ""])

    def expected(self) -> list[Row]:
        """The rows that the loaded table must hold."""
        names = [item["name"] for item in self.columns]
        return [
            {name: cell.value for name, cell in zip(names, row, strict=True)} for row in self.rows
        ]

    def relation(self, prefix: str) -> str:
        """Where it is loaded: the schema of the contract's DuckDB server, else `ref`."""
        return f"{prefix}{self.schema or 'ref'}.{self.physical}"

    def files(self) -> dict[str, str]:
        """Spec, data file and contract by path."""
        name = self.id.rpartition(".")[2]
        spec = {
            "id": self.id,
            "description": f"Synthetic reference table {name}.",
            "contract": self.id,
            "key": list(self.key),
            "effective_dating": None,
            "source": "manual",
            "owner": OWNER,
            "steward": "retail-steward@example.com",
            "update_cadence": "on_change",
            "approval": {"all_of": ["data_steward"]},
            "data_file": f"{name}.csv",
        }
        return {
            f"{self.stem}.refdata.yaml": dump(spec),
            f"{self.stem}.csv": self.csv,
            f"catalog/contracts/reference/{self.id}.odcs.yaml": self._contract(name),
        }

    def _contract(self, name: str) -> str:
        properties = [
            item | {"primaryKey": True} if item["name"] in self.key else item
            for item in self.columns
        ]
        text = contract(
            self.id, name, "ref", "", properties, f"Synthetic list {name}.", self.schema
        )
        data = YAML(typ="safe", pure=True).load(text)
        data["schema"][0]["physicalName"] = self.physical
        data["customProperties"] = [{"property": "harness.kind", "value": "ref"}]
        return dump(data)


def optional(name: str, logical: str, **more: Any) -> dict[str, Any]:
    """A column that may hold nulls."""
    return column(name, logical, required=False, **more)


COLUMNS = (
    column("code", "string"),
    optional("label", "string"),
    optional("amount", "number", physicalType="decimal(18,4)"),
    optional("wide", "number"),  # decimal(38,6), the default of the typemap
    optional("quantity", "integer"),
    optional("is_active", "boolean"),
    optional("opened_on", "date"),
    optional("changed_at", "timestamp"),
    optional("batch", "integer"),  # read by no transform, so its type may change
)
READ = tuple(item["name"] for item in COLUMNS if item["name"] != "batch")

# What a loader does to a text when nobody told it that the column is text.
TEMPTING = (
    "N/A",
    "none",
    "NaN",
    "true",
    "1e5",
    "1_000",
    "2026-01-01",
    " ",
    "  padded on both sides  ",
    "tab\tinside",
    "it's {{ ref('x') }} {% if %} ${table} :code \\n -- ;",
    "nullable",
    "# not a comment",
    "'in single quotes'",
    "a;b|c",
)


def _rows() -> tuple[tuple[Cell, ...], ...]:
    full = (
        text_cell("007"),
        text_cell('Bán lẻ, "sỉ" và đại lý'),
        number("12345678901234.5678"),
        number("12345678901234567890123456789012.123456"),
        integer("9223372036854775807"),
        TRUE,
        day("2024-02-29"),
        moment("2026-01-31T23:30:00Z"),
        integer("1"),
    )
    negative = (
        text_cell("7"),
        text_cell("dòng một\ndòng hai\n"),
        number("-0.0001"),
        number("-1.000001"),
        integer("-42"),
        FALSE,
        day("1999-12-31"),
        moment("2026-01-31T23:30:00"),
        integer("1"),
    )
    precise = (
        text_cell("7 "),  # other than "7"
        text_cell('"'),
        number("5"),
        number("0"),
        integer("0"),
        TRUE,
        day("2026-07-03"),
        moment("2026-07-03T12:34:56.123456Z"),
        integer("2"),
    )
    nulls = (text_cell("no values"), *(EMPTY for _ in COLUMNS[1:]))
    quoted = (text_cell("quoted empty"), Cell('""', None), *(EMPTY for _ in COLUMNS[2:]))
    comment = (text_cell("#1"), text_cell("'A'"), *(EMPTY for _ in COLUMNS[2:]))
    texts = tuple(
        (Cell(f"T{place:02d}", f"T{place:02d}"), text_cell(text), *(EMPTY for _ in COLUMNS[2:]))
        for place, text in enumerate(TEMPTING)
    )
    return (comment, full, negative, precise, nulls, quoted, *texts)


FIRST = RefTable(EVERY_TYPE, COLUMNS, _rows(), ("code",), "every_type_list")


def _changed() -> RefTable:
    """The same table a week later: rows left, a column came in, and another changed its type."""
    gone = {"7", "no values", "T03"}
    place = 2  # not at the end, so a loader that goes by position is caught
    columns = [*FIRST.columns[:place], optional("region", "string"), *FIRST.columns[place:-1]]
    rows = []
    for row in FIRST.rows:
        if row[0].value in gone:
            continue
        batch = EMPTY if row[-1] is EMPTY else text_cell(f"B-0{row[-1].text}")
        rows.append((*row[:place], text_cell("Hà Nội"), *row[place:-1], batch))
    return replace(FIRST, columns=(*columns, optional("batch", "string")), rows=tuple(rows))


CHANGED = _changed()

HOLIDAY_ROWS = {"2025-10-10": "Ngày nghỉ bù, công ty", "2026-01-01": "Tết Dương lịch"}
HOLIDAY_LIST = RefTable(
    HOLIDAYS,
    (column("holiday_date", "date"), column("holiday_name", "string")),
    tuple((day(date), text_cell(name)) for date, name in HOLIDAY_ROWS.items()),
    ("holiday_date",),
    "pattern_holiday",
    REFERENCE_SCHEMA,
)
# Every line looks like a comment or like single-quoted text to a reader that guesses the format.
MARK_LIST = RefTable(
    MARKS,
    (column("code", "string"), column("mark", "string")),
    tuple((text_cell(f"#{n}"), text_cell(f"'{mark}'")) for n, mark in enumerate("ABC")),
    ("code",),
    "mark_list",
)
UNREAD_LIST = RefTable(
    UNREAD, (column("code", "string"),), ((text_cell("X"),),), ("code",), "unread_list"
)


def transforms() -> dict[str, str]:
    """Two transforms that read one table, one that reads another, and a calendar with holidays."""
    taken = [item for item in COLUMNS if item["name"] in READ]
    copy = pattern_files(
        COPY,
        {"pattern": "select", "grain": ["code"], "inputs": {"items": EVERY_TYPE}},
        taken,
        select(READ, "items"),
    )
    active = pattern_files(
        ACTIVE,
        {
            "pattern": "select",
            "grain": ["code"],
            "inputs": {"listed": EVERY_TYPE},
            "materialization": "view",
        },
        [column("code", "string"), column("quantity", "integer")],
        "select code, quantity\nfrom listed\nwhere is_active\n",
    )
    marked = pattern_files(
        MARKED,
        {
            "pattern": "select",
            "grain": ["code"],
            "inputs": {"marks": MARKS},
            "materialization": "view",
        },
        list(MARK_LIST.columns),
        select(("code", "mark"), "marks"),
    )
    fields: Mapping[str, Any] = CALENDAR_FIELDS[CALENDAR_VIEW]
    return copy | active | marked | calendar_files(CALENDAR_VIEW, fields, SHORT_CALENDAR)


def expected_rows(transform_id: str, table: RefTable) -> list[Row]:
    """The rows of a reader of the table."""
    rows = table.expected()
    if transform_id == COPY:
        return [{name: row[name] for name in READ} for row in rows]
    assert transform_id == ACTIVE
    return [{n: row[n] for n in ("code", "quantity")} for row in rows if row["is_active"]]


def refdata_project(target: Path) -> Project:
    """A project copy with the reference tables and their readers, and an empty target."""
    project = create(target, estate=False)
    write_files(project, transforms())
    for table in (FIRST, HOLIDAY_LIST, MARK_LIST, UNREAD_LIST):
        write_files(project, table.files())
    return project


def with_row(table: RefTable, cells: Sequence[str]) -> str:
    """The data file of a table with one more line, written as it is."""
    assert len(cells) == len(table.columns)
    return table.csv + ",".join(cells) + "\n"
