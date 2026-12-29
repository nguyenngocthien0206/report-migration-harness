"""NEU-002: the rules of canonical SQL (SPEC 7.1, 7.3, D-022, D-047), passing and failing cases.

Solved when (canonical-sql): a canonical file using a vendor function fails NEU-002 with a hint
suggesting the canonical function. sqlglot rewrites `ifnull`, `nvl` and `iif` when it parses and
maps `decimal` and `number` to one type, so those cases are found from the text the agent wrote.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.artifacts.platform import CanonicalFunction, FunctionCatalog
from harness.core.sql import SqlContext, check_sql
from harness.interfaces import Finding

PATH = "transforms/mart/retail/example.sql"
ZONE = "Asia/Ho_Chi_Minh"


def function(name: str, kind: str = "scalar", unsupported_on: tuple[str, ...] = ()) -> Any:
    data: dict[str, Any] = {
        "name": name,
        "signature": "(any) -> any",
        "semantics": f"Synthetic entry for {name}.",
        "nulls": "null in, null out",
        "vectors": [{"in": [1], "out": 1}],
        "unsupported_on": list(unsupported_on),
    }
    if kind != "scalar":
        data["kind"] = kind
    return CanonicalFunction.model_validate(data)


# A small synthetic catalog, so these tests do not depend on what the real one holds.
SCALARS = (
    "abs", "coalesce", "concat", "date_add", "date_diff", "date_trunc", "format_year_month",
    "hour_start", "lower", "nullif", "round", "round_half_even", "safe_divide", "substring",
    "timestamp_add", "to_local", "to_utc", "trim", "upper",
)  # fmt: skip
CATALOG: dict[str, CanonicalFunction] = {
    **{name: function(name) for name in SCALARS},
    **{name: function(name, "aggregate") for name in ("sum", "count", "min", "max", "avg")},
    **{name: function(name, "window") for name in ("row_number", "rank", "lag")},
    "only_off_fabric": function("only_off_fabric", unsupported_on=("fabric",)),
}


def query(expression: str, alias: str = "value") -> str:
    """Return `select <expression> as <alias> from orders`."""
    return " ".join(["select", expression, "as", alias, "from orders"])


def context(**changes: Any) -> SqlContext:
    base = SqlContext(
        path=PATH,
        layer="mart",
        aliases=frozenset({"orders", "customers"}),
        parameters=frozenset({"report_date"}),
        functions=CATALOG,
        enabled=("duckdb", "databricks"),
        business_timezone=ZONE,
    )
    return dataclasses.replace(base, **changes)


def check(sql: str, **changes: Any) -> list[Finding]:
    findings = check_sql(sql, context(**changes))
    for found in findings:
        assert found.rule == "NEU-002", found
        assert found.severity == "error", found
        assert found.message.strip() and found.hint.strip(), found
        where, _, line = found.location.partition(":")
        assert where == changes.get("path", PATH), found
        assert line == "" or (line.isdigit() and int(line) >= 1), found
    return findings


def passes(sql: str, **changes: Any) -> None:
    assert check(sql, **changes) == []


def fails(sql: str, *texts: str, line: int | None = None, **changes: Any) -> list[Finding]:
    findings = check(sql, **changes)
    assert findings, f"expected NEU-002 for: {sql}"
    matching = [
        f for f in findings if all(t.lower() in f"{f.message}\n{f.hint}".lower() for t in texts)
    ]
    assert matching, f"no finding with {texts}: {findings}"
    if line is not None:
        assert f"{changes.get('path', PATH)}:{line}" in [f.location for f in matching], matching
    return matching


def test_a_table_alias_renames_no_columns() -> None:
    fails("select t.b as b from orders as t(a, b)", "column list", line=1)


@pytest.mark.parametrize(
    "source",
    [
        "(orders as o join customers as c on o.customer_id = c.customer_id)",
        "orders as o join customers as c join orders as p on p.customer_id = c.customer_id "
        "on o.customer_id = c.customer_id",
    ],
)
def test_a_join_inside_a_join_is_refused(source: str) -> None:
    """The renderer reads the joins of a SELECT, and would lose this one."""
    fails(f"select o.region as region from {source}", "join inside")  # noqa: S608


def test_a_set_operation_matches_by_place() -> None:
    fails("select region from orders union all by name select region from customers", "by name")


# --- One SELECT statement ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "select order_id, region from orders",
        "SELECT order_id FROM orders WHERE region = 'HN'",
        "with by_region as (select region, count(*) as n from orders group by region)\n"
        "select region, n from by_region",
        "select o.order_id, c.customer_name from orders as o join customers as c"
        " on o.customer_id = c.customer_id",
        "select order_id from orders union all select order_id from customers",
        "select order_id, row_number() over (partition by region order by order_id) as rn"
        " from orders",
        "select region, sum(amount) as total from orders group by region"
        " having sum(amount) > 0 order by region limit 10",
        "select case when amount > 0 then 'positive' else 'other' end as sign from orders",
        "-- a comment line\nselect order_id /* inline */ from orders",
        "select order_id from orders;",
    ],
)
def test_one_select_with_ctes_joins_sets_windows_passes(sql: str) -> None:
    passes(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "select order_id from orders; select order_id from customers",
        "create table copy_of_orders as select order_id from orders",
        "create view v_orders as select order_id from orders",
        "insert into orders select order_id from customers",
        "update orders set region = 'HN'",
        "delete from orders where region = 'HN'",
        "drop table orders",
        "merge into orders using customers on orders.customer_id = customers.customer_id"
        " when matched then delete",
        "truncate table orders",
    ],
)
def test_ddl_dml_and_several_statements_fail(sql: str) -> None:
    fails(sql)


@pytest.mark.parametrize(
    "sql", ["", "-- only a comment", "select from where", "select (a from orders"]
)
def test_empty_or_unparsable_sql_fails(sql: str) -> None:
    fails(sql)


# --- Identifiers ------------------------------------------------------------------------------


def test_lowercase_snake_case_identifiers_pass_and_keywords_may_be_upper() -> None:
    passes("SELECT order_id AS order_id_2, region_code FROM orders AS o")


@pytest.mark.parametrize(
    ("sql", "name"),
    [
        ("select Order_Id from orders", "Order_Id"),
        ("select order_id as orderId from orders", "orderId"),
        ('select "order_id" from orders', "order_id"),
        ('select order_id as "Net Revenue" from orders', "Net Revenue"),
        ("select order_id from orders as O", "O"),
    ],
)
def test_upper_case_or_quoted_identifiers_fail(sql: str, name: str) -> None:
    fails(sql, name)


# --- Tables are input aliases or CTE names ----------------------------------------------------


def test_input_alias_and_cte_names_are_valid_tables() -> None:
    passes(
        "with recent as (select order_id from orders), named as (select order_id from recent)\n"
        "select r.order_id from recent as r join named using (order_id)"
    )


@pytest.mark.parametrize(
    ("sql", "table"),
    [
        ("select order_id from sales_order", "sales_order"),
        ("select order_id from dbo.orders", "dbo.orders"),
        ("select order_id from marts.orders", "marts.orders"),
        ("select order_id from orders join payments using (order_id)", "payments"),
        ("select order_id from (select order_id from stg_orders) as s", "stg_orders"),
    ],
)
def test_a_table_that_is_no_input_alias_fails(sql: str, table: str) -> None:
    found = fails(sql, table.rpartition(".")[2])
    # The hint tells the agent which aliases it may use.
    assert any("orders" in f.hint and "customers" in f.hint for f in found), found


def test_a_column_named_like_an_alias_or_a_table_is_a_column() -> None:
    passes("select orders, customers, sales_order from orders where orders > 0")


# --- Functions --------------------------------------------------------------------------------


def test_catalog_functions_pass_in_any_case_of_nesting() -> None:
    passes(
        "select round(safe_divide(sum(amount), count(*)), 2) as avg_amount,\n"
        "    format_year_month(to_local(ordered_at, :business_timezone)) as report_month,\n"
        "    lag(amount) over (order by ordered_at) as previous_amount,\n"
        "    coalesce(trim(region), 'none') as region\n"
        "from orders group by ordered_at, amount, region"
    )


@pytest.mark.parametrize(
    ("call", "canonical"),
    [
        ("ifnull(region, 'none')", "coalesce"),
        ("IFNULL(region, 'none')", "coalesce"),
        ("nvl(region, 'none')", "coalesce"),
        ("isnull(region, 'none')", "coalesce"),
        ("dateadd(day, 1, ordered_at)", "date_add"),
        ("datediff(day, ordered_at, shipped_at)", "date_diff"),
        ("date_format(ordered_at, 'yyyy-MM')", "format_year_month"),
        ("strftime(ordered_at, '%Y-%m')", "format_year_month"),
        ("to_char(ordered_at, 'YYYY-MM')", "format_year_month"),
        ("format(ordered_at, 'yyyy-MM')", "format_year_month"),
        ("convert_timezone('UTC', 'Asia/Ho_Chi_Minh', ordered_at)", "to_local"),
        ("from_utc_timestamp(ordered_at, 'Asia/Ho_Chi_Minh')", "to_local"),
        ("iif(amount > 0, 1, 0)", "case"),
    ],
)
def test_vendor_function_fails_with_a_hint_naming_the_canonical_function(
    call: str, canonical: str
) -> None:
    vendor = call.split("(")[0]
    found = check(query(call))
    named = [f for f in found if vendor.lower() in f.message.lower()]
    assert named, f"no finding names `{vendor}` as written: {found}"
    assert any(canonical in f.hint.lower() for f in named), named


@pytest.mark.parametrize(
    "call", ["getdate()", "now()", "current_timestamp", "current_date", "current_timestamp()"]
)
def test_current_time_fails_with_a_hint_to_pass_a_parameter(call: str) -> None:
    found = check(query(call, "loaded_at"))
    assert found, call
    assert any(":" in f.hint and "parameter" in f.hint.lower() for f in found), found


@pytest.mark.parametrize("call", ["random()", "rand()"])
def test_random_fails(call: str) -> None:
    fails(query(call, "r"), call.split("(")[0])


def test_unknown_function_fails_and_names_it() -> None:
    fails("select levenshtein(region, 'HN') as distance from orders", "levenshtein")


@pytest.mark.parametrize(
    "sql",
    [
        "select coalesce(region, 'none') as region from orders",
        "select nvl_flag, iif_count, ifnull_total from orders",
        "select 'ifnull(region, 0) and nvl(x)' as note from orders",
        "-- ifnull(region, 0) was used by the legacy view\nselect region from orders",
        "select case when amount > 0 then 1 else 0 end as positive from orders",
    ],
)
def test_vendor_names_in_columns_strings_or_comments_are_no_calls(sql: str) -> None:
    passes(sql)


def test_each_vendor_call_is_reported_once_at_its_line() -> None:
    sql = (
        "select\n    order_id,\n    ifnull(region, 'none') as region,\n"
        "    nvl(amount, 0) as amount\nfrom orders"
    )
    found = check(sql)
    ifnull = [f.location for f in found if "ifnull" in f.message.lower()]
    nvl = [f.location for f in found if "nvl" in f.message.lower()]
    assert ifnull == [f"{PATH}:3"], found
    assert nvl == [f"{PATH}:4"], found


# --- CAST types -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "type_name",
    ["string", "integer", "number(18, 2)", "number(38,6)", "boolean", "date", "timestamp"],
)
def test_odcs_logical_types_in_cast_pass(type_name: str) -> None:
    passes(query(f"cast(amount as {type_name})"))


@pytest.mark.parametrize(
    "type_name",
    [
        "decimal(18, 2)", "numeric(18, 2)", "varchar", "varchar(20)", "text", "int", "bigint",
        "double", "float", "datetime", "timestamp_ntz", "bool",
    ],
)  # fmt: skip
def test_other_type_names_in_cast_fail(type_name: str) -> None:
    fails(query(f"cast(amount as {type_name})"), type_name.split("(")[0])


def test_decimal_gets_a_hint_to_number() -> None:
    # sqlglot reads `decimal` and `number` as the same type, so only the text tells them apart.
    found = fails("select cast(amount as decimal(18, 2)) as value from orders", "decimal")
    assert any("number" in f.hint for f in found), found


# --- select *, limit, templating ---------------------------------------------------------------


def test_select_star_passes_in_staging() -> None:
    passes("select * from orders", layer="staging")


@pytest.mark.parametrize("layer", ["mart", "intermediate"])
@pytest.mark.parametrize("sql", ["select * from orders", "select o.* from orders as o"])
def test_select_star_fails_outside_staging(sql: str, layer: str) -> None:
    fails(sql, "*", layer=layer)


def test_count_star_is_no_select_star() -> None:
    passes("select count(*) as n from orders")


def test_limit_in_the_outermost_select_passes() -> None:
    passes(
        "with t as (select order_id from orders) select order_id from t order by order_id limit 5"
    )


@pytest.mark.parametrize(
    "sql",
    [
        "with t as (select order_id from orders limit 5) select order_id from t",
        "select order_id from (select order_id from orders limit 5) as s",
    ],
)
def test_limit_inside_fails(sql: str) -> None:
    fails(sql, "limit")


@pytest.mark.parametrize(
    "relation", ["{{ ref('orders') }}", "{{ source('salesdb', 'sales_order') }}", "ref('orders')"]
)
def test_tool_templating_fails_at_its_line(relation: str) -> None:
    fails(f"select order_id\nfrom {relation}", line=2)


# --- Parameters -------------------------------------------------------------------------------


def test_declared_parameter_passes() -> None:
    passes("select order_id from orders where ordered_at < :report_date")


def test_undeclared_parameter_fails_and_names_it() -> None:
    fails("select order_id from orders\nwhere ordered_at < :cutoff_date", "cutoff_date", line=2)


def test_business_timezone_passes_when_the_output_contract_declares_it() -> None:
    passes("select to_local(ordered_at, :business_timezone) as local_at from orders")


def test_business_timezone_fails_without_a_declared_zone() -> None:
    fails(
        "select\n    to_local(ordered_at, :business_timezone) as local_at\nfrom orders",
        "business_timezone",
        "harness.businessTimezone",
        line=2,
        business_timezone=None,
    )


def test_a_transform_may_not_declare_business_timezone_itself() -> None:
    found = fails(
        "select to_local(ordered_at, :business_timezone) as local_at from orders",
        "business_timezone",
        parameters=frozenset({"report_date", "business_timezone"}),
    )
    assert any("harness.businessTimezone" in f"{f.message} {f.hint}" for f in found), found


def test_declaring_business_timezone_fails_even_when_unused() -> None:
    fails(
        "select order_id from orders",
        "business_timezone",
        parameters=frozenset({"business_timezone"}),
    )


# --- unsupported_on (SPEC 7.3) ----------------------------------------------------------------


def test_function_unsupported_on_an_enabled_platform_fails() -> None:
    fails(
        "select only_off_fabric(amount) as value from orders",
        "only_off_fabric",
        "fabric",
        enabled=("duckdb", "fabric"),
    )


def test_function_unsupported_only_on_a_disabled_platform_passes() -> None:
    passes("select only_off_fabric(amount) as value from orders", enabled=("duckdb", "snowflake"))


# --- Locations --------------------------------------------------------------------------------


def test_location_carries_the_path_given_in_the_context() -> None:
    other = "transforms/staging/sales/other.sql"
    found = check("select order_id\nfrom orders\nwhere x = getdate()", path=other)
    assert found
    assert {f.location for f in found} == {f"{other}:3"}


# --- The example project, with the repository catalog ------------------------------------------

EXAMPLES = Path(__file__).resolve().parents[1] / "fixtures" / "examples"
REPOSITORY_CATALOG = Path(__file__).resolve().parents[2] / "platforms/_canonical/functions.yaml"
ENABLED = ("duckdb", "databricks", "fabric", "snowflake", "bigquery", "clickhouse")


def repository_catalog() -> dict[str, CanonicalFunction]:
    data = YAML(typ="safe", pure=True).load(REPOSITORY_CATALOG.read_text(encoding="utf-8"))
    return {f.name: f for f in FunctionCatalog.model_validate(data).functions}


@pytest.mark.parametrize(
    ("file", "layer", "aliases", "zone"),
    [
        ("transforms/staging/sales/stg_salesdb__sales_order.sql", "staging", "sales_order", None),
        ("transforms/mart/retail/mart_monthly_net_revenue.sql", "mart", "orders", ZONE),
    ],
)
def test_example_sql_passes_with_the_repository_catalog(
    file: str, layer: str, aliases: str, zone: str | None
) -> None:
    sql = (EXAMPLES / file).read_text(encoding="utf-8")
    found = check_sql(
        sql,
        SqlContext(
            path=file,
            layer=layer,
            aliases=frozenset({aliases}),
            parameters=frozenset(),
            functions=repository_catalog(),
            enabled=ENABLED,
            business_timezone=zone,
        ),
    )
    assert found == []


# --- Syntax the parser reads but canonical SQL forbids (spec-guardian review) -------------------

DATED = {"ordered_at": "timestamp", "order_date": "date", "amount": "number"}


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        (
            "select order_id from orders qualify row_number() over (order by order_id) = 1",
            "qualify",
        ),
        ("select region, count(*) as n from orders group by all", "group by all"),
        (
            "select region, status from orders union all by name select status, region from orders",
            "by name",
        ),
        ("select distinct on (region) region from orders", "distinct on"),
        ("select order_id from orders where region ilike 'h%'", "ilike"),
        ("select order_id from orders where region rlike '^H'", "regular expression"),
        ("select tags[1] as first_tag from orders", "subscript"),
        ("select order_date + interval 1 day as next_day from orders", "interval"),
        ("select order_id from orders tablesample (10 percent)", "tablesample"),
        ("select current_user as who from orders", "current_user"),
    ],
)
def test_vendor_syntax_fails(sql: str, text: str) -> None:
    fails(sql, text)


@pytest.mark.parametrize("clock", ["sysdate", "localtimestamp", "localtime", "systimestamp"])
def test_clock_words_fail_with_a_hint_to_pass_a_parameter(clock: str) -> None:
    found = fails(query(clock, "loaded_at"), clock)
    assert any("parameter" in f.hint.lower() for f in found), found


@pytest.mark.parametrize(
    "sql",
    [
        "select order_id from orders where order_date > '2026-01-01'",
        "select order_id from orders where ordered_at = '2026-01-01 00:00:00'",
        "select order_id from orders where order_date between '2026-01-01' and '2026-01-31'",
        "select order_id from orders where order_date in ('2026-01-01', '2026-01-02')",
    ],
)
def test_implicit_casts_between_text_and_dates_fail(sql: str) -> None:
    found = fails(sql, "text", columns=DATED)
    assert any("cast(" in f.hint for f in found), found


@pytest.mark.parametrize(
    "sql",
    [
        "select order_date + 1 as next_day from orders",
        "select order_date - 7 as week_before from orders",
        "select ordered_at - ordered_at as gap from orders",
    ],
)
def test_arithmetic_on_dates_fails_with_a_hint_to_date_add(sql: str) -> None:
    found = fails(sql, "date", columns=DATED)
    assert any("date_add" in f.hint for f in found), found


def test_explicit_casts_and_number_arithmetic_pass() -> None:
    passes(
        "select order_id, amount + 1 as more from orders"
        " where order_date > cast('2026-01-01' as date)",
        columns=DATED,
    )


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("select round(amount) as r from orders", "arguments"),
        ("select round_half_even(amount, 0, 1) as r from orders", "not 3"),
        # sqlglot refuses it already while parsing.
        ("select nullif(region) as r from orders", "nullif"),
        ("select substring(region) as r from orders", "substring"),
        ("select substring(region, 1) as r from orders", "substring"),
        ("select substring(region, 1, 2, 3) as r from orders", "substring"),
        ("select hour_start() as r from orders", "hour_start"),
        ("select hour_start(ordered_at, 'hour') as r from orders", "hour_start"),
        ("select timestamp_add('day', ordered_at) as r from orders", "timestamp_add"),
        ("select timestamp_add('day', 1, ordered_at, 2) as r from orders", "timestamp_add"),
    ],
)
def test_catalog_functions_check_their_argument_count(sql: str, text: str) -> None:
    fails(sql, text)


@pytest.mark.parametrize(
    "call",
    [
        "substring(region, 1, 6)",
        "substring(region, 2, 0)",  # the lowest start is 1, the lowest length 0
        "substring(trim(region), order_id, order_id + 1)",  # not known before it runs
        "hour_start(ordered_at)",
        "hour_start(to_local(ordered_at, :business_timezone))",
    ],
)
def test_substring_and_hour_start_pass(call: str) -> None:
    passes(query(call))


@pytest.mark.parametrize(
    "call",
    [
        "substring(region, 0, 2)",
        "substring(region, -1, 2)",
        "substring(region, 1, -1)",
        "substring(region, (0), 2)",
        "substring(region, (-1), 2)",
        "upper(substring(region, 0, 2))",
    ],
)
def test_a_substring_that_platforms_cut_differently_fails(call: str) -> None:
    """A start before the text counts from the end on some platforms and is empty on others."""
    found = fails(f"select\n    {call} as value\nfrom orders", "substring", "1 or later", line=2)
    assert len(found) == 1, found


TIMESTAMP_UNITS = ("second", "minute", "hour", "day")


@pytest.mark.parametrize("unit", TIMESTAMP_UNITS)
@pytest.mark.parametrize("count", ["1", "-7", "order_id", "-:lookback_days"])
def test_timestamp_add_takes_a_unit_of_fixed_length(unit: str, count: str) -> None:
    parameters = frozenset({"lookback_days"})
    passes(query(f"timestamp_add('{unit}', {count}, ordered_at)"), parameters=parameters)
    passes(
        query(f"case when shipped_at >= timestamp_add('{unit}', {count}, ordered_at) then 1 end"),
        parameters=parameters,
        columns=DATED | {"shipped_at": "timestamp"},
    )


@pytest.mark.parametrize("unit", ["week", "month", "quarter", "year", "millisecond", "days"])
def test_timestamp_add_refuses_every_other_unit_and_names_its_own(unit: str) -> None:
    """A month has no fixed length, so it is no elapsed time; the units of `date_add` differ."""
    found = fails(query(f"timestamp_add('{unit}', 1, ordered_at)"), f"'{unit}'", *TIMESTAMP_UNITS)
    assert len(found) == 1, found


@pytest.mark.parametrize("unit", ["region", "day", "7", ":unit"])
def test_the_unit_of_timestamp_add_is_a_quoted_word(unit: str) -> None:
    fails(
        query(f"timestamp_add({unit}, 1, ordered_at)"),
        "unit",
        "quoted",
        parameters=frozenset({"unit"}),
    )


def test_a_wrong_unit_of_timestamp_add_is_found_inside_an_expression_at_its_line() -> None:
    fails(
        "select\n    order_id\nfrom orders\n"
        "where shipped_at >= timestamp_add('month', -1, ordered_at)",
        "'month'",
        line=4,
    )


@pytest.mark.parametrize("unit", ["second", "minute", "hour"])
def test_date_add_still_takes_no_unit_below_a_day(unit: str) -> None:
    """It returns a date, which would lose the time."""
    fails(query(f"date_add('{unit}', 1, ordered_at)"), f"'{unit}'")


def test_unknown_time_zone_fails() -> None:
    fails("select to_local(ordered_at, 'Mars/Olympus') as t from orders", "Mars/Olympus")


@pytest.mark.parametrize(
    "sql",
    [
        "with by_region(region, n) as (select region, count(*) from orders group by region)"
        " select region, n from by_region",
        "select order_id from orders where amount > some (select amount from customers)",
    ],
)
def test_cte_column_lists_and_some_are_no_calls(sql: str) -> None:
    passes(sql)


def test_business_timezone_in_staging_explains_that_only_marts_declare_it() -> None:
    found = fails(
        "select to_local(ordered_at, :business_timezone) as t from orders",
        "business_timezone",
        layer="staging",
        business_timezone=None,
    )
    assert any("Only marts" in f.hint for f in found), found


def test_a_kept_function_with_the_right_argument_count_passes() -> None:
    # Regression: the name of an anonymous call was counted as an argument.
    passes("select round_half_even(amount, 0) as r from orders")


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("select cast(ordered_at as timestamp with time zone) as t from orders", "time zone"),
        ("select cast(region as string(10)) as r from orders", "string(10)"),
        ("select timestamptz '2026-01-01 00:00:00' as t from orders", "timestamptz"),
        ("select time '10:00:00' as t from orders", "time"),
    ],
)
def test_cast_types_are_checked_whole(sql: str, text: str) -> None:
    fails(sql, text, "ODCS logical type")


@pytest.mark.parametrize(
    "sql",
    [
        "select cast(amount as number(18, 2)) as a from orders",
        "select cast(amount as number(18)) as a from orders",
        "select order_id from orders where order_date >= date '2026-01-01'",
        "select order_id from orders where ordered_at >= timestamp '2026-01-01 00:00:00'",
    ],
)
def test_logical_types_and_typed_literals_pass(sql: str) -> None:
    passes(sql)


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("select ordered_at at time zone 'UTC' as u from orders", "to_local"),
        ("select order_id from orders where region = @region", ":name"),
        ("select order_id from orders with (nolock)", "table hint"),
        ("select region collate de as r from orders", "collate"),
        ("select order_id from orders where region similar to 'H%'", "similar to"),
        ("select order_id from orders where region glob 'H*'", "glob"),
        ("select region || '-' as r from orders", "concat"),
        ("select order_id % 2 as parity from orders", "%"),
        ("select count(*) filter (where amount > 0) as n from orders", "filter"),
        ("with recursive r as (select 1 as n) select n from r", "recursive"),
    ],
)
def test_more_vendor_syntax_fails(sql: str, text: str) -> None:
    found = fails(sql, text)
    assert len(found) == 1, found  # one finding per construct, not one per part


def test_arithmetic_on_a_date_literal_fails() -> None:
    fails("select date '2026-01-01' + 1 as d from orders", "date_add")


def test_order_by_is_allowed_in_the_final_select_only() -> None:
    fails(
        "with o as (select order_id from orders order by order_id) select order_id from o",
        "final select",
    )
    fails("select order_id from (select order_id from orders order by order_id) as s", "final")
    passes("select order_id from orders order by order_id limit 10")
    passes(
        "select order_id, row_number() over (partition by region order by order_id"
        " rows between unbounded preceding and current row) as n from orders"
    )


def test_a_cte_may_reuse_a_date_column_name_for_text() -> None:
    passes(
        "with m as (select format_year_month(order_date) as order_date from orders)"
        " select order_date from m where order_date = '2026-01'"
    )


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("select connect_by_root region as r from orders", "connect_by_root"),
        ("select session_user as who from orders", "session"),
        ("select user as who from orders", "session"),
        ("select current_schema as s from orders", "session"),
    ],
)
def test_functions_without_parentheses_and_session_names_fail(sql: str, text: str) -> None:
    fails(sql, text)


def test_a_qualified_column_named_like_the_session_passes() -> None:
    passes("select o.user as account from orders as o")


def test_rollup_and_fetch_are_refused_by_the_allowlist() -> None:
    found = fails("select region, sum(amount) as a from orders group by rollup (region)", "rollup")
    assert all("function" not in f.message for f in found), found
    fails("select order_id from orders fetch first 10 rows only", "fetch")
