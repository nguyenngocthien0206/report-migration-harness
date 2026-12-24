"""L4: the mart against the figures that the business gave and signed (SPEC 25.1, 25.3).

Solved when: "An L4 mismatch against a control figure creates a break", and SPEC 24 criterion 12
on a project with control figures: the root gets its own when a migration reaches G2. The figures
of the finance close are those of the demo estate, so a correct mart ties out to the dong. A figure
that the data owner did not sign as it is now is never compared: it is an oracle without an owner.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from estate_support import ROOT
from recon_support import (
    FIGURES,
    L0_SALES,
    L1,
    L2,
    L4,
    L4_FILE,
    MART,
    RESULTS,
    STORE,
    Line,
    broken,
    by_key,
    copy_of,
    execute,
    failing,
    ids,
    key_of,
    loaded,
    one_recon,
    ran,
    recon,
    recon_project,
    store_records,
    with_migration,
)

sys.path.insert(0, str(ROOT / "tests" / "governance"))

from signoff_support import (
    SOLO_EMAIL,
    commit,
    git,
    harness,
    make_key,
    make_solo,
    record_file,
    rewrite_record,
)

from git_repo import put_at_state

G2 = "migrations/RET-001-monthly-net-revenue/signoffs/G2.yaml"
CLOSE = {"HN": 301_250_000, "HCM": 512_800_000, "DN": 120_450_000}


def key(region: str) -> tuple[str, str]:
    return key_of({"report_month": "2026-02", "region": region}), "net_revenue"


@dataclass(frozen=True, slots=True)
class Signed:
    """A repository of a `solo` project, and the keys that may sign it."""

    project: Project
    trusted: Path
    other: Path


def sign(base: Signed, project: Project, roles: tuple[str, ...], by: Path | None) -> None:
    """Request G2, approve it with some roles and commit the record with a key."""
    root = project.root
    harness(root, "signoff", "request", "RET-001", "G2", "--by", SOLO_EMAIL)
    for role in roles:
        args = ("--role", role, "--decision", "approve", "--by", SOLO_EMAIL)
        harness(root, "signoff", "record", "RET-001", "G2", *args)
    commit(root, by)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Signed:
    """RET-001 at `specified` with its mart built. Nobody has signed G2 yet."""
    folder = tmp_path_factory.mktemp("recon-l4")
    project = with_migration(loaded(recon_project(folder / "base")), l4=True)
    root = project.root
    trusted = make_key(folder, "trusted")
    make_solo(root, trusted)
    put_at_state(root, "specified")
    harness(root, "governance", "codeowners")
    harness(root, "packs", "lock")
    (root / ".gitignore").write_text(".local/\n.harness/\nbuild/\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main", "--template=")
    commit(root, None, "base")
    return Signed(project, trusted, make_key(folder, "other"))


# --- the cases ------------------------------------------------------------------------------------


def figure(region: str, value: int | None) -> Callable[[Project], None]:
    """Set the figure of a region, or remove it."""

    def change(data: Any) -> None:
        (index,) = [i for i, x in enumerate(data["figures"]) if x["grain"]["region"] == region]
        if value is None:
            del data["figures"][index]
        else:
            data["figures"][index]["value"] = value

    return lambda project: project.edit(FIGURES, change)


def tolerant(project: Project) -> None:
    """One dong off, and the recon allows two, with a reason."""
    figure("HN", CLOSE["HN"] + 1)(project)
    reason = "The close rounds each invoice."
    project.edit(L4_FILE, lambda data: data["measures"][0].update(abs_tolerance=2, reason=reason))


def another_measure(project: Project) -> None:
    """Figures of a measure that this recon does not compare."""

    def change(data: Any) -> None:
        grain = {"report_month": "2026-02", "region": "HN"}
        data["figures"].append(
            {"grain": grain, "measure": "order_count", "value": 5, "unit": "count"}
        )

    project.edit(FIGURES, change)


def mart(statement: str) -> Callable[[Project], None]:
    return lambda project: execute(project, statement.format(t=MART))


def data_owner_did_not_see_it(project: Project) -> None:
    """The figure is in the approval of the platform owner only."""

    def change(data: Any) -> None:
        (owner,) = [x for x in data["approvals"] if x["role"] == "data_owner"]
        owner["evidence"] = [x for x in owner["evidence"] if x["path"] != FIGURES]

    rewrite_record(project.root, "G2", change)


def remove_record(project: Project) -> None:
    record_file(project.root, "G2").unlink()


ROLES = ("data_owner", "platform_owner")


@dataclass(frozen=True, slots=True)
class Case:
    """What happens before the sign-off, who signs, and what happens to the project after it."""

    before: Callable[[Project], None] | None = None
    roles: tuple[str, ...] = ROLES
    by: str = "trusted"
    recorded: Callable[[Project], None] | None = None  # between the record and its commit
    after: Callable[[Project], None] | None = None
    args: tuple[str, ...] = field(default=("--id", L4))


COMPARED: dict[str, Case] = {
    "equal": Case(),
    "whole migration": Case(args=("--migration", "RET-001")),
    "other measure": Case(before=another_measure),
    "within tolerance": Case(before=tolerant),
    "figure off": Case(before=figure("HN", CLOSE["HN"] + 1)),
    "region without figure": Case(before=figure("DN", None)),
    "region missing in the mart": Case(
        after=mart("delete from {t} where report_month = '2026-02' and region = 'DN'")
    ),
}
REFUSED: dict[str, Case] = {
    "no record": Case(after=remove_record),
    "data owner did not approve": Case(roles=("platform_owner",)),
    "data owner did not see the figure": Case(recorded=data_owner_did_not_see_it),
    "figure edited after signing": Case(after=figure("HN", CLOSE["HN"] + 1)),
    "unsigned commit": Case(by=""),
    "signed with another key": Case(by="other"),
}
CASES = COMPARED | REFUSED


@pytest.fixture(scope="module")
def signed(base: Signed) -> dict[str, Project]:
    """Every case up to its run. The sign-off helpers work in this process, one at a time."""
    found = {}
    for name, case in CASES.items():
        project = copy_of(base.project, name.replace(" ", "-"))
        if case.before:
            case.before(project)
        by = {"trusted": base.trusted, "other": base.other}.get(case.by)
        sign(base, project, case.roles, by if case.recorded is None else None)
        if case.recorded:
            case.recorded(project)
            commit(project.root, by)
        if case.after:
            case.after(project)
        found[name] = project
    return found


@pytest.fixture(scope="module")
def runs(signed: dict[str, Project]) -> Results[str, tuple[Project, Done]]:
    def run(name: str) -> tuple[Project, Done]:
        return signed[name], recon(signed[name], *CASES[name].args)

    return parallel({name: (lambda name=name: run(name)) for name in CASES})


type Runs = Results[str, tuple[Project, Done]]


def lines(runs: Runs, name: str, code: int) -> dict[tuple[str, str], Line]:
    """Every line of L4: this level lists them all."""
    return by_key(one_recon(ran(runs[name][1], code), L4)["lines"])


# --- compared -------------------------------------------------------------------------------------


def test_figures_that_equal_the_mart_pass(runs: Runs) -> None:
    found = lines(runs, "equal", 0)
    assert set(found) == {key(region) for region in CLOSE}
    for region, value in CLOSE.items():
        line = found[key(region)]
        assert (line["left"], line["right"]) == (str(value), str(value))
        assert (line["diff"], line["unexplained"], line["tolerance"]) == ("0", "0", "0")
    assert store_records(runs["equal"][0]) == []


def test_criterion_12_every_level_of_the_migration_ties_out(runs: Runs) -> None:
    """SPEC 24 criterion 12: L0, L1, L2 and L4 of one migration with a control figure."""
    data = ran(runs["whole migration"][1], 0)
    assert ids(data) == sorted([L0_SALES, L1, L2, L4])
    assert data["skipped"] == []


def test_figures_of_another_measure_are_left_out(runs: Runs) -> None:
    assert set(lines(runs, "other measure", 0)) == {key(region) for region in CLOSE}


def test_a_difference_within_the_tolerance_passes(runs: Runs) -> None:
    line = lines(runs, "within tolerance", 0)[key("HN")]
    assert (line["diff"], line["tolerance"], line["passed"]) == ("1", "2", True)


def test_an_l4_mismatch_creates_a_break(runs: Runs) -> None:
    project, done = runs["figure off"]
    found = lines(runs, "figure off", 1)
    assert [where for where, line in found.items() if not line["passed"]] == [key("HN")]
    line = found[key("HN")]
    assert (line["left"], line["right"], line["diff"]) == ("301250000", "301250001", "1")
    assert line["root_cause"] is None, "nobody can tell yet which side is wrong"
    (record,) = store_records(project)
    assert ran(done, 1)["breaks"]["opened"] == [record["id"]]
    assert (record["recon_id"], record["measure"]) == (L4, "net_revenue")
    assert record["partition"] == {"report_month": "2026-02", "region": "HN"}
    assert (record["severity"], record["status"]) == ("critical", "open")
    assert (record["left"], record["right"], record["diff"]) == ("301250000", "301250001", "1")


def test_a_region_missing_in_the_mart_is_a_break(runs: Runs) -> None:
    project, _ = runs["region missing in the mart"]
    found = failing(ran(runs["region missing in the mart"][1], 1), L4)
    assert set(found) == {key("DN")}
    assert (found[key("DN")]["left"], found[key("DN")]["right"]) == (None, "120450000")
    assert set(broken(project)) == {key("DN")}


def test_a_region_without_a_figure_is_a_break(runs: Runs) -> None:
    found = failing(ran(runs["region without figure"][1], 1), L4)
    assert set(found) == {key("DN")}
    assert (found[key("DN")]["left"], found[key("DN")]["right"]) == ("120450000", None)


# --- refused --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", REFUSED)
def test_a_figure_without_a_valid_sign_off_is_never_compared(runs: Runs, name: str) -> None:
    project, done = runs[name]
    assert done.code == 1, done.text
    assert "Traceback" not in done.text, done.text
    message = done.data["error"]["message"]
    assert FIGURES in message
    assert G2 in message
    # No result to report, and no break that would accuse the mart.
    assert store_records(project) == []
    assert not (project.root / RESULTS / f"{L4}.json").exists()


# --- V13 ------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def verified(signed: dict[str, Project]) -> Results[str, tuple[Project, Done]]:
    """V13 alone. The other steps of this project are not the point here."""

    def run(name: str) -> tuple[Project, Done]:
        project = copy_of(signed[name], f"v13-{name.replace(' ', '-')}")
        shutil.rmtree(project.root / "build", ignore_errors=True)
        shutil.rmtree((project.root / STORE).parent, ignore_errors=True)  # `runs` wrote it
        return project, project.json("verify", "RET-001", "--steps", "V13")

    names = ("equal", "figure off", "figure edited after signing")
    return parallel({name: (lambda name=name: run(name)) for name in names}, workers=3)


def v13(done: Done) -> dict[str, Any]:
    (step,) = [step for step in done.data["steps"] if step["id"] == "V13"]
    found: dict[str, Any] = step
    return found


def test_v13_runs_all_four_levels(verified: Results[str, tuple[Project, Done]]) -> None:
    _, done = verified["equal"]
    data = done.ok()
    assert v13(done)["status"] == "pass"
    shown = {
        item["id"]: (item["level"], item["passed"]) for item in data["reconciliation"]["recons"]
    }
    assert shown == {
        L0_SALES: ("L0", True),
        L1: ("L1", True),
        L2: ("L2", True),
        L4: ("L4", True),
    }
    assert "L4" not in (v13(done).get("note") or "")


@pytest.mark.parametrize("name", ["figure off", "figure edited after signing"])
def test_v13_fails_on_a_control_figure(
    verified: Results[str, tuple[Project, Done]], name: str
) -> None:
    """A figure that differs, and one that nobody signed as it is now."""
    project, done = verified[name]
    assert done.code == 1, done.text
    step = v13(done)
    assert step["status"] == "fail"
    errors = [item for item in step["findings"] if item["severity"] == "error"]
    assert {item["rule"] for item in errors} == {f"V13/{L4}"}
    assert store_records(project) == []
