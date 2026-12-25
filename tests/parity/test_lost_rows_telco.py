"""Rows that a telco transform loses or doubles outside the parity cases are found by V13 (SPEC 25).

Parity compares the first half of 2026 of TEL-001 without the test SIMs, February and June of
TEL-002, and the first half of 2026 of TEL-003. "Numbers are conserved at every hop" (SPEC 25), so
the reconciliations have to see the rest, at every step from staging to the mart: test SIMs, the
other months of churn, and the recharges of 2025.

The mart of TEL-001 has no case of its own: it holds nothing that parity does not compare.

The whole statement of a transform is wrapped, so these tests do not depend on how it is written.
"""

from __future__ import annotations

import textwrap
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Project, Results, parallel
from estate_support import built
from root_migrations import TEL_002, golden_file
from verify_support import copy, evidence, statuses, verify, workspace

from harness.core.project import Project as HarnessProject


@dataclass(frozen=True, slots=True)
class Fault:
    """What goes wrong with the rows of one transform. `rows` is canonical SQL over `kept`."""

    migration: str
    transform: str
    recon: str  # the reconciliation that has to fail
    rows: str
    doubled: bool = False  # the rows are there twice, instead of not at all


# A row that is there twice breaks the grain too: dbt tests it (V5b), and so do V6 and V7.
DOUBLED = ["V5b", "V6", "V7", "V13"]
FAULTS = {
    "usage of test sims": Fault(
        "TEL-001",
        "tr.intermediate.telco.int_usage_days",
        "rec.l2.telco.usage_days",
        "kept.is_test_sim and kept.usage_date >= date '2026-04-01'",
    ),
    "usage of test sims twice": Fault(
        "TEL-001",
        "tr.intermediate.telco.int_usage_days",
        "rec.l2.telco.usage_days",
        "kept.is_test_sim and kept.usage_date >= date '2026-04-01'",
        doubled=True,
    ),
    "status on a day in April": Fault(
        "TEL-002",
        "tr.intermediate.telco.int_subscriber_daily",
        "rec.l2.telco.subscriber_daily",
        # Churn reads the first and the last day of a month, so no mart changes at all.
        "kept.snapshot_date = date '2026-04-15' and kept.subscriber_id <= 20",
    ),
    "subscribers of April": Fault(
        "TEL-002",
        "tr.intermediate.telco.int_subscriber_months",
        "rec.l2.telco.subscriber_months",
        "kept.month_start_date = date '2026-04-01' and kept.subscriber_id <= 20",
    ),
    "churn of April": Fault(
        "TEL-002",
        "tr.mart.telco.churn_monthly",
        "rec.l2.telco.churn_monthly",
        # The fixtures of V8 have a few people in April as well; the demo has dozens of each type.
        "kept.month_end_date = date '2026-04-30' and kept.opening_active_subscribers >= 50",
    ),
    "recharges of 2025": Fault(
        "TEL-003",
        "tr.intermediate.telco.int_recharge_channels",
        "rec.l2.telco.recharge_channels",
        "kept.recharge_date <= date '2025-11-15'",
    ),
    "recharges of 2025 twice": Fault(
        "TEL-003",
        "tr.intermediate.telco.int_recharge_channels",
        "rec.l2.telco.recharge_channels",
        "kept.recharge_date <= date '2025-11-15'",
        doubled=True,
    ),
    "recharge hours of 2025": Fault(
        "TEL-003",
        "tr.mart.telco.recharge_hourly",
        "rec.l2.telco.recharge_hourly",
        "kept.recharge_date <= date '2025-11-15'",
    ),
}


def broken(sql: str, columns: list[str], fault: Fault) -> str:
    """A canonical statement around the original one that loses or doubles some of its rows.

    The body is indented, so that the style rule SQL-001 does not stop the run at V1.
    """
    lines = [line for line in sql.strip().splitlines() if not line.strip().startswith("--")]
    body = textwrap.indent("\n".join(lines), "    ")
    picked = ",\n    ".join(f"kept.{name}" for name in columns)
    whole = f"select\n    {picked}\nfrom (\n{body}\n) as kept\n"
    if fault.doubled:
        return f"{whole}union all\n{whole}where {fault.rows}\n"
    return f"{whole}where not ({fault.rows})\n"


def apply(project: Project, fault: Fault) -> None:
    """Break one transform of a copy. The columns are those of the contract that it writes."""
    loaded = HarnessProject.load(project.root)
    specs = loaded.named("transform", fault.transform)
    assert len(specs) == 1, f"{fault.transform} is missing"
    (spec,) = specs
    (contract,) = loaded.named("contract", str(spec.data["output"]["contract"]))
    names = [str(item["name"]) for item in contract.data["schema"][0]["properties"]]
    file = (project.root / spec.path).parent / str(spec.data["sql"])
    text = file.read_text(encoding="utf-8")
    file.write_text(broken(text, names, fault), encoding="utf-8")


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, dict[str, Any]]]:
    """The evidence of a verify on a copy for each fault."""
    for pristine in workspace(tmp_path_factory, "lost-rows-telco"):

        def run(name: str, pristine: Project = pristine) -> dict[str, Any]:
            fault = FAULTS[name]
            project = copy(pristine, name.replace(" ", "-"))
            apply(project, fault)
            done = verify(project, migration=fault.migration)
            return evidence(project, done, fault.migration)

        yield parallel({name: (lambda name=name: run(name)) for name in FAULTS}, workers=3)


@pytest.mark.parametrize("name", FAULTS)
def test_the_reconciliation_notices_what_parity_cannot_see(
    runs: Results[str, dict[str, Any]], name: str
) -> None:
    """Parity (V9) and the metrics (V8) stay green, so V13 is what stops a lost row."""
    fault, found = FAULTS[name], runs[name]
    failed = [step for step, status in statuses(found).items() if status == "fail"]
    assert failed == (DOUBLED if fault.doubled else ["V13"])
    recons = {item["id"]: item for item in found["reconciliation"]["recons"]}
    assert recons[fault.recon]["passed"] is False, recons[fault.recon]


def test_the_faults_are_outside_the_parity_cases() -> None:
    """Otherwise V9 would fail as well and the tests above say nothing about V13."""
    usage = {row["UsageDate"].strftime("%Y-%m") for row in built().rows("BssDB", "UsageDaily")}
    compared = {row["ReportMonth"] for row in golden_file("TEL-001", "h1_2026", "oracle")}
    assert usage == compared, "TEL-001 has a month without a parity case: add its mart here"
    first = min(row["RechargeHourUtc"] for row in golden_file("TEL-003", "h1_2026", "oracle"))
    assert first > "2025-12-31"
    ends = {row["MonthEnd"] for case in TEL_002.cases for row in TEL_002.golden(case)}
    assert ends == {"2026-02-28", "2026-06-30"}
