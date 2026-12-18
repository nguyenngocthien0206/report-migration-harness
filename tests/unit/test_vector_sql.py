"""`vector_sql`: one catalog vector as canonical SQL (SPEC 7.2, 7.3).

Typed values become casts to ODCS logical types: precision and scale of `number` come from the
digits, and a timestamp with a trailing Z is UTC stored without time zone.
"""

from __future__ import annotations

from typing import Any

import pytest
import sqlglot
from sqlglot import exp

from harness.core.artifacts.platform import CanonicalFunction, Vector
from harness.core.sql import SqlContext, check_sql, vector_sql


def function(name: str, kind: str = "scalar") -> Any:
    data: dict[str, Any] = {
        "name": name,
        "signature": "(any) -> any",
        "semantics": "Synthetic.",
        "nulls": "null in, null out",
        "vectors": [{"in": [1], "out": 1}],
    }
    if kind != "scalar":
        data["kind"] = kind
    return CanonicalFunction.model_validate(data)


def vector(*args: Any, out: Any = None) -> Vector:
    return Vector.model_validate({"in": list(args), "out": out})


def flat(sql: str) -> str:
    # Whitespace only: string literals keep their case.
    return " ".join(sql.split())


def test_scalar_call_with_typed_literals() -> None:
    sql = vector_sql(function("format_year_month"), vector({"date": "2026-02-28"}))
    assert flat(sql) == "select format_year_month(cast('2026-02-28' as date)) as result"


@pytest.mark.parametrize(
    ("value", "literal"),
    [
        ({"date": "2026-02-28"}, "cast('2026-02-28' as date)"),
        ({"timestamp": "2026-01-31T18:30:00Z"}, "cast('2026-01-31 18:30:00' as timestamp)"),
        ({"timestamp": "2026-02-01T01:30:00"}, "cast('2026-02-01 01:30:00' as timestamp)"),
        ({"number": "1.005"}, "cast('1.005' as number(4, 3))"),
        ({"number": "1.01"}, "cast('1.01' as number(3, 2))"),
        ({"number": "-12.5"}, "cast('-12.5' as number(3, 1))"),
        ({"number": "100"}, "cast('100' as number(3, 0))"),
        ("HN", "'HN'"),
        ("O'Brien", "'O''Brien'"),
        (7, "7"),
        (None, "null"),
        (True, "true"),
    ],
)
def test_each_value_is_written_as_a_literal(value: Any, literal: str) -> None:
    sql = flat(vector_sql(function("f"), vector(value)))
    assert sql == f"select f({literal}) as result"


def test_several_arguments_keep_their_order() -> None:
    sql = flat(
        vector_sql(
            function("to_local"), vector({"timestamp": "2026-01-31T18:30:00Z"}, "Asia/Ho_Chi_Minh")
        )
    )
    assert sql == (
        "select to_local(cast('2026-01-31 18:30:00' as timestamp), 'Asia/Ho_Chi_Minh') as result"
    )


def test_aggregate_runs_over_a_values_table() -> None:
    sql = vector_sql(function("sum", "aggregate"), vector([1, None, 3], out=4))
    text = flat(sql)
    assert text.startswith("select sum(x) as result from (values")
    assert text.endswith("as t(x)")
    assert "(values (1), (null), (3))" in text
    assert len(list(sqlglot.parse_one(sql).find_all(exp.Tuple))) == 3


def test_aggregate_constants_follow_x() -> None:
    text = flat(vector_sql(function("agg", "aggregate"), vector([1, 2], "sep", out=None)))
    assert text.startswith("select agg(x, 'sep') as result from (values")


def test_window_runs_over_x_in_order() -> None:
    text = flat(vector_sql(function("rank", "window"), vector([3, 1, 2], out=[3, 1, 2])))
    # How the results keep their input order (an ordinal column, say) is up to vector_sql.
    assert "rank() over (order by x) as result" in text
    assert "from (values" in text


@pytest.mark.parametrize(
    ("fn", "item"),
    [
        (function("format_year_month"), vector({"date": "2026-02-28"})),
        (function("round"), vector({"number": "1.005"}, 2)),
        (function("sum", "aggregate"), vector([{"number": "1.5"}, None], out=None)),
        (function("rank", "window"), vector([{"date": "2026-01-02"}, {"date": "2026-01-01"}])),
    ],
)
def test_vector_sql_is_canonical(fn: CanonicalFunction, item: Vector) -> None:
    catalog = {fn.name: fn}
    context = SqlContext(
        path="vector",
        layer="mart",
        aliases=frozenset(),
        parameters=frozenset(),
        functions=catalog,
        enabled=("duckdb",),
        business_timezone=None,
    )
    assert check_sql(vector_sql(fn, item), context) == []
