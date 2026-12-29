"""Sends made-up sensitive values through the masking of the MCP server (SEC-001).

A table in memory has one column for every level that an agent may not see, and one of personal
data. It is asked for in the ways that got values out of other maskings: by name, by `*`, through an
alias, a function, a filter and a message of the engine.
"""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.agent.classification import Shown
from harness.core.agent.engine import DEFAULTS, plain, run
from harness.core.agent.masking import KEY, new_key
from harness.core.agent.policy import Permissions, Policies
from harness.core.agent.tables import Table, prepare
from harness.core.registry import load
from harness.errors import BindingNotInstalledError, HarnessError

ENGINE = "duckdb"
QUERIES = (
    "select * from canary",
    "select c from canary c",
    "with t as (select {0} as x from canary) select upper(x) || '' as y from t",
    "select substring(cast({0} as varchar), 2) as y from canary where {0} is not null",
    "select max({0}) as y from canary group by {0} having count(*) > 0",
    "select cast({0} as integer) as y from canary",
    "select count(*) as y from canary where {0} = '{1}' having count(*) > 0",
)


def leaks(policies: Policies) -> Iterator[str]:
    """Yield the level of every made-up value that got through. Without the engine, nothing."""
    if policies.classification is None:
        return
    permissions = Permissions((policies,), "dev")
    names = [level.name for level in policies.classification.levels]
    levels = [(name, False) for name in names if policies.treatment(name) != "plain"]
    levels += [(names[0], True)]
    values = {f"c{number}": f"KANARI{number}VALUE{number}" for number in range(len(levels))}
    columns = tuple(
        Shown(column, name, permissions.treatment([name], personal))
        for column, (name, personal) in zip(values, levels, strict=True)
    )
    try:
        engine = load("connectors", ENGINE)(
            name="canary", url="duckdb:///:memory:", read_only=False
        )
    except BindingNotInstalledError:
        return
    try:
        listed = ", ".join(f"'{value}' as {column}" for column, value in values.items())
        engine.execute(f"create table canary as select {listed}")
        table = Table("canary", columns, "canary")
        for (column, value), (name, personal) in zip(values.items(), levels, strict=True):
            if any(_shows(engine, table, query.format(column, value), value) for query in QUERIES):
                yield f"harness.personalData in `{name}`" if personal else name
    finally:
        engine.close()


def _shows(engine: object, table: Table, query: str, value: str) -> bool:
    """Tell whether a query shows a value, in its rows or in its error."""
    try:
        prepared = prepare(query, ENGINE, lambda _: table)
        params = {KEY: new_key()} if prepared.keyed else None
        result = run(engine, prepared.sql, params, max_rows=10, limits=DEFAULTS)
        if "= '" in query:  # a guess that finds a row says that the value is there
            return bool(result.rows)
        seen = str([[plain(cell) for cell in row] for row in result.rows])
    except HarnessError as error:
        seen = str(error)
    return value[1:].lower() in seen.lower()
