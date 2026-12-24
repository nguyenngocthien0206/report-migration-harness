"""What a recon may call equal (SPEC 25.1, 25.2): values, tolerances, rounding, nothing at all.

Each case is a recon on two small tables. The left and the right side are often the same table with
another filter, so that both have a column of the type under test.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "recon"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from breaks_support import (  # noqa: E402
    ACCEPT,
    GROSS,
    ORDERS,
    RECON,
    RECON_FILE,
    current,
    records,
    run_tiny,
    spec_with,
    staging,
    tiny_project,
    update,
    write,
)
from estate_project import Project  # noqa: E402
from recon_support import (  # noqa: E402
    MART,
    MART_CONTRACT,
    MASK,
    RESULTS,
    Line,
    check_line,
    column,
    execute,
    number,
    query,
    unit,
)
from signoff_support import harness  # noqa: E402

from harness.core.artifacts.operations import ReconSpec  # noqa: E402
from harness.core.loading import parse_yaml  # noqa: E402

RIGHT = "right: {ref: mart.retail.monthly_net_revenue}\n"
GRAIN = 'grain: [report_month]\nleft_grain_expr: {report_month: "format_year_month(order_date)"}\n'
BRIDGE = (
    "bridge:\n  - {name: nobody, description: Names no row.,"
    ' predicate: "order_id = 99", expected: reduces}\n'
)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tiny_project(tmp_path_factory.mktemp("model") / "base")


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


# --- values that are no finite numbers ------------------------------------------------------------


def one_total(root: Path, expression: str, right_filter: str, code: int, bridge: str = "") -> Line:
    """Compare one expression over all orders with the same one over some of them."""
    measure = f'  - {{name: value, left_expr: "{expression}", right_expr: "{expression}"}}\n'
    spec = spec_with(
        (RIGHT, f'right: {{ref: in.sales.orders, filter: "{right_filter}"}}\n'),
        (GRAIN, "grain: []\n"),
        (GROSS + ORDERS, measure + bridge),
    )
    write(root, RECON_FILE, spec)
    (line,) = run_tiny(root, code)["lines"]
    found: Line = line
    return found


ALL, SOME = "true", "order_id < 3"


@pytest.mark.parametrize("expression", ["max(order_date)", "max(region_code)", "max(ordered_at)"])
def test_equal_dates_and_texts_tie_out(root: Path, expression: str) -> None:
    line = one_total(root, expression, ALL, 0)
    assert line["left"] == line["right"]
    assert line["left"]


@pytest.mark.parametrize(
    ("expression", "values"),
    [
        ("max(order_date)", ("2026-02-06", "2026-01-06")),
        ("max(order_status)", ("late", "fulfilled")),
    ],
)
def test_other_dates_and_texts_fail(root: Path, expression: str, values: tuple[str, str]) -> None:
    """They cannot be subtracted, and that must not read as no difference."""
    execute(
        Project(root),
        "update dev_staging.stg_salesdb__sales_order set order_status = 'late' where order_id = 3",
    )
    line = one_total(root, expression, SOME, 1)
    assert (line["left"], line["right"]) == values
    assert (line["passed"], line["diff"], line["unexplained"]) == (False, None, None)
    assert line["detail"]
    (record,) = records(root)
    assert (record["diff"], record["unexplained"]) == (None, None)


@pytest.mark.parametrize("value", ["nan", "infinity", "-infinity"])
@pytest.mark.parametrize("right_filter", [ALL, SOME], ids=["both sides", "one side"])
def test_a_number_that_is_not_finite_never_ties_out(
    root: Path, value: str, right_filter: str
) -> None:
    """Also when both sides have it: a broken total equals every other broken total."""
    amount = f"case when order_id = 3 then '{value}'::double else gross_amount::double end"
    staging(root, f"select * replace ({amount} as gross_amount) from {{old}}")  # noqa: S608
    line = one_total(root, "sum(gross_amount)", right_filter, 1)
    assert (line["passed"], line["diff"], line["unexplained"]) == (False, None, None)
    assert line["detail"]


@pytest.mark.parametrize(("named", "code"), [("true", 1), ("false", 0)])
def test_a_bridge_cannot_explain_a_date(root: Path, named: str, code: int) -> None:
    """The items of a bridge are amounts, so nobody could tell what they did to a date."""
    bridge = "bridge:\n  - {name: some, description: Some orders.,"
    bridge += f' predicate: "{named}", expected: reduces}}\n'
    line = one_total(root, "max(order_date)", ALL, code, bridge)
    assert line["passed"] is (code == 0)
    assert ("bridge" in line["detail"]) is (code == 1), "it says why two equal dates fail"


# --- a partition on one side only -----------------------------------------------------------------


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_partition_without_a_value_is_still_a_partition(root: Path, side: str) -> None:
    """March has a row on one side, and its total is null. No `counts` and no count tell so."""
    write(root, RECON_FILE, spec_with((ORDERS, "")))
    if side == "left":
        staging(
            root,
            "select * from {old} union all select * replace (4 as order_id,"
            " date '2026-03-01' as order_date, null as gross_amount) from {old} where order_id = 3",
        )
    else:
        execute(Project(root), f"insert into {MART} values ('2026-03', 'HN', null, null)")  # noqa: S608
    found = run_tiny(root, 1)
    (line,) = [line for line in found["lines"] if not line["passed"]]
    assert (line["partition"], line["measure"]) == ({"report_month": "2026-03"}, "gross")
    assert line["detail"]
    assert len(found["changes"]["opened"]) == 1


# --- nothing compared -----------------------------------------------------------------------------


@pytest.mark.parametrize("counts", ["true", "false"])
@pytest.mark.parametrize("level", ["L2", "L4"])
def test_two_empty_sides_are_not_green(root: Path, level: str, counts: str) -> None:
    name = RECON.replace("l2", level.lower())
    spec = spec_with(("level: L2", f"level: {level}"), ("counts: false", f"counts: {counts}"))
    write(root, RECON_FILE, spec.replace(RECON, name))
    execute(
        Project(root),
        "delete from dev_staging.stg_salesdb__sales_order",
        f"delete from {MART}",  # noqa: S608
    )
    data = harness(root, "recon", "run", "--id", name, code=1).data
    (line,) = data["recons"][0]["lines"]
    shown = {key: line[key] for key in ("partition", "measure", "left", "right", "passed")}
    assert shown == {
        "partition": {},
        "measure": "partitions",
        "left": "0",
        "right": "0",
        "passed": False,
    }
    assert "nothing was compared" in line["detail"]


def test_two_empty_sides_without_a_grain_are_not_green(root: Path) -> None:
    """An aggregate over no rows is still one row: null on both sides, and equal."""
    write(root, RECON_FILE, spec_with((GRAIN, "grain: []\n"), (ORDERS, "")))
    execute(
        Project(root),
        "delete from dev_staging.stg_salesdb__sales_order",
        f"delete from {MART}",  # noqa: S608
    )
    found = run_tiny(root, 1)
    assert [line["passed"] for line in found["lines"]] == [False]


EMPTY_SPEC = spec_with(("measures:\n", ""), (GROSS, ""), (ORDERS, ""))


def test_a_spec_that_compares_nothing_is_refused(root: Path) -> None:
    with pytest.raises(ValidationError):
        ReconSpec.model_validate(parse_yaml(EMPTY_SPEC).data)
    write(root, RECON_FILE, EMPTY_SPEC)
    findings = harness(root, "lint", code=1).data["findings"]
    errors = [item for item in findings if item["severity"] == "error"]
    assert {item["location"].partition(":")[0] for item in errors} == {RECON_FILE}


@pytest.mark.parametrize(
    "spec",
    [
        EMPTY_SPEC.replace("counts: false", "counts: true"),
        spec_with((GROSS, "")),
        EMPTY_SPEC + "checksums: {columns: [amount_vnd], method: row_hash}\n",
    ],
    ids=["counts", "a measure", "checksums"],
)
def test_one_thing_to_compare_is_enough(spec: str) -> None:
    assert ReconSpec.model_validate(parse_yaml(spec).data)


@pytest.mark.parametrize("level", ["L0", "L1", "L4"])
def test_a_run_that_compared_nothing_is_an_error(root: Path, level: str) -> None:
    """L0 and L1 wait for a load, and there is no L4. Exit 0 would read as: it ties out."""
    run = harness(root, "recon", "run", "--level", level, code=2)
    assert re.search("nothing|no reconciliation", run.message, re.IGNORECASE), run.message
    assert records(root) == []


# --- a tolerance that shows the amount ------------------------------------------------------------

SHARE = GROSS.replace("}\n", ", rel_tolerance: 0.0123, reason: Synthetic.}\n")
FIXED = GROSS.replace("}\n", ", abs_tolerance: 2, reason: Synthetic.}\n")


@pytest.mark.parametrize(("measure", "shown"), [(SHARE, MASK), (FIXED, "2")], ids=["rel", "abs"])
def test_a_relative_tolerance_hides_with_its_amount(root: Path, measure: str, shown: str) -> None:
    """300 with 1.23 percent gives 3.69, so whoever reads the tolerance knows the 300."""
    Project(root).edit(
        MART_CONTRACT,
        lambda data: column(data, "net_revenue").update(classification="confidential"),
    )
    write(root, RECON_FILE, spec_with((GROSS, measure)))
    found = run_tiny(root, 0)
    lines = [line for line in found["lines"] if line["measure"] == "gross"]
    assert [(line["left"], line["tolerance"]) for line in lines] == [(MASK, shown)] * 2
    paths = harness(root, "recon", "report").data["paths"]
    texts = [(root / path).read_text(encoding="utf-8") for path in paths]
    texts.append((root / RESULTS / f"{RECON}.json").read_text(encoding="utf-8"))
    for text in texts:
        assert not re.search(r"\b(3\.69|4\.92)", text)
    assert all(f"tolerance {shown}" in text for text in texts[:-1])


def test_a_relative_tolerance_of_an_open_amount_is_shown(root: Path) -> None:
    write(root, RECON_FILE, spec_with((GROSS, SHARE)))
    lines = [line for line in run_tiny(root, 0)["lines"] if line["measure"] == "gross"]
    assert [line["tolerance"] for line in lines] == ["3.69", "4.92"]


# --- totals of doubles ----------------------------------------------------------------------------

COUNT = 3000
THIRD = "bridge:\n  - {name: third, description: Every third row.,"
THIRD += ' predicate: "customer_id = 0", expected: reduces}\n'


def doubles(root: Path, order: str) -> float:
    """Fill staging with amounts that no double holds exactly, in some order. Return the total."""
    staging(
        root,
        "select i as order_id, timestamp '2026-01-05 03:00' as ordered_at,"  # noqa: S608
        " date '2026-01-05' as order_date, 'HN' as region_code, i % 3 as customer_id,"
        " (i * 7919 % 1000003) * 100 / 7::double as gross_amount, 'fulfilled' as order_status,"
        f" false as is_deleted from range(1, {COUNT + 1}) t(i) order by i {order}",
    )
    ((total,),) = query(
        Project(root), "select sum(gross_amount) from dev_staging.stg_salesdb__sales_order"
    )
    return float(total)


def test_the_order_of_the_rows_changes_nothing(root: Path) -> None:
    """The last digits of a total of doubles depend on it. An accepted break must stay so."""
    write(root, RECON_FILE, spec_with((ORDERS, THIRD)))
    first_total = doubles(root, "asc")
    first = run_tiny(root, 1)
    names = first["changes"]["opened"]
    for name in names:
        update(root, name, *ACCEPT)
    kept = {name: current(root, name)["fingerprint"] for name in names}
    assert doubles(root, "desc") != first_total, "the case proves nothing without noise"
    second = run_tiny(root, 1)
    assert second["lines"] == first["lines"]
    assert second["changes"]["reopened"] == []
    assert {name: current(root, name)["fingerprint"] for name in names} == kept
    for line in second["lines"]:
        check_line(line)


def test_a_total_of_doubles_keeps_twelve_digits(root: Path) -> None:
    write(root, RECON_FILE, spec_with((ORDERS, THIRD)))
    total = doubles(root, "asc")
    (line,) = [x for x in run_tiny(root, 1)["lines"] if x["partition"]["report_month"] == "2026-01"]
    step = unit(line)
    assert 0 < step < 1
    shown = [line["left"], line["bridge"][0]["contribution"]]
    assert [number(value) % step for value in shown] == [0, 0]
    assert abs(Decimal(line["left"]) - Decimal(repr(total))) <= Decimal(float(step)) / 2


@pytest.mark.parametrize(
    ("amount", "code"),
    [("300.0000000001", 0), ("300.000001", 1), ("300.00000001", 1), ("299.9999999999", 0)],
)
def test_noise_ties_out_and_a_small_difference_does_not(root: Path, amount: str, code: int) -> None:
    """300 has nine digits after the point left, and at most eight are kept."""
    staging(
        root,
        f"select * replace (case order_id when 1 then '{amount}' when 2 then '0'"  # noqa: S608
        " else '400' end::double as gross_amount) from {old}",
    )
    run_tiny(root, code)


@pytest.mark.parametrize(("off", "code"), [("0", 0), ("0.2", 1)])
def test_a_large_total_with_cents_ties_out(root: Path, off: str, code: int) -> None:
    """Ten billion keep one decimal, and that rounding must not eat a tolerance of half a cent."""
    amount = "(order_id * 11111111111.13)::decimal(18,2) as gross_amount"
    staging(root, f"select * replace ({amount}) from {{old}}")  # noqa: S608
    execute(
        Project(root),
        "alter table dev_marts.mart_monthly_net_revenue alter net_revenue type decimal(18,2)",
        "update dev_marts.mart_monthly_net_revenue m set net_revenue = (select"  # noqa: S608
        f" round(sum(gross_amount / 1.1), 2) + {off} from dev_staging.stg_salesdb__sales_order s"
        " where strftime(s.order_date, '%Y-%m') = m.report_month)",
    )
    gross = GROSS.replace("sum(gross_amount)", "sum(gross_amount / 1.1)")
    gross = gross.replace("}\n", ", abs_tolerance: 0.005, reason: Rounded to cents.}\n")
    write(root, RECON_FILE, spec_with((GROSS, gross)))
    run_tiny(root, code)


@pytest.mark.parametrize("amount", ["1e30", "1e200"])
def test_a_huge_total_does_not_crash(root: Path, amount: str) -> None:
    staging(root, f"select * replace ('{amount}'::double as gross_amount) from {{old}}")  # noqa: S608
    found = run_tiny(root, 1)
    assert [line["passed"] for line in found["lines"] if line["measure"] == "gross"] == [False] * 2


def test_exact_decimals_keep_every_digit(root: Path) -> None:
    """Only doubles are rounded: one dong in a hundred billion billion is a difference."""
    big = "100000000000000000000"
    staging(root, f"select * replace ({big}::decimal(38,2) as gross_amount) from {{old}}")  # noqa: S608
    execute(
        Project(root),
        f"alter table {MART} alter net_revenue type decimal(38,2)",
        f"update {MART} set net_revenue = 2 * {big}::decimal(38,2) + 1"  # noqa: S608
        " where report_month = '2026-01'",
        f"update {MART} set net_revenue = {big} where report_month = '2026-02'",  # noqa: S608
    )
    lines = [x for x in run_tiny(root, 1)["lines"] if x["measure"] == "gross"]
    assert [(line["passed"], line["diff"]) for line in lines] == [(False, "1"), (True, "0")]


def test_the_json_has_no_number_that_json_does_not_know(root: Path) -> None:
    """`NaN` and `Infinity` are no JSON. Most readers refuse the whole file."""
    staging(root, "select * replace ('nan'::double as gross_amount) from {old}")
    text = harness(root, "recon", "run", "--id", RECON, code=1).stdout

    def refuse(constant: str) -> Any:
        raise AssertionError(constant)

    json.loads(text, parse_constant=refuse)
