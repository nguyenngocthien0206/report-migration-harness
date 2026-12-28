"""Solved when: guard with and without label. `check_changes` compares a branch with its base.

SPEC 9 says from which state a file is protected, Appendix C says which files always are.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from git_repo import (
    ANALYSIS,
    BUNDLE,
    DELIVERY,
    FIGURES,
    FIXTURE,
    FOLDER,
    INGEST,
    INPUT,
    LANDING,
    LEGACY,
    LEGACY_SQL,
    MANIFEST,
    MART,
    MART_SQL,
    PIPELINE,
    RECON_L2,
    RECON_L4,
    REFDATA,
    REFDATA_CSV,
    REFERENCE,
    REPORT,
    ROLES,
    SOURCE,
    STAGING,
    STAGING_SQL,
    SYSTEM,
    TARGET,
    WORKBOOK,
    Bases,
    GitRepo,
    append_history,
    isolate,
    put_at_state,
)
from harness.core.artifacts.migration import STATES
from harness.core.guard import GuardReport, check_changes
from harness.errors import ConfigError, HarnessError

type RepoAt = Callable[[str], GitRepo]

LABEL = "oracle-change-approved"
EMULATION = f"{FOLDER}/legacy/emulation.sql"
SNAPSHOT = f"{FOLDER}/legacy/snapshot/h1_2026.csv"

# file -> (last state where it is a draft, first state where it is protected)
FROM_STATE = {
    LEGACY: ("extracted", "analyzed"),
    SYSTEM: ("analyzed", "ingestion_ready"),
    LANDING: ("analyzed", "ingestion_ready"),
    INPUT: ("analyzed", "ingestion_ready"),
    INGEST: ("analyzed", "ingestion_ready"),
    STAGING: ("analyzed", "ingestion_ready"),
    STAGING_SQL: ("analyzed", "ingestion_ready"),
    TARGET: ("ingestion_ready", "specified"),
    RECON_L2: ("ingestion_ready", "specified"),
    RECON_L4: ("ingestion_ready", "specified"),
}
# Protected as soon as they are on the base, whatever the migration does.
ALWAYS = (
    BUNDLE,
    LEGACY_SQL,
    WORKBOOK,
    SOURCE,
    FIGURES,
    FIXTURE,
    ROLES,
    "governance/legal_holds.yaml",
    "governance/policies/purposes.yaml",
    REFDATA,
    REFDATA_CSV,
    REFERENCE,
)
PROTECTED = (*FROM_STATE, *ALWAYS)
# A change of reference data is reported at the approval record that it needs (RDM-001).
RECORD = "reference_data/telco/recharge_channel_map.approval.yaml"
REPORTED_AT = dict.fromkeys((REFDATA, REFDATA_CSV, REFERENCE), RECORD)
FREE = (ANALYSIS, MART, MART_SQL, PIPELINE, DELIVERY, REPORT, "waves/wave-1.yaml", "harness.yaml")
# Evidence that the example's records approved, and the record each one belongs to. Once the
# migration has passed that gate, a change of the file invalidates the record: SGN-001 (signoff).
G1_RECORD = f"{FOLDER}/signoffs/G1.yaml"
G2_RECORD = f"{FOLDER}/signoffs/G2.yaml"
SIGNED = {
    ANALYSIS: (G1_RECORD, "analyzed"),
    TARGET: (G2_RECORD, "specified"),
    FIGURES: (G2_RECORD, "specified"),  # REC-003: signed by the data owner with its hash
}
# Hand-written specs with the id of a generated recon. SPEC 25.2: an override needs the approval of
# the owner, so a change of one is reported in every state, before `specified` as `guard/override`.
OVERRIDES = (RECON_L2,)


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def repo_at(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RepoAt:
    """Return a repository whose approved base has the migration in a given state."""
    isolate(monkeypatch)
    return lambda state: bases.copy(state, tmp_path / "repo")


@pytest.fixture
def repo(repo_at: RepoAt) -> GitRepo:
    return repo_at("approved")


def guard(repo: GitRepo, *labels: str) -> GuardReport:
    return check_changes(repo.root, "main", labels)


def errors(report: GuardReport) -> set[str]:
    """Return the files with an error of the oracle protection, and check the report.

    Sign-off findings (SGN-*) are left out: `signed` returns them, and tests/governance tests them.
    """
    assert all(f.rule and f.message and f.location for f in report.findings)
    failed = [f for f in report.findings if f.severity == "error"]
    assert report.passed == (not failed)
    return {f.location.partition(":")[0] for f in failed if not f.rule.startswith("SGN-")}


def protection(report: GuardReport) -> list[tuple[str, str]]:
    """Return rule and file of every `guard/*` error, sorted. Each file may be there once."""
    found = [
        (f.rule, f.location.partition(":")[0])
        for f in report.findings
        if f.severity == "error" and f.rule.startswith("guard/")
    ]
    assert len({file for _, file in found}) == len(found), found
    return sorted(found)


def signed(report: GuardReport) -> set[str]:
    """Return the records that SGN-001 reports: evidence of a passed gate changed."""
    return {f.location for f in report.findings if f.rule == "SGN-001" and f.severity == "error"}


def invalidated(state: str, *files: str) -> set[str]:
    """Return the records of the example that changed files invalidate in a given state."""
    return {
        record
        for file in files
        if file in SIGNED
        for record, since in [SIGNED[file]]
        if STATES.index(state) >= STATES.index(since)
    }


# --- what is protected ----------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["inventoried", "approved", "retired"])
def test_no_change_passes(repo_at: RepoAt, state: str) -> None:
    report = guard(repo_at(state))
    assert report.passed
    assert report.findings == ()
    assert report.changed == ()


@pytest.mark.parametrize("file", PROTECTED)
def test_changed_oracle_is_blocked(repo: GitRepo, file: str) -> None:
    repo.append(file)
    report = guard(repo)
    assert errors(report) == {REPORTED_AT.get(file, file)}
    assert signed(report) == invalidated("approved", file)
    assert report.changed == (file,)


@pytest.mark.parametrize("file", FROM_STATE)
def test_protection_starts_at_the_state_of_the_spec(
    repo_at: RepoAt, tmp_path: Path, file: str
) -> None:
    draft, protected = FROM_STATE[file]
    repo = repo_at(draft)
    repo.append(file)
    report = guard(repo)
    expected = [("guard/override", file)] if file in OVERRIDES else []
    assert protection(report) == expected, draft
    assert signed(report) == invalidated(draft, file)
    repo.root.rename(tmp_path / "draft")
    repo = repo_at(protected)
    repo.append(file)
    report = guard(repo)
    assert errors(report) == {file}, protected
    # Once, and as an approved file: `guard/override` does not repeat what `guard/oracle` says.
    assert protection(report) == [("guard/oracle", file)], protected
    assert signed(report) == invalidated(protected, file)


def test_some_files_are_protected_in_every_state(repo_at: RepoAt) -> None:
    repo = repo_at("inventoried")
    for file in PROTECTED:
        repo.append(file)
    report = guard(repo)
    assert errors(report) == {REPORTED_AT.get(file, file) for file in (*ALWAYS, *OVERRIDES)}
    found = [file for rule, file in protection(report) if rule == "guard/override"]
    assert found == list(OVERRIDES)


def test_deleted_oracles_are_blocked(repo: GitRepo) -> None:
    for file in PROTECTED:
        (repo.root / file).unlink()
    assert errors(guard(repo)) == set(PROTECTED)


@pytest.mark.parametrize("how", ["in the working tree", "staged", "committed"])
def test_renamed_oracles_are_blocked(repo: GitRepo, how: str) -> None:
    for file in PROTECTED:
        old = repo.root / file
        old.rename(old.with_name(f"moved_{old.name}"))
    if how == "staged":
        repo.git("add", "-A")
    elif how == "committed":
        repo.commit()
    report = guard(repo)
    errors(report)
    named = " ".join(f"{f.location} {f.message}" for f in report.findings if f.severity == "error")
    assert [file for file in PROTECTED if file not in named] == []
    assert set(PROTECTED) <= set(report.changed)


@pytest.mark.parametrize("how", ["in the working tree", "staged", "committed"])
def test_every_way_to_change_a_file_counts(repo: GitRepo, how: str) -> None:
    repo.append(TARGET)
    if how == "staged":
        repo.git("add", "-A")
    elif how == "committed":
        repo.commit()
    report = guard(repo)
    assert errors(report) == {TARGET}
    assert signed(report) == {G2_RECORD}


def test_other_work_passes(repo: GitRepo) -> None:
    """No oracle protects these files. The analysis is evidence of G1, which RET-001 passed."""
    for file in FREE:
        repo.append(file)
    report = guard(repo)
    assert errors(report) == set()
    assert signed(report) == {G1_RECORD}
    assert set(report.changed) == set(FREE)


def test_other_work_that_no_signoff_approved_passes(repo: GitRepo) -> None:
    free = [file for file in FREE if file not in SIGNED]
    for file in free:
        repo.append(file)
    report = guard(repo)
    assert report.passed
    assert report.findings == ()
    assert set(report.changed) == set(free)


def test_unused_files_stay_drafts(repo: GitRepo) -> None:
    """Contracts and recons are protected by the migration that uses them, not by their folder."""
    copies = {
        TARGET: ("mart.retail.other.odcs.yaml", "id: mart.retail.monthly_net_revenue"),
        LEGACY: ("legacy.retail.other.odcs.yaml", "id: legacy.retail.ret_001_vw_export"),
        RECON_L4: ("other.recon.yaml", "id: rec.l4.retail.finance_close"),
        LANDING: ("land.sales.other.odcs.yaml", "id: land.sales.sales_order"),
    }
    files = []
    for source, (name, old) in copies.items():
        text = (repo.root / source).read_text(encoding="utf-8")
        assert old in text
        files.append(f"{source.rpartition('/')[0]}/{name}")
        repo.write(files[-1], text.replace(old, f"{old}_other"))
    repo.commit_to_base()
    for file in files:
        repo.append(file)
    report = guard(repo)
    assert errors(report) == set()
    assert set(report.changed) == set(files)


@pytest.mark.parametrize("number", ["RET-000", "RET-002"])
def test_a_second_migration_does_not_unlock_shared_files(repo: GitRepo, number: str) -> None:
    """One of two migrations is still drafting, in both orders."""
    folder = repo.root / f"migrations/{number}-copy"
    shutil.copytree(repo.root / FOLDER, folder)
    original = (repo.root / MANIFEST).read_bytes()
    put_at_state(repo.root, "extracted")
    draft = (repo.root / MANIFEST).read_text(encoding="utf-8")
    (folder / "migration.yaml").write_text(
        draft.replace("\nid: RET-001\n", f"\nid: {number}\n"), encoding="utf-8"
    )
    (repo.root / MANIFEST).write_bytes(original)
    repo.commit_to_base()
    repo.append(INPUT)
    repo.append(TARGET)
    report = guard(repo)
    assert errors(report) == {INPUT, TARGET}
    assert signed(report) == {G2_RECORD}


def test_blocked_migration_stays_protected(repo: GitRepo) -> None:
    append_history(repo.root, "blocked", ", note: waiting")
    repo.commit_to_base()
    repo.append(TARGET)
    repo.append(LEGACY)
    report = guard(repo)
    assert errors(report) == {TARGET, LEGACY}
    assert signed(report) == {G2_RECORD}


def test_blocked_draft_stays_a_draft(repo_at: RepoAt) -> None:
    repo = repo_at("analyzed")
    append_history(repo.root, "blocked", ", note: waiting")
    repo.commit_to_base()
    repo.append(TARGET)
    repo.append(LEGACY)
    assert errors(guard(repo)) == {LEGACY}


# --- new files ------------------------------------------------------------------------------------


def test_new_files_are_drafts(repo: GitRepo) -> None:
    files = {
        "catalog/contracts/legacy/legacy.retail.new.odcs.yaml",
        "catalog/contracts/target/mart.retail.new.odcs.yaml",
        "ingestion/salesdb/customer.ingest.yaml",
        "reconciliations/retail/new.recon.yaml",
        "migrations/RET-002-new/migration.yaml",
        "migrations/RET-002-new/legacy/bundle.yaml",
    }
    for file in files:
        repo.write(file, "id: draft\n")
    report = guard(repo)
    assert errors(report) == set()
    assert set(report.changed) == files


@pytest.mark.parametrize(
    ("state", "blocked"),
    [("inventoried", False), ("extracted", False), ("analyzed", True), ("approved", True)],
)
def test_new_legacy_file_is_blocked_from_analyzed(
    repo_at: RepoAt, state: str, blocked: bool
) -> None:
    repo = repo_at(state)
    files = {EMULATION, SNAPSHOT}
    for file in files:
        repo.write(file, "select 1\n")
    assert errors(guard(repo)) == (files if blocked else set())


@pytest.mark.parametrize(("state", "blocked"), [("extracted", False), ("analyzed", True)])
def test_emulation_and_snapshot_are_drafts_before_analyzed(
    repo_at: RepoAt, state: str, blocked: bool
) -> None:
    repo = repo_at(state)
    repo.edit(MANIFEST, "emulation: null", "emulation: legacy/emulation.sql")
    files = {EMULATION, SNAPSHOT}
    for file in files:
        repo.write(file, "select 1\n")
    repo.commit_to_base()
    for file in files:
        repo.append(file)
    assert errors(guard(repo)) == (files if blocked else set())


def test_naming_a_legacy_file_as_emulation_does_not_unlock_it(repo_at: RepoAt) -> None:
    """The base decides what is a draft, not the same change."""
    repo = repo_at("extracted")
    name = LEGACY_SQL.removeprefix(f"{FOLDER}/")
    repo.edit(MANIFEST, "emulation: null", f"emulation: {name}")
    repo.append(LEGACY_SQL)
    assert errors(guard(repo)) == {LEGACY_SQL}


def test_build_folder_is_never_committed(repo: GitRepo) -> None:
    repo.write(".gitignore", "build/\n")
    repo.write("build/dbt/models/mart.sql", "select 1\n")
    assert errors(guard(repo)) == set(), "an ignored file is not part of the change"
    repo.git("add", "--force", "build/dbt/models/mart.sql")
    repo.commit()
    assert errors(guard(repo)) == {"build/dbt/models/mart.sql"}


# --- the manifest ---------------------------------------------------------------------------------

LEGACY_BLOCK = ("postfilter: null", "postfilter: \"Region <> 'HN'\"")
REMOVED_DUPLICATES = (
    "postfilter: null",
    "postfilter: null\n    deduplicate: [ReportMonth, Region]",
)
TARGET_BLOCKS = {
    "target contract": ("contract: mart.retail.monthly_net_revenue", "contract: mart.retail.other"),
    "tolerance": ("abs_tolerance: 1\n", "abs_tolerance: 1000\n"),
    "accepted difference": ("accepted_differences: []", "accepted_differences: [{case: a}]"),
    "dropped recon": ("  - rec.l4.retail.finance_close\n", ""),
    "personas": ("security: {personas: []}", "security: {}"),  # V10 would check fewer users
}


@pytest.mark.parametrize(
    ("old", "new"),
    [LEGACY_BLOCK, REMOVED_DUPLICATES, *TARGET_BLOCKS.values()],
    ids=["legacy", "removed duplicates", *TARGET_BLOCKS],
)
def test_protected_block_of_the_manifest(repo: GitRepo, old: str, new: str) -> None:
    repo.edit(MANIFEST, old, new)
    assert errors(guard(repo)) == {MANIFEST}


def test_manifest_blocks_are_protected_by_state(repo_at: RepoAt, tmp_path: Path) -> None:
    repo = repo_at("extracted")
    repo.edit(MANIFEST, *LEGACY_BLOCK)
    assert errors(guard(repo)) == set()
    repo.root.rename(tmp_path / "extracted")
    repo = repo_at("ingestion_ready")
    for change in TARGET_BLOCKS.values():
        repo.edit(MANIFEST, *change)
    assert errors(guard(repo)) == set()
    repo.edit(MANIFEST, *LEGACY_BLOCK)
    assert errors(guard(repo)) == {MANIFEST}


def test_removed_block_is_a_change(repo: GitRepo) -> None:
    repo.edit(MANIFEST, "accepted_differences: []\n", "")
    assert errors(guard(repo)) == {MANIFEST}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("title: Monthly net revenue by region", "title: Net revenue"),
        ("priority: high", "priority: low   # less urgent"),
        ("fail_on_total: false", "fail_on_total: false   # totals are only reported"),
        ("  system: salesdb\n  tool: sqlserver_object\n",
         "  tool: sqlserver_object\n  system: salesdb\n"),
        ("performance:\n  duckdb: {max_seconds: 5}\n", ""),
    ],
    ids=["title", "priority", "comment", "key order", "performance"],
)  # fmt: skip
def test_other_manifest_changes_pass(repo: GitRepo, old: str, new: str) -> None:
    repo.edit(MANIFEST, old, new)
    report = guard(repo)
    assert errors(report) == set()
    assert report.changed == (MANIFEST,)


def test_line_endings_of_the_manifest_may_change(repo: GitRepo) -> None:
    path = repo.root / MANIFEST
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert errors(guard(repo)) == set()


def test_history_may_grow(repo: GitRepo) -> None:
    append_history(repo.root, "blocked", ", note: waiting")
    append_history(repo.root, "approved")
    assert errors(guard(repo)) == set()


FIRST = '  - {from: inventoried, to: extracted, at: "2026-12-18T02:01:00Z", by: harness}\n'


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (FIRST, ""),
        (FIRST, FIRST.replace("by: harness", "by: somebody@example.com")),
        (FIRST, FIRST + FIRST),
        ("signoff: signoffs/G4.yaml", "signoff: signoffs/G1.yaml"),
    ],
    ids=["removed", "rewritten", "inserted", "last entry"],
)
@pytest.mark.parametrize("state", ["approved"])
def test_history_is_append_only(repo: GitRepo, state: str, old: str, new: str) -> None:
    assert state in (repo.root / MANIFEST).read_text(encoding="utf-8")
    repo.edit(MANIFEST, old, new)
    append_history(repo.root, "shadow")  # A longer history does not hide the change.
    assert errors(guard(repo)) == {MANIFEST}


# --- label ----------------------------------------------------------------------------------------


def test_label_allows_the_change_but_still_shows_it(repo: GitRepo) -> None:
    repo.append(TARGET)
    repo.edit(MANIFEST, *TARGET_BLOCKS["tolerance"])
    without, with_label = guard(repo), guard(repo, "documentation", LABEL)
    assert errors(without) == {TARGET, MANIFEST}
    oracle = [f for f in with_label.findings if not f.rule.startswith("SGN-")]
    assert oracle
    assert {f.severity for f in oracle} == {"warning"}
    assert errors(with_label) == set()
    assert [f.location for f in with_label.findings] == [f.location for f in without.findings]
    assert with_label.changed == without.changed
    # The label approves oracle changes, never a sign-off whose evidence changed.
    assert signed(with_label) == signed(without) == {G2_RECORD}
    assert not with_label.passed


def test_label_passes_an_oracle_change_that_no_signoff_approved(repo: GitRepo) -> None:
    repo.append(LEGACY)
    repo.edit(MANIFEST, *TARGET_BLOCKS["tolerance"])
    assert errors(guard(repo)) == {LEGACY, MANIFEST}
    with_label = guard(repo, LABEL)
    assert with_label.passed
    assert {f.severity for f in with_label.findings} == {"warning"}


@pytest.mark.parametrize(
    "label", ["", "oracle-change", "Oracle-Change-Approved", f"not-{LABEL}", f"{LABEL}-later"]
)
def test_other_labels_do_not_help(repo: GitRepo, label: str) -> None:
    repo.append(TARGET)
    report = guard(repo, label)
    assert errors(report) == {TARGET}
    assert signed(report) == {G2_RECORD}


def test_build_mode_does_not_change_the_guard(
    repo: GitRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Build mode is for the hook. In CI the base branch decides."""
    monkeypatch.setenv("HARNESS_MODE", "build")
    repo.write(".claude/settings.local.json", '{"env": {"HARNESS_MODE": "build"}}')
    repo.append(TARGET)
    assert errors(guard(repo)) == {TARGET}


# --- ways around it -------------------------------------------------------------------------------


@pytest.mark.parametrize("committed", [False, True])
def test_renamed_migration_folder(repo: GitRepo, committed: bool) -> None:
    repo.git("mv", FOLDER, "migrations/RET-001-renamed")
    repo.append("migrations/RET-001-renamed/legacy/bundle.yaml")
    if committed:
        repo.commit()
    assert {MANIFEST, BUNDLE, LEGACY_SQL, WORKBOOK} <= errors(guard(repo))


def test_deleted_manifest(repo: GitRepo) -> None:
    (repo.root / MANIFEST).unlink()
    repo.append(TARGET)
    assert errors(guard(repo)) == {MANIFEST, TARGET}


def test_lower_status_in_the_same_change(repo: GitRepo) -> None:
    put_at_state(repo.root, "extracted")
    repo.append(TARGET)
    assert errors(guard(repo)) == {MANIFEST, TARGET}


def test_step_back_in_the_same_change(repo: GitRepo) -> None:
    """A correct step back unlocks the files only after it is on the base."""
    append_history(repo.root, "extracted", ", note: start again")
    repo.append(TARGET)
    repo.append(LEGACY)
    assert errors(guard(repo)) == {MANIFEST, TARGET, LEGACY}
    repo.git("checkout", "-q", "--", TARGET, LEGACY)
    repo.commit_to_base()
    repo.append(TARGET)
    repo.append(LEGACY)
    assert errors(guard(repo)) == set()


def test_manifest_points_to_other_files(repo: GitRepo) -> None:
    repo.edit(MANIFEST, *TARGET_BLOCKS["target contract"])
    repo.edit(MANIFEST, f"  - {INGEST}\n", "  - ingestion/salesdb/other.ingest.yaml\n")
    repo.edit(MANIFEST, f"  - {STAGING}\n", "")
    for file in (TARGET, INGEST, STAGING_SQL, INPUT):
        repo.append(file)
    assert errors(guard(repo)) == {MANIFEST, TARGET, INGEST, STAGING_SQL, INPUT}


@pytest.mark.parametrize(
    "content",
    [b"", b"id: [\n", b"\xff\xfe", b"- a list\n", b"id: RET-001\nid: RET-001\n"],
    ids=["empty", "broken", "not text", "list", "key twice"],
)
def test_unreadable_manifest(repo: GitRepo, content: bytes) -> None:
    (repo.root / MANIFEST).write_bytes(content)
    repo.append(TARGET)
    assert errors(guard(repo)) == {MANIFEST, TARGET}


@pytest.mark.parametrize("same_content", [True, False])
def test_oracle_replaced_by_a_symlink(repo: GitRepo, same_content: bool) -> None:
    """A link with the same content is a change too: its target is not protected."""
    path = repo.root / TARGET
    copy = repo.root / "pipelines" / "free.yaml"
    copy.write_bytes(path.read_bytes() + (b"" if same_content else b"# changed\n"))
    path.unlink()
    path.symlink_to(copy)
    assert errors(guard(repo)) == {TARGET}


def test_oracle_folder_replaced_by_a_symlink(repo: GitRepo) -> None:
    folder = (repo.root / TARGET).parent
    folder.rename(folder.with_name("target_moved"))
    folder.symlink_to("target_moved", target_is_directory=True)
    assert TARGET in errors(guard(repo))


def test_line_endings_of_an_oracle_never_break_the_guard(repo: GitRepo) -> None:
    """The hash ignores line endings. The guard may be stricter."""
    path = repo.root / TARGET
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert errors(guard(repo)) <= {TARGET}


def test_path_that_git_quotes(repo: GitRepo) -> None:
    """The user's Git configuration decides how such a name is printed."""
    repo.git("config", "core.quotePath", "true")
    repo.append(SOURCE)
    repo.commit()
    report = guard(repo)
    assert errors(report) == {SOURCE}
    assert report.changed == (SOURCE,)


def test_hidden_file_is_no_exception(repo: GitRepo) -> None:
    hidden = "inventory/sources/.usage_export.csv"
    repo.write(hidden, "object,runs\n")
    repo.commit_to_base()
    repo.append(hidden)
    assert errors(guard(repo)) == {hidden}


# --- the base -------------------------------------------------------------------------------------


def test_changes_of_others_on_the_base_do_not_count(repo: GitRepo) -> None:
    repo.git("checkout", "-q", "main")
    repo.append(TARGET)
    repo.commit()
    repo.git("checkout", "-q", "work")
    repo.append(MART_SQL)
    repo.commit()
    report = guard(repo)
    assert errors(report) == set()
    assert report.changed == (MART_SQL,)


def test_work_on_the_base_branch_itself_is_checked(repo: GitRepo) -> None:
    repo.git("checkout", "-q", "main")
    repo.append(TARGET)
    report = guard(repo)
    assert errors(report) == {TARGET}
    assert signed(report) == {G2_RECORD}


@pytest.mark.parametrize("base", ["no-such-branch", "", "--help", "main:harness.yaml"])
def test_unknown_base_is_a_usage_error(repo: GitRepo, base: str) -> None:
    with pytest.raises(ConfigError):
        check_changes(repo.root, base)


def test_branch_without_common_history_does_not_pass(repo: GitRepo) -> None:
    repo.git("checkout", "-q", "--orphan", "unrelated")
    repo.append(TARGET)
    repo.commit()
    try:
        report = guard(repo)
    except HarnessError:
        return
    assert not report.passed


def test_folder_without_git_is_an_error(project: Path) -> None:
    with pytest.raises(HarnessError):
        check_changes(project, "main")


def test_project_in_a_subfolder_of_the_repository_does_not_pass(
    repo: GitRepo, tmp_path: Path
) -> None:
    """Git prints paths from its own root. They must not slip past the rules."""
    outer = tmp_path / "outer"
    outer.mkdir()
    (repo.root / ".git").rename(outer / ".git")
    repo.root.rename(outer / "project")
    moved = GitRepo(outer)
    moved.commit_to_base()
    moved.append(f"project/{TARGET}")
    try:
        report = check_changes(outer / "project", "main")
    except HarnessError:
        return
    assert errors(report) == {TARGET}
