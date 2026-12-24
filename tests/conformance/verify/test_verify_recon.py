"""V13: the levels L0, L1, L2 and L4 of a migration, in its sandbox (SPEC 11, 25.5).

Solved when: "SPEC 24 criterion 12 passes", here for the root RET-001 (L0 to L2). The copies have no
sign-off, so they leave L4 out; `tests/conformance/recon/test_l4_figures.py` proves that level, and
`tests/parity/test_signoff_rehearsal.py` proves it for the root.

L2 is generated since `industry-packs`: the mart names its metrics. A hand-written file with its id
still takes over, which one scenario here uses.

Owner decision 3 (2026-12-24): a break that somebody accepted never turns V13 green, and verify
neither reads nor writes the break store.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from estate_support import ROOT
from verify_support import (
    EVIDENCE_DIR,
    MANIFEST,
    MART,
    MART_CONTRACT,
    MART_SQL,
    assert_parity_green,
    copy,
    dev_state,
    evidence,
    findings,
    harness,
    replace_in,
    statuses,
    steps,
    verify,
    workspace,
)

L0, L1 = "rec.l0.salesdb.sales_order", "rec.l1.sales.stg_salesdb__sales_order"
L2 = "rec.l2.retail.monthly_net_revenue"
L2_FILE = "reconciliations/retail/l2_monthly_net_revenue.recon.yaml"
BY_HAND = ROOT / "tests/fixtures/recon/root/l2_monthly_net_revenue.recon.yaml"
GENERATED = f"build/recon/{L2}.recon.yaml"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
STORE = ".harness/breaks/dev.jsonl"


@dataclass(frozen=True, slots=True)
class Outcome:
    project: Project
    done: Done
    store: bytes | None  # the break store before verify
    dev: dict[str, list[str] | None]  # the `dev_` relations before verify


def store(project: Project) -> bytes | None:
    path = project.root / STORE
    return path.read_bytes() if path.is_file() else None


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "verify-recon")


# --- scenarios ------------------------------------------------------------------------------------


def keep_deleted(project: Project) -> None:
    """The mart forgets that deleted orders are no revenue."""
    replace_in(project, MART_SQL, "\n    and not is_deleted", "")


def accept_everything(project: Project) -> None:
    """The same wrong mart in `dev`, with every break of it accepted."""
    keep_deleted(project)
    harness(project, "transform", "build", MART)
    done = harness(project, "recon", "run", "--id", L2)
    assert done.code == 1, done.text
    path = project.root / STORE
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert records, "the wrong mart made no break"
    who = {
        "role": "data_owner",
        "principal": "solo.owner@example.com",
        "at": records[0]["last_seen"],
    }
    accepted = {"status": "accepted", "resolution": "Known.", "accepted_by": [who]}
    with path.open("a", encoding="utf-8") as stream:
        stream.writelines(json.dumps(record | accepted) + "\n" for record in records)


def lose_orders(project: Project) -> None:
    """Staging drops ten orders. The mart agrees with staging, so only L1 can see it."""
    replace_in(
        project, STAGING_SQL, "\nfrom sales_order", "\nfrom sales_order\nwhere order_id > 10"
    )


def forget_l2(project: Project) -> None:
    """The mart names no metric and the manifest lists no L2, so nothing gives one."""

    def change(data: Any) -> None:
        listed = data.get("reconciliations") or []
        data["reconciliations"] = [name for name in listed if name != L2]

    def without_metrics(data: Any) -> None:
        for item in data["schema"][0]["properties"]:
            entries = item.get("customProperties") or []
            kept = [entry for entry in entries if entry["property"] != "harness.metricRef"]
            if entries and not kept:
                del item["customProperties"]
            elif entries:
                item["customProperties"] = kept

    project.edit(MANIFEST, change)
    project.edit(MART_CONTRACT, without_metrics)


def cast_a_status(project: Project) -> None:
    """A hand-written L2 asks for a cast that the engine refuses at the first value."""

    def change(data: Any) -> None:
        data["measures"][0]["left_expr"] = "sum(cast(order_status as integer))"

    file = project.root / L2_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BY_HAND, file)
    project.edit(L2_FILE, change)


ONLY = ("--steps", "V13")
SCENARIOS: dict[str, tuple[Callable[[Project], None], tuple[str, ...]]] = {
    "every step": (lambda project: None, ()),
    "wrong mart": (keep_deleted, ONLY),
    "wrong mart, accepted": (accept_everything, ONLY),
    "lost orders": (lose_orders, ONLY),
    "no L2": (forget_l2, ONLY),
    "bad cast": (cast_a_status, ONLY),
}


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Results[str, Outcome]:
    def run(name: str) -> Outcome:
        change, args = SCENARIOS[name]
        project = copy(pristine, f"v13-{re.sub('[^a-z0-9]+', '-', name.lower())}")
        change(project)
        before, dev = store(project), dev_state(project)
        return Outcome(project, verify(project, *args), before, dev)

    return parallel({name: (lambda name=name: run(name)) for name in SCENARIOS}, workers=3)


type Outcomes = Results[str, Outcome]


def document(outcomes: Outcomes, name: str) -> dict[str, Any]:
    return evidence(outcomes[name].project, outcomes[name].done)


def recons(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`reconciliation.recons[]` by id."""
    listed = data["reconciliation"]["recons"]
    found = {item["id"]: item for item in listed}
    assert len(found) == len(listed)
    for item in listed:
        assert set(item) == {"id", "level", "passed", "compared", "failed"}, item
        assert item["compared"] > 0, f"{item['id']} compared nothing"
        assert item["passed"] == (item["failed"] == 0), item
    return found


def broken_rules(data: dict[str, Any]) -> set[str]:
    return {item["rule"] for item in findings(data, "V13") if item["severity"] == "error"}


# --- green ----------------------------------------------------------------------------------------


def test_criterion_12_l0_l1_and_l2_of_ret001_tie_out(outcomes: Outcomes) -> None:
    data = document(outcomes, "every step")
    assert outcomes["every step"].done.code == 0, outcomes["every step"].done.text[:3000]
    assert statuses(data)["V13"] == "pass"
    assert broken_rules(data) == set()
    shown = {name: (item["level"], item["passed"]) for name, item in recons(data).items()}
    assert shown == {L0: ("L0", True), L1: ("L1", True), L2: ("L2", True)}
    assert_parity_green(outcomes["every step"].project, data)


def test_v13_says_which_level_has_no_recon(outcomes: Outcomes) -> None:
    """No control figure counts in this copy. V13 must not hide that."""
    note = steps(document(outcomes, "every step"))["V13"].get("note") or ""
    assert "L4" in note
    assert "L2" not in note
    note = steps(document(outcomes, "no L2"))["V13"].get("note") or ""
    assert "L2" in note
    assert "L4" in note


def test_v13_runs_only_the_recons_of_the_migration(outcomes: Outcomes) -> None:
    data = document(outcomes, "no L2")
    assert statuses(data)["V13"] == "pass"
    assert set(recons(data)) == {L0, L1}


def test_v13_writes_recon_md_with_the_bridge(outcomes: Outcomes) -> None:
    data = document(outcomes, "every step")
    assert steps(data)["V13"]["artifacts"] == ["evidence/recon.md"]
    text = (outcomes["every step"].project.root / EVIDENCE_DIR / "recon.md").read_text("utf-8")
    assert text.splitlines()[0] == "<!-- generated by harness verify; do not edit -->"
    project = copy(outcomes["every step"].project, "v13-generated")
    harness(project, "recon", "generate").ok()
    assert (project.root / GENERATED).is_file(), "the metrics of the mart give no L2"
    bridge = [item["name"] for item in project.read(GENERATED)["bridge"]]
    assert len(bridge) >= 2, "cancelled and deleted orders, and any other filter of the metric"
    for word in (L0, L1, L2, *bridge, "2026-02"):
        assert word in text, word


# --- red ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["wrong mart", "wrong mart, accepted"])
def test_a_mart_that_keeps_deleted_orders_fails_v13(outcomes: Outcomes, name: str) -> None:
    """Also with every break accepted: only a fix, or a reviewed recon file, makes V13 green."""
    data = document(outcomes, name)
    assert outcomes[name].done.code == 1
    assert statuses(data)["V13"] == "fail"
    assert broken_rules(data) == {f"V13/{L2}"}
    found = recons(data)
    assert {key: item["passed"] for key, item in found.items()} == {L0: True, L1: True, L2: False}
    # Every month of the estate has deleted orders, so every month is wrong.
    assert found[L2]["failed"] >= 6
    text = " ".join(f["message"] + f["hint"] for f in findings(data, "V13", f"V13/{L2}"))
    assert "2026-02" in text, "the finding says where"


def test_an_accepted_break_changes_no_number(outcomes: Outcomes) -> None:
    plain, accepted = (
        recons(document(outcomes, name)) for name in ("wrong mart", "wrong mart, accepted")
    )
    assert plain == accepted


def test_orders_lost_in_staging_fail_l1_only(outcomes: Outcomes) -> None:
    data = document(outcomes, "lost orders")
    assert broken_rules(data) == {f"V13/{L1}"}
    assert {key: item["passed"] for key, item in recons(data).items()} == {
        L0: True,
        L1: False,
        L2: True,
    }


def test_a_failing_cast_puts_no_value_in_the_evidence(outcomes: Outcomes) -> None:
    """DuckDB repeats the value that it cannot convert. The evidence is committed (SPEC 23.2)."""
    data = document(outcomes, "bad cast")
    assert statuses(data)["V13"] == "fail"
    assert broken_rules(data) == {f"V13/{L2}"}
    assert set(recons(data)) == {L0, L1}, "the others still ran"
    found = findings(data, "V13")
    shown = [f["message"] + f["hint"] for f in found] + [outcomes["bad cast"].done.text]
    for value in ("fulfilled", "cancelled", "pending"):
        assert not [text for text in shown if f"'{value}'" in text], value


# --- the sandbox and the store --------------------------------------------------------------------


@pytest.mark.parametrize("name", SCENARIOS)
def test_verify_never_writes_the_break_store(outcomes: Outcomes, name: str) -> None:
    found = outcomes[name]
    document(outcomes, name)
    assert store(found.project) == found.store
    assert (found.store is None) == (name != "wrong mart, accepted")
    folder = found.project.root / Path(STORE).parent
    assert not folder.is_dir() or [p.name for p in folder.iterdir()] == [Path(STORE).name]


@pytest.mark.parametrize("name", ["every step", "wrong mart"])
def test_v13_reads_the_sandbox_and_leaves_dev_alone(outcomes: Outcomes, name: str) -> None:
    """The `dev` mart is right in both cases, so a red V13 looked at the sandbox."""
    found = outcomes[name]
    document(outcomes, name)
    assert found.dev, "the workspace has no dev relations"
    assert dev_state(found.project) == found.dev
