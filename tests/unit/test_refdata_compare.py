"""The difference per group of an impact report: complete, however many values it has."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from harness.core.connect import open_database
from harness.core.refdata import compare
from harness.core.refdata.compare import Group


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Any]:
    """Two builds of a mart by customer. One amount differs, one customer left, one came."""
    path = tmp_path / "marts.duckdb"
    with duckdb.connect(str(path)) as connection:
        connection.execute(
            "create table old as select 'C' || lpad(i::varchar, 6, '0') as customer, "
            "1.50::decimal(18,2) as amount from range(150000) t(i) "
            "union all select null, 1.00"
        )
        connection.execute(
            "create table new as select customer, "
            "case when customer = 'C000007' then 3.00 else amount end::decimal(18,2) as amount "
            "from old where customer is distinct from 'C149999' union all select 'NEW', 2.00 "
            "union all select null, 4.00"
        )
    found = open_database("duckdb", f"duckdb:///{path}", "duckdb")
    yield found
    found.close()


def shown(groups: list[Group]) -> dict[str | None, tuple[int, int, Decimal, Decimal]]:
    found = {}
    for group in groups:
        (measure,) = group.measures
        sides = Decimal(measure.before or "x"), Decimal(measure.after or "x")
        found[group.value] = (group.rows_before, group.rows_after, *sides)
    return found


def test_only_the_values_that_differ_are_groups(database: Any) -> None:
    groups, more = compare._groups(database, "old", "new", "customer", ["amount"])
    assert not more
    assert [group.value for group in groups] == ["C000007", "C149999", "NEW", None]
    assert shown(groups) == {
        "C000007": (1, 1, Decimal("1.5"), Decimal(3)),
        "C149999": (1, 0, Decimal("1.5"), Decimal(0)),
        "NEW": (0, 1, Decimal(0), Decimal(2)),
        None: (1, 2, Decimal(1), Decimal(5)),
    }


def test_a_mart_without_measures_compares_its_rows(database: Any) -> None:
    groups, more = compare._groups(database, "old", "new", "customer", [])
    assert not more
    assert {g.value: (g.rows_before, g.rows_after) for g in groups} == {
        "C149999": (1, 0),
        "NEW": (0, 1),
        None: (1, 2),
    }


def test_the_largest_moves_stay_when_there_are_too_many(
    database: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(compare, "GROUPS", 2)
    groups, more = compare._groups(database, "old", "new", "customer", ["amount"])
    assert more
    assert [group.value for group in groups] == ["NEW", None]
