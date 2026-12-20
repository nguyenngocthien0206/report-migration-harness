"""Source types, the guesses from samples, and the values that landing keeps."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

import pytest

from harness.core.ingestion.samples import columns_of
from harness.core.ingestion.types import SourceType, difference, holds, parse_type
from harness.core.ingestion.values import ValueProblem, convert


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("decimal(18,2)", SourceType("number", 18, 2)),
        ("NUMERIC(10)", SourceType("number", 10, 0)),
        ("money", SourceType("number", 19, 4)),
        ("nvarchar(max)", SourceType("string")),
        ('varchar(20) collate "Latin1_General_CI_AS"', SourceType("string", length=20)),
        ("int", SourceType("integer", bits=32)),
        ("datetime2(7)", SourceType("timestamp", zoned=False)),
        ("timestamp(6) with time zone", SourceType("timestamp", zoned=True)),
        ("geography", None),
        ("int[]", None),
        ("", None),
    ],
)
def test_physical_types_of_sources(text: str, expected: SourceType | None) -> None:
    assert parse_type(text) == expected


@pytest.mark.parametrize(
    ("old", "new", "differs"),
    [
        ("decimal(18,2)", "decimal(18,2)", False),
        ("decimal(18,2)", "decimal(18,4)", True),
        ("int", "bigint", True),
        ("varchar(20)", "varchar(40)", True),
        # One of them does not say its size, so nothing is known to differ.
        ("char(3)", "varchar", False),
        ("datetime", "timestamp", False),
        ("timestamp", "timestamptz", True),
        ("int", "varchar", True),
    ],
)
def test_two_types_differ_only_in_what_both_say(old: str, new: str, differs: bool) -> None:
    one, two = parse_type(old), parse_type(new)
    assert one is not None
    assert two is not None
    assert difference(one, two) is differs


@pytest.mark.parametrize(
    ("precision", "scale", "new", "fits"),
    [
        (18, 2, "decimal(10,2)", True),
        (18, 2, "decimal(18,4)", False),
        (18, 2, "decimal(20,2)", False),
        (18, 2, "int", True),
        (18, 2, "bigint", False),
        (18, 2, "float", False),
        (18, 2, "varchar(5)", False),
    ],
)
def test_a_landing_number_holds_only_what_loses_nothing(
    precision: int, scale: int, new: str, fits: bool
) -> None:
    found = parse_type(new)
    assert found is not None
    assert holds("number", precision, scale, found) is fits


def column(kind: str, **more: Any) -> dict[str, Any]:
    return {"name": "x", "kind": kind, "nullable": True, "precision": 5, "scale": 2, **more}


@pytest.mark.parametrize(
    ("kind", "value", "expected"),
    [
        ("integer", " 7 ", 7),
        ("integer", Decimal("7.00"), 7),
        ("number", "1.20", Decimal("1.20")),
        ("number", 0.1, Decimal("0.10")),
        ("number", -999.99, Decimal("-999.99")),
        ("number", 0.1 + 0.2, Decimal("0.30")),
        ("boolean", "TRUE", True),
        ("boolean", 0, False),
        ("string", "HN ", "HN "),
        ("string", {"b": 1, "a": "é"}, '{"a": "é", "b": 1}'),
        ("date", "2026-07-01T00:00:00", dt.date(2026, 7, 1)),
        ("timestamp", "2026-07-01T07:00:00+07:00", dt.datetime(2026, 7, 1)),
        ("timestamp", "2026-07-01 07:00:00", dt.datetime(2026, 7, 1, 7)),
        ("integer", None, None),
    ],
)
def test_values_become_what_landing_keeps(kind: str, value: Any, expected: Any) -> None:
    assert convert(value, column(kind)) == expected


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("integer", "7.5"),
        ("integer", "secret"),
        ("integer", 2**63),
        ("number", "1.234"),
        ("number", 1.234),
        ("number", 0.10000000149011612),  # 0.1 of a `real` column, but nobody said so
        ("number", 100.125),
        ("number", 1.5e-12),
        ("number", "1000.00"),
        ("number", True),
        ("number", "NaN"),
        ("boolean", "yes"),
        ("string", b"secret"),
        ("date", "2026-07-01T08:30:00"),
        ("date", "2026-02-30"),
        ("timestamp", "secret"),
    ],
)
def test_a_value_that_would_change_is_refused_and_not_shown(kind: str, value: Any) -> None:
    with pytest.raises(ValueProblem) as caught:
        convert(value, column(kind))
    assert "`x`" in str(caught.value)
    assert str(value) not in str(caught.value)


def test_a_real_column_is_only_as_exact_as_it_says() -> None:
    short = column("number", declared="real")
    assert convert(0.10000000149011612, short) == Decimal("0.10")
    with pytest.raises(ValueProblem, match="more than 2 decimals"):
        convert(0.125, short)
    assert convert(5.55e-17, column("number", declared="float", rounds=True)) == 0


def test_the_contract_says_whether_a_time_has_an_offset() -> None:
    """Both in one column would be hours apart."""
    with_offset, without = "2026-07-01T07:00:00+07:00", "2026-07-01T07:00:00"
    assert convert(with_offset, column("timestamp", zoned=True)) == dt.datetime(2026, 7, 1)
    assert convert(without, column("timestamp", zoned=False)) == dt.datetime(2026, 7, 1, 7)
    with pytest.raises(ValueProblem, match="has no offset"):
        convert(without, column("timestamp", zoned=True))
    with pytest.raises(ValueProblem, match="against the contract"):
        convert(with_offset, column("timestamp", zoned=False))


def test_a_guid_is_the_same_text_from_every_driver() -> None:
    """Found on SQL Server 2019: pyodbc gave dlt a UUID object, and sql_copy a text."""
    text = "6F9619FF-8B86-D011-B42D-00C04FC964FF"
    of_server = column("string", declared="uniqueidentifier")
    assert convert(text, of_server) == convert(uuid.UUID(text), of_server) == text
    # PostgreSQL writes lower case.
    assert convert(uuid.UUID(text), column("string", declared="uuid")) == text.lower()


def test_a_required_value_cannot_be_missing() -> None:
    with pytest.raises(ValueProblem, match="empty but required"):
        convert(None, column("string", nullable=False))


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["5", "5.25"], "decimal(38,2)"),
        (["1", "20"], "bigint"),
        (["001", "002"], "varchar"),
        (["2026-07-01", "2026-07-02"], "date"),
        (["2026-07-01", "2026-13-02"], "varchar"),
        (["2026-07-01 08:00:00"], "timestamp"),
        (["2026-07-01T08:00:00Z", "2026-07-01T08:00:00+07:00"], "timestamp with time zone"),
        (["2026-07-01T08:00:00Z", "2026-07-01T08:00:00"], "timestamp"),
        (["true", "False"], "boolean"),
        (["0", "1"], "bigint"),
        ([None, None], "varchar"),
    ],
)
def test_types_of_text_come_from_all_values(values: list[str | None], expected: str) -> None:
    (found,) = columns_of([{"x": value} for value in values], texts=True)
    assert found.physical_type == expected
    assert found.nullable is (None in values)


def test_a_text_of_json_is_a_text() -> None:
    records = [{"code": "12", "amount": Decimal("1.5")}, {"amount": 2, "tags": ["a"]}]
    found = {item.name: item for item in columns_of(records, texts=False)}
    shown = {name: (item.physical_type, item.nullable) for name, item in found.items()}
    assert shown == {
        "code": ("varchar", True),
        "amount": ("decimal(38,1)", False),
        "tags": ("json", True),
    }
