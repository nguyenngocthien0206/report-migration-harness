"""Ways around the guard that a review found: each takes a detour instead of editing an oracle."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from git_repo import (
    FOLDER,
    INGEST,
    INPUT,
    LANDING,
    MANIFEST,
    MART,
    MART_SQL,
    RECON_L4,
    STAGING,
    STAGING_SQL,
    SYSTEM,
    TARGET,
    Bases,
    GitRepo,
    append_history,
    isolate,
)
from harness.core.guard import GuardReport, check_changes, check_path
from harness.core.lint import lint
from harness.core.oracle import oracle_hash
from harness.core.project import Project

type RepoAt = Callable[[str], GitRepo]

LABEL = "oracle-change-approved"


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def repo_at(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RepoAt:
    isolate(monkeypatch)
    return lambda state: bases.copy(state, tmp_path / "repo")


@pytest.fixture
def repo(repo_at: RepoAt) -> GitRepo:
    return repo_at("approved")


def guard(repo: GitRepo, *labels: str) -> GuardReport:
    return check_changes(repo.root, "main", labels)


def failed(report: GuardReport) -> set[tuple[str, str]]:
    """Return rule and file of every error."""
    return {
        (f.rule, f.location.partition(":")[0]) for f in report.findings if f.severity == "error"
    }


def unsigned(folder: str, *gates: str) -> set[tuple[str, str]]:
    """SGN-001 for gates that the branch passes without a valid record (signoff)."""
    return {("SGN-001", f"{folder}/signoffs/{gate}.yaml") for gate in gates}


# --- a step back opens approved files, so it needs the label --------------------------------------


@pytest.mark.parametrize("steps", [["extracted"], ["specified"]])
def test_step_back_alone_needs_the_label(repo: GitRepo, steps: list[str]) -> None:
    """Otherwise one change moves back and the next one edits the oracle."""
    for step in steps:
        append_history(repo.root, step, ", note: start again")
    assert failed(guard(repo)) == {("guard/history", MANIFEST)}
    assert guard(repo, LABEL).passed


def test_step_back_and_forth_needs_the_label_and_new_signoffs(repo: GitRepo) -> None:
    """Back to `extracted` and on to `approved` again in one change: the step back needs the
    label, and G1 to G4 are passed again on the branch, which needs records that count now. The
    example's `enterprise` records cannot be checked without a forge, and the label never
    approves a sign-off."""
    for step in ("extracted", "approved"):
        append_history(repo.root, step, ", note: start again")
    expected = unsigned(FOLDER, "G1", "G2", "G3", "G4")
    assert failed(guard(repo)) == {("guard/history", MANIFEST), *expected}
    assert failed(guard(repo, LABEL)) == expected


def test_false_start_of_a_block_is_a_step_back(repo: GitRepo) -> None:
    """A blocked migration counts as the state that its last entry names."""
    repo.edit(MANIFEST, "status: approved", "status: extracted")
    append_history(repo.root, "blocked", ", note: waiting")
    assert failed(guard(repo)) == {("guard/history", MANIFEST)}


@pytest.mark.parametrize("to", ["shadow", "blocked"])
def test_other_steps_need_no_label(repo: GitRepo, to: str) -> None:
    append_history(repo.root, to, ", note: because")
    assert guard(repo).passed


def test_retire_without_migration_needs_no_label_but_g6_lite(repo: GitRepo) -> None:
    """No oracle opens, so no label; the branch passes G6-lite, which needs its record."""
    append_history(repo.root, "retire_without_migration", ", note: because")
    assert failed(guard(repo)) == unsigned(FOLDER, "G6")
    assert failed(guard(repo, LABEL)) == unsigned(FOLDER, "G6")


def test_end_of_a_block_needs_no_label(repo: GitRepo) -> None:
    append_history(repo.root, "blocked", ", note: waiting")
    repo.commit_to_base()
    append_history(repo.root, "approved")
    assert guard(repo).passed


# --- a second file with an approved id ------------------------------------------------------------


def copy(repo: GitRepo, source: str, target: str) -> None:
    (repo.root / target).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(repo.root / source, repo.root / target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (TARGET, "catalog/contracts/aaa/x.odcs.yaml"),
        (INPUT, "catalog/contracts/input/zzz.odcs.yaml"),
        (RECON_L4, "reconciliations/aaa/x.recon.yaml"),
        (INGEST, "ingestion/aaa/x.ingest.yaml"),
        (STAGING, "transforms/staging/aaa/x.transform.yaml"),
        (MANIFEST, "migrations/RET-001-a/migration.yaml"),
    ],
)
def test_copy_of_an_approved_file_is_blocked(repo: GitRepo, source: str, target: str) -> None:
    copy(repo, source, target)
    # A copied manifest is a new migration that has passed G1 to G4 without any record.
    records = (
        unsigned(target.rpartition("/")[0], "G1", "G2", "G3", "G4") if source == MANIFEST else set()
    )
    assert failed(guard(repo)) == {("guard/oracle", target), *records}
    assert failed(guard(repo, LABEL)) == records


def test_copy_that_is_merged_does_not_open_the_original(repo: GitRepo) -> None:
    target = "catalog/contracts/aaa/x.odcs.yaml"
    copy(repo, TARGET, target)
    repo.commit_to_base()
    for file in (TARGET, target):
        repo.append(file)
        assert check_path(repo.root, file, {}) is not None
    assert failed(guard(repo)) == {
        ("guard/oracle", TARGET),
        ("guard/oracle", target),
        ("SGN-001", f"{FOLDER}/signoffs/G2.yaml"),  # the target contract is evidence of G2
    }


OVERRIDE = "reconciliations/retail/override.recon.yaml"
GENERATED = "rec.l1.sales.stg_salesdb__sales_order"


@pytest.mark.parametrize(
    ("state", "rule"), [("ingestion_ready", "guard/override"), ("specified", "guard/oracle")]
)
def test_override_of_a_generated_recon(repo_at: RepoAt, state: str, rule: str) -> None:
    """It can loosen a tolerance, although no existing file changes (SPEC 25.2: in any state)."""
    repo = repo_at(state)
    assert GENERATED in (repo.root / MANIFEST).read_text(encoding="utf-8")
    repo.write(OVERRIDE, f"id: {GENERATED}\n")
    assert failed(guard(repo)) == {(rule, OVERRIDE)}
    assert failed(guard(repo, LABEL)) == set()


def test_new_files_with_their_own_id_pass(repo: GitRepo) -> None:
    repo.write(OVERRIDE, "id: rec.l4.retail.other\n")
    repo.append(MART)
    assert guard(repo).passed


# --- the manifest chooses other inputs ------------------------------------------------------------

OTHER_INPUTS = {
    "other ingestion spec": (f"  - {INGEST}\n", "  - ingestion/salesdb/other.ingest.yaml\n"),
    "no staging transform": (f"  - {STAGING}\n", ""),
}


@pytest.mark.parametrize(("old", "new"), OTHER_INPUTS.values(), ids=OTHER_INPUTS.keys())
def test_other_inputs_need_the_label(repo_at: RepoAt, old: str, new: str) -> None:
    repo = repo_at("ingestion_ready")
    repo.edit(MANIFEST, old, new)
    assert failed(guard(repo)) == {("guard/oracle", MANIFEST)}


def test_other_spelling_of_a_path_protects_the_same_files(repo: GitRepo) -> None:
    """`./ingestion/a.yaml` is the file that everybody sees, so it must be protected as well."""
    repo.edit(MANIFEST, f"  - {INGEST}\n", f"  - ./{INGEST}\n")
    repo.edit(MANIFEST, f"  - {STAGING}\n", f"  - ./{STAGING.replace('/', '//', 1)}\n")
    repo.edit(STAGING, "sql: ", "sql: ./")
    repo.commit_to_base()
    files = (INGEST, STAGING, STAGING_SQL, SYSTEM, LANDING)
    for file in files:
        assert check_path(repo.root, file, {}) is not None
        repo.append(file)
    assert failed(guard(repo)) == {("guard/oracle", file) for file in files}
    assert sum("not a plain path" in f.message for f in lint(repo.root).findings) == 3


def test_added_staging_transform_needs_the_label_in_any_spelling(repo: GitRepo) -> None:
    other = "./transforms/staging/sales/other.transform.yaml"
    repo.edit(MANIFEST, f"  - {STAGING}\n", f"  - {STAGING}\n  - {other}\n")
    assert failed(guard(repo)) == {("guard/oracle", MANIFEST)}


def test_inputs_are_drafts_before_ingestion_ready(repo_at: RepoAt) -> None:
    repo = repo_at("analyzed")
    repo.edit(MANIFEST, *OTHER_INPUTS["other ingestion spec"])
    assert guard(repo).passed


def test_mart_transforms_stay_the_work_of_the_agent(repo: GitRepo) -> None:
    repo.edit(MANIFEST, f"  - {MART}\n", "  - transforms/mart/retail/other.transform.yaml\n")
    repo.append(MART_SQL)
    assert guard(repo).passed


# --- files that only their owners write -----------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["reconciliations/control_figures/finance_close/2026-03.yaml", "governance/policies/new.yaml"],
)
def test_agent_adds_no_file_that_belongs_to_the_owner(repo: GitRepo, path: str) -> None:
    assert check_path(repo.root, path, {}) is not None
    assert check_path(repo.root, path, {"HARNESS_MODE": "build"}) is None


def test_finder_file_is_no_oracle(repo: GitRepo) -> None:
    """Git ignores it, so CI would compute another hash."""
    before = oracle_hash(Project.load(repo.root), "RET-001", "specified")
    repo.write(f"{FOLDER}/legacy/.DS_Store", "x")
    assert oracle_hash(Project.load(repo.root), "RET-001", "specified") == before
