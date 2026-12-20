"""Compare inferred types with what SQL Server 2019 said about the same expressions.

`server_answers.json` holds the output of `sys.dm_exec_describe_first_result_set`, run on
2026-12-20 against `mcr.microsoft.com/mssql/server:2019-latest`. `numeric` is written `decimal`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tsql_support import analyze, columns_of

ANSWERS = json.loads(Path(__file__).with_name("server_answers.json").read_text(encoding="utf-8"))
QUARTER = "CREATE FUNCTION dbo.fn_QuarterStart (@q char(6)) RETURNS date AS BEGIN RETURN NULL END"
STORE = Path(__file__).parents[2] / "inventory/sources/sqlserver/SalesDB/tables/dbo.Store.sql"
# The harness says `unknown` for these, so a person looks. Anything else has to be right.
NO_RULE = 30


def ask(query: str) -> Any:
    return analyze(
        ANSWERS["table"],
        QUARTER,
        STORE.read_text(encoding="utf-8"),
        f"CREATE PROC dbo.X AS {query}",
    )


def wrong(found: list[tuple[str, str, bool]], expected: list[list[Any]]) -> list[Any]:
    """Columns with another type or nullability. An unknown type makes no claim."""
    assert len(found) == len(expected)
    return [
        (one, two)
        for one, two in zip(found, expected, strict=True)
        if one[1] != "unknown" and [one[1], one[2]] != two[1:]
    ]


def test_expressions() -> None:
    errors, unknown = [], []
    for expression, kind, nullable in ANSWERS["expressions"]:
        facts = ask(f"SELECT {expression} AS c FROM dbo.P p")  # noqa: S608 - only parsed
        found = columns_of(facts)
        if found[0][1] == "unknown":
            unknown.append(expression)
            assert facts.review, expression
        elif found[0][1:] != (kind, nullable):
            errors.append((expression, found[0][1:], (kind, nullable)))
    assert errors == []
    assert len(unknown) <= NO_RULE, unknown


@pytest.mark.parametrize("case", ANSWERS["queries"], ids=lambda case: case["name"])
def test_queries(case: dict[str, Any]) -> None:
    facts = ask(case["query"])
    assert len(facts.result_sets) == 1
    found = columns_of(facts)
    if case["name"] in ("xml", "json"):
        assert found[0][1] == "unknown"
        return
    assert wrong(found, case["columns"]) == []
    names = [column[0] or "(no column name)" for column in case["columns"]]
    assert [column[0] for column in found] == names
