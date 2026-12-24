"""`harness verify RET-001` is green at the root, with committed evidence (Solved when, bullet 1).

"Green" means no step fails (owner decision 3 of the plan): V10 to V12 and V14 belong to other
problems and stay skipped, V13 runs since `reconciliation`. V8 runs since `semantic-layer`, but the
root RET-001 has no `harness.metricRef` yet (it comes with `industry-packs`), so V8 is skipped with
a note that says so. V9 passes with the cases `h1_2026` and
`feb_boundary`, each compared with the emulated oracle and with the workbook snapshot (SPEC 6.6),
every key matched. The evidence (`summary.json`, `parity.md`, `diffs/*.csv`) is
committed, written for the current files, and a fresh verify on a copy of the repository gives
the same statuses and parity counts.
"""

from __future__ import annotations

import csv
import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from estate_project import Done, Project
from parity_support import golden_rows

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))

from verify_support import (  # noqa: E402
    CANONICAL,
    EVIDENCE,
    FOLDER,
    MIGRATION,
    PARITY_MODES,
    assert_v8_skipped_without_metric_ref,
    diff_file,
    evidence,
    git,
    schema,
    statuses,
    steps,
    verify,
    workspace,
)

from harness.core.artifacts.evidence import Evidence  # noqa: E402
from harness.core.oracle import find_migration  # noqa: E402
from harness.core.project import Project as HarnessProject  # noqa: E402
from harness.core.verify.scope import verify_ran  # noqa: E402

CASES = ("h1_2026", "feb_boundary")
SUMMARY = ROOT / EVIDENCE
EVIDENCE_DIR = SUMMARY.parent
PARITY_MD = EVIDENCE_DIR / "parity.md"
DIFFS = EVIDENCE_DIR / "diffs"
ZERO = ("missing_in_target", "missing_in_legacy", "measure_failures")
# Owners of the steps that stay skipped at the root after this problem.
SKIPPED = {
    "V10": "agent-runtime",
    "V11": "agent-runtime",
    "V12": "agent-runtime",
    "V14": "report-layer",
}


def committed() -> dict[str, Any]:
    assert SUMMARY.is_file(), f"{EVIDENCE} is missing: run `harness verify {MIGRATION}`"
    found: dict[str, Any] = json.loads(SUMMARY.read_text(encoding="utf-8"))
    return found


def cases_of(data: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(case["name"], case["oracle_mode"]): case for case in data["parity"]["cases"]}


ENTRIES = [(name, mode) for name in CASES for mode in PARITY_MODES]


def diff_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


# --- the committed evidence ---------------------------------------------------------------------


def test_root_evidence_validates_against_the_evidence_model() -> None:
    data = committed()
    Evidence.model_validate(data)
    jsonschema.validate(data, schema())
    assert data["migration"] == MIGRATION
    assert [step["id"] for step in data["steps"]] == list(CANONICAL)


def test_root_evidence_is_committed() -> None:
    tracked = set(git(ROOT, "ls-files", "--", f"{FOLDER}/evidence").splitlines())
    wanted = {f"{FOLDER}/evidence/{name}" for name in ("summary.json", "parity.md", "recon.md")}
    wanted |= {f"{FOLDER}/evidence/diffs/{diff_file(*entry)}" for entry in ENTRIES}
    assert wanted <= tracked, sorted(wanted - tracked)


def test_root_evidence_was_written_for_the_current_files() -> None:
    """The lifecycle reads it: stale evidence would not count for `implemented`."""
    project = HarnessProject.load(ROOT)
    assert verify_ran(project, find_migration(project, MIGRATION)) is None


def test_no_step_of_the_root_evidence_failed() -> None:
    data = committed()
    assert data["status"] == "pass"
    failed = {step: status for step, status in statuses(data).items() if status == "fail"}
    assert failed == {}
    for step in ("V1", "V2", "V3", "V4", "V5", "V5b", "V6", "V7", "V9", "V13"):
        assert statuses(data)[step] == "pass", step


def test_steps_of_other_problems_are_skipped_and_name_their_owner() -> None:
    data = committed()
    for step, owner in SKIPPED.items():
        assert statuses(data)[step] == "skipped", step
        assert owner in (steps(data)[step].get("note") or ""), (step, steps(data)[step])


def test_v8_is_skipped_because_no_root_mart_column_names_a_metric() -> None:
    """Until `industry-packs` adds the retail metrics and the root `harness.metricRef`."""
    assert_v8_skipped_without_metric_ref(committed())


def test_v13_passed_with_l0_l1_and_the_hand_written_l2() -> None:
    """Criterion 12 at the root. L2 is written by hand until `industry-packs`; L4 has no figure."""
    data = committed()
    v13 = steps(data)["V13"]
    assert [f for f in v13["findings"] if f["severity"] == "error"] == []
    assert v13["artifacts"] == ["evidence/recon.md"]
    assert (EVIDENCE_DIR / "recon.md").is_file()
    recons = data["reconciliation"]["recons"]
    assert {item["id"]: (item["level"], item["passed"], item["failed"]) for item in recons} == {
        "rec.l0.salesdb.sales_order": ("L0", True, 0),
        "rec.l1.sales.stg_salesdb__sales_order": ("L1", True, 0),
        "rec.l2.retail.monthly_net_revenue": ("L2", True, 0),
    }


def test_v9_passed_with_both_cases_against_oracle_and_workbook_and_every_key_matched() -> None:
    data = committed()
    v9 = steps(data)["V9"]
    assert v9["status"] == "pass"
    assert [f for f in v9["findings"] if f["severity"] in ("error", "warning")] == []
    found = cases_of(data)
    assert sorted(found) == sorted(ENTRIES)
    assert len(data["parity"]["cases"]) == len(ENTRIES)
    for name, mode in ENTRIES:
        case = found[name, mode]
        rows = len(golden_rows(name))
        assert {key: case[key] for key in ZERO} == dict.fromkeys(ZERO, 0), case
        assert (case["legacy_rows"], case["target_rows"], case["matched"]) == (rows, rows, rows)
        assert case["accepted_applied"] == 0


@pytest.mark.parametrize(("name", "mode"), ENTRIES)
def test_root_totals_equal_the_golden_oracle(name: str, mode: str) -> None:
    """Totals per measure, keyed by the legacy names; legacy_expr applied on the legacy side.

    The workbook's ROUND column and `round(NetRevenueRaw, 0)` give the same golden values.
    """
    case = cases_of(committed())[name, mode]
    rows = golden_rows(name)
    revenue = case["totals"]["NetRevenueRaw"]
    assert Decimal(str(revenue["legacy"])) == sum(row[2] for row in rows)
    assert abs(Decimal(str(revenue["target"])) - Decimal(str(revenue["legacy"]))) <= len(rows)
    orders = case["totals"]["OrderCount"]
    assert orders["legacy"] == orders["target"] == sum(row[3] for row in rows)


def test_parity_md_and_diffs_are_written_and_listed_by_v9() -> None:
    assert PARITY_MD.is_file()
    text = PARITY_MD.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "<!-- generated by harness verify; do not edit -->"
    assert all(name in text for name in CASES), "parity.md reports every case"
    for name in CASES:
        assert f"Case `{name}` against the workbook snapshot: pass" in text
    artifacts = steps(committed())["V9"].get("artifacts") or []
    assert any(item.endswith("parity.md") for item in artifacts), artifacts
    for entry in ENTRIES:
        path = DIFFS / diff_file(*entry)
        assert path.is_file(), path
        assert diff_rows(path) == [], f"{path.name}: a passing case has no diff rows"
        assert any(item.endswith(f"diffs/{path.name}") for item in artifacts), artifacts


# --- a fresh run on a copy gives the same result ------------------------------------------------


@dataclass(frozen=True, slots=True)
class Fresh:
    project: Project
    done: Done


@pytest.fixture(scope="module")
def fresh(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Fresh]:
    """A copy of the repository (its evidence left out) verified with every step."""
    for project in workspace(tmp_path_factory, "verify-root"):
        yield Fresh(project, verify(project))


def stable(data: dict[str, Any]) -> dict[str, Any]:
    """What must not change between two runs on the same files."""
    return {
        "status": data["status"],
        "statuses": statuses(data),
        # V1 warnings may depend on the date (waivers, review dates); V9 findings may not.
        "v9": sorted((f["rule"], f["severity"]) for f in steps(data)["V9"]["findings"]),
        "recons": sorted(
            (data.get("reconciliation") or {}).get("recons", []), key=lambda item: str(item["id"])
        ),
        "parity": sorted(
            data["parity"]["cases"], key=lambda case: (str(case["name"]), case["oracle_mode"])
        ),
        "inputs": data["hashes"]["inputs"],
        "oracle": data["hashes"]["oracle"],
    }


def test_a_fresh_verify_gives_the_committed_statuses_and_parity(fresh: Fresh) -> None:
    data = evidence(fresh.project, fresh.done)
    assert fresh.done.code == 0, fresh.done.text
    assert stable(data) == stable(committed())


def test_a_fresh_verify_writes_the_committed_diffs(fresh: Fresh) -> None:
    evidence(fresh.project, fresh.done)
    folder = fresh.project.root / FOLDER / "evidence" / "diffs"
    written = {path.name: path.read_bytes() for path in sorted(folder.glob("*.csv"))}
    kept = {path.name: path.read_bytes() for path in sorted(DIFFS.glob("*.csv"))}
    assert written == kept
    assert (fresh.project.root / FOLDER / "evidence" / "parity.md").is_file()
