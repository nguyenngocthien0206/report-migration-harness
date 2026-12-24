"""Values that tools like to change on the way: decimals, time zones, texts and nulls.

One table holds every minimum type of SPEC Appendix B that a relational source has.
"""

from __future__ import annotations

import copy
import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from estate_project import Project, Results, create, drop_waivers, parallel
from ingestion_support import (
    LANDING,
    SALES,
    SYSTEM,
    Load,
    full_bindings,
    ingest,
    ordered,
    spec_file,
)
from ruamel.yaml import YAML

BINDINGS = full_bindings("database")
SPEC = "ing.salesdb.type_zoo"
# Source name, logical type, T-SQL type, DuckDB type of the demo source, landing name and type.
ZOO = [
    ("ZooID", "integer", "int", "INTEGER", "zoo_id", "BIGINT"),
    ("BigNumber", "integer", "bigint", "BIGINT", "big_number", "BIGINT"),
    ("SmallNumber", "integer", "smallint", "SMALLINT", "small_number", "BIGINT"),
    ("LongDecimal", "number", "decimal(38,10)", "DECIMAL(38,10)", "long_decimal", "DECIMAL(38,10)"),
    ("ShortDecimal", "number", "decimal(9,4)", "DECIMAL(9,4)", "short_decimal", "DECIMAL(9,4)"),
    ("FullName", "string", "nvarchar(100)", "VARCHAR", "full_name", "VARCHAR"),
    ("FixedCode", "string", "char(5)", "VARCHAR", "fixed_code", "VARCHAR"),
    ("IsOpen", "boolean", "bit", "BOOLEAN", "is_open", "BOOLEAN"),
    ("BirthDay", "date", "date", "DATE", "birth_day", "DATE"),
    ("OpensAt", "time", "time(0)", "TIME", "opens_at", "TIME"),
    ("LocalTime", "timestamp", "datetime2(6)", "TIMESTAMP", "local_time", "TIMESTAMP"),
    ("OffsetTime", "timestamp", "datetimeoffset(6)", "TIMESTAMPTZ", "offset_time", "TIMESTAMP"),
]
VALUES = [
    "(1, 9223372036854775807, 255, 1234567890123456789012345678.0123456789, 0.1000,"
    " 'Tết sum vầy', 'HN   ', true, date '1900-01-01', time '23:59:59',"
    " timestamp '2026-03-29 02:30:00.123456', timestamptz '2026-07-03 01:30:00+07:00')",
    "(2, -9223372036854775807, 0, -0.0000000001, -99999.9999, '', ' A\tB ', false,"
    " date '9999-12-31', time '00:00:00', timestamp '0001-01-01 00:00:00',"
    " timestamptz '2026-01-01 00:00:00.000001+00:00')",
    """(3, 7, 7, 7, 7, 'comma, "quote"
new line; NULL', 'NULL', null, null, null, null, null)""",
    "(4, null, null, null, null, null, null, null, null, null, null, null)",
]
EXPECTED = [
    (
        1,
        9223372036854775807,
        255,
        Decimal("1234567890123456789012345678.0123456789"),
        Decimal("0.1"),
        "Tết sum vầy",
        "HN   ",
        True,
        dt.date(1900, 1, 1),
        dt.time(23, 59, 59),
        dt.datetime(2026, 3, 29, 2, 30, 0, 123456),
        dt.datetime(2026, 7, 2, 18, 30),
    ),
    (
        2,
        -9223372036854775807,
        0,
        Decimal("-0.0000000001"),
        Decimal("-99999.9999"),
        "",
        " A\tB ",
        False,
        dt.date(9999, 12, 31),
        dt.time(0, 0),
        dt.datetime(1, 1, 1),
        dt.datetime(2026, 1, 1, 0, 0, 0, 1),
    ),
    (3, 7, 7, Decimal(7), Decimal(7), 'comma, "quote"\nnew line; NULL', "NULL", *[None] * 5),
    (4, *[None] * 11),
]


def write(project: Project, file: str, data: Any) -> None:
    path = project.root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        YAML().dump(data, stream)


def add_zoo(project: Project) -> None:
    """Add the table, both contracts and the spec, modelled on those of the orders."""
    columns = ", ".join(f"{name} {kind}" for name, _, _, kind, _, _ in ZOO)
    project.sql(f"create table dbo.TypeZoo ({columns})")
    project.sql(*(f"insert into dbo.TypeZoo values {row}" for row in VALUES))  # noqa: S608
    for file, system in ((SYSTEM, True), (LANDING, False)):
        prefix = "sys" if system else "land"
        contract = project.read(file.format(f"{prefix}.sales.sales_order"))
        contract |= {"id": f"{prefix}.sales.type_zoo", "name": "type_zoo"}
        table = "TypeZoo" if system else "type_zoo"
        contract["schema"] = [
            {
                "name": table,
                "physicalName": f"dbo.{table}" if system else table,
                "physicalType": "table",
                "properties": [
                    {"name": name if system else landing, "logicalType": logical}
                    | ({"physicalType": tsql} if system else {})
                    | {"required": name == "ZooID", "classification": "internal"}
                    | {"description": "Synthetic value."}
                    | ({"primaryKey": True, "unique": True} if name == "ZooID" else {})
                    for name, logical, tsql, _, landing, _ in ZOO
                ],
            }
        ]
        kept = [p for p in contract["customProperties"] if p["property"] != "harness.physical"]
        contract["customProperties"] = [
            p | {"value": SPEC} if p["property"] == "harness.ingestionSpec" else p for p in kept
        ]
        write(project, file.format(f"{prefix}.sales.type_zoo"), contract)
    spec = copy.deepcopy(project.read(spec_file(SALES)))
    spec["id"] = SPEC
    spec["source"] |= {
        "contract": "sys.sales.type_zoo",
        "object": {"schema": "dbo", "table": "TypeZoo"},
    }
    spec["landing"]["contract"] = "land.sales.type_zoo"
    spec["landing"]["naming"]["table"] = "type_zoo"
    spec["load"] = {"mode": "full", "strategy": "replace", "primary_key": ["ZooID"]}
    write(project, spec_file(SPEC), spec)


@pytest.fixture(scope="module")
def loads(tmp_path_factory: pytest.TempPathFactory) -> Results[str, Load]:
    base = create(tmp_path_factory.mktemp("types") / "base")
    add_zoo(base)
    drop_waivers(base)
    # The artifacts above must be right, or the test would blame the binding.
    assert base.json("lint").ok()["findings"] == []
    roots = {b: base.copy(base.root.with_name(b)) for b in BINDINGS}
    return parallel({b: (lambda b=b: ingest(roots[b], SPEC, b)) for b in BINDINGS})


@pytest.mark.parametrize("binding", BINDINGS)
def test_landing_matches_the_contract_for_every_type(
    loads: Results[str, Load], binding: str
) -> None:
    columns = loads[binding].table.columns
    assert {row[4]: columns[row[4]][0] for row in ZOO} == {row[4]: row[5] for row in ZOO}
    assert [row[4] for row in ZOO if not columns[row[4]][1]] == ["zoo_id"]


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize("column", range(len(ZOO)), ids=[row[4] for row in ZOO])
def test_full_load_keeps_every_value(loads: Results[str, Load], binding: str, column: int) -> None:
    """Column by column, so that a failure names the type."""
    name = ZOO[column][4]
    shown = {row["zoo_id"]: row[name] for row in loads[binding].table.rows}
    assert shown == {row[0]: row[column] for row in EXPECTED}


def test_bindings_land_the_same_values(loads: Results[str, Load]) -> None:
    names = [row[4] for row in ZOO]
    tables = [ordered(loads[binding].table.only(names)) for binding in BINDINGS]
    assert tables[0]
    assert all(table == tables[0] for table in tables)
