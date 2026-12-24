"""Solved when: build vs runtime mode. `check_path` answers the hook before an agent edits."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from git_repo import (
    ANALYSIS,
    BUNDLE,
    DELIVERY,
    EVAL_ANSWER,
    EVIDENCE,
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
    METRIC,
    PIPELINE,
    RECON_L2,
    RECON_L4,
    REFDATA,
    REFERENCE,
    REPORT,
    ROLES,
    SIGNOFF,
    SOURCE,
    STAGING,
    STAGING_SQL,
    SYSTEM,
    TARGET,
    WAIVERS,
    Bases,
    GitRepo,
    append_history,
    isolate,
    put_at_state,
)
from harness.core.guard import check_path

type RepoAt = Callable[[str], GitRepo]

BUILD = {"HARNESS_MODE": "build"}
SPEC = "docs/SPEC.md"
DECISIONS = "docs/DECISIONS.md"

BLOCKED = (
    BUNDLE, LEGACY_SQL, LEGACY, SYSTEM, LANDING, INPUT, INGEST, STAGING, STAGING_SQL, TARGET,
    RECON_L2, RECON_L4, FIGURES, SOURCE, FIXTURE, METRIC, ROLES, REFDATA, REFERENCE, WAIVERS,
    EVAL_ANSWER, EVIDENCE, SIGNOFF,
)  # fmt: skip
NEVER = (
    "build/dbt/models/mart.sql",
    f"{FOLDER}/evidence/parity/diffs/feb.csv",
    f"{FOLDER}/signoffs/G5.yaml",
    "migrations/RET-009-new/signoffs/G1.yaml",
    ".harness/breaks/dev.jsonl",  # an agent never accepts a break, whichever tool it uses
)
ALLOWED = (
    MANIFEST, ANALYSIS, MART, MART_SQL, "transforms/intermediate/retail/int_orders.sql", PIPELINE,
    DELIVERY, REPORT, "src/harness/cli.py", "README.md",
    # Drafts that do not exist yet.
    "catalog/contracts/target/mart.retail.new.odcs.yaml",
    "reconciliations/retail/new.recon.yaml",
    "migrations/RET-009-new/legacy/bundle.yaml",
    "packs/retail-ecommerce/metrics/new_metric.yaml",
    # The name only looks protected.
    "docs/build/notes.md",
    "governance_notes.md",
)  # fmt: skip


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


def blocked(repo: GitRepo, path: str, env: dict[str, str] | None = None) -> bool:
    reason = check_path(repo.root, path, env or {})
    assert reason is None or reason.strip(), "a block needs a reason"
    return reason is not None


# --- runtime mode ---------------------------------------------------------------------------------


@pytest.mark.parametrize("mode", [{}, {"HARNESS_MODE": "runtime"}, {"HARNESS_MODE": "Build"}])
def test_runtime_mode_protects_the_oracles(repo: GitRepo, mode: dict[str, str]) -> None:
    paths = (*BLOCKED, *NEVER)
    assert [path for path in paths if not blocked(repo, path, mode)] == []


def test_runtime_mode_leaves_the_work_of_the_agent_open(repo: GitRepo) -> None:
    assert [path for path in ALLOWED if blocked(repo, path)] == []


def test_files_open_up_to_their_state(repo_at: RepoAt) -> None:
    repo = repo_at("analyzed")
    assert blocked(repo, LEGACY)
    drafts = (SYSTEM, LANDING, INPUT, INGEST, STAGING, STAGING_SQL, TARGET, RECON_L4)
    assert [path for path in drafts if blocked(repo, path)] == []
    put_at_state(repo.root, "inventoried")
    append_history(repo.root, "extracted")
    assert blocked(repo, LEGACY), "the base still says `analyzed`"


def test_state_of_the_working_tree_protects_too(repo_at: RepoAt) -> None:
    """The gate was passed on this branch, before the branch was merged."""
    repo = repo_at("analyzed")
    assert not blocked(repo, TARGET)
    append_history(repo.root, "ingestion_ready")
    assert blocked(repo, INGEST)
    assert not blocked(repo, TARGET)
    append_history(repo.root, "specified")
    assert blocked(repo, TARGET)


def test_lower_status_in_the_working_tree_unlocks_nothing(repo: GitRepo) -> None:
    put_at_state(repo.root, "inventoried")
    assert [path for path in BLOCKED if not blocked(repo, path)] == []


def test_blocked_migration_stays_protected(repo_at: RepoAt) -> None:
    repo = repo_at("specified")
    append_history(repo.root, "blocked", ", note: waiting")
    repo.commit_to_base()
    assert blocked(repo, TARGET)
    assert blocked(repo, LEGACY)


@pytest.mark.parametrize(("state", "expected"), [("extracted", False), ("analyzed", True)])
def test_new_legacy_file_is_a_draft_before_analyzed(
    repo_at: RepoAt, state: str, expected: bool
) -> None:
    repo = repo_at(state)
    for name in ("emulation.sql", "snapshot/h1.csv"):
        assert blocked(repo, f"{FOLDER}/legacy/{name}") is expected
    assert blocked(repo, BUNDLE)


# --- build mode -----------------------------------------------------------------------------------


def test_build_mode_allows_everything_but_the_spec(repo: GitRepo) -> None:
    paths = (*BLOCKED, *NEVER, *ALLOWED)
    assert [path for path in paths if blocked(repo, path, BUILD)] == []
    assert blocked(repo, SPEC, BUILD)
    assert blocked(repo, DECISIONS, BUILD)


def test_build_mode_from_the_settings_file(repo: GitRepo) -> None:
    repo.write(".claude/settings.local.json", '{"env": {"HARNESS_MODE": "build"}}')
    assert not blocked(repo, TARGET)
    assert blocked(repo, TARGET, {"HARNESS_MODE": ""}), "the environment wins"
    assert blocked(repo, SPEC)


@pytest.mark.parametrize("mode", ["build", "runtime"])
def test_spec_needs_its_own_permission(repo: GitRepo, mode: str) -> None:
    for value in ("", "0", "true"):
        env = {"HARNESS_MODE": mode, "HARNESS_ALLOW_SPEC_EDIT": value}
        assert blocked(repo, SPEC, env)
        assert blocked(repo, DECISIONS, env)
    env = {"HARNESS_MODE": mode, "HARNESS_ALLOW_SPEC_EDIT": "1"}
    assert not blocked(repo, SPEC, env)
    assert not blocked(repo, DECISIONS, env)
    assert blocked(repo, TARGET, env) is (mode == "runtime")


# --- the base -------------------------------------------------------------------------------------


def test_base_can_be_another_branch(repo: GitRepo) -> None:
    extra = "reference_data/telco/extra.csv"
    repo.write(extra, "code,name\n")
    repo.commit()
    repo.git("branch", "release")
    assert not blocked(repo, extra), "it is a draft for `main`"
    assert blocked(repo, extra, {"HARNESS_BASE_REF": "release"})


ORACLES = (BUNDLE, LEGACY, INGEST, STAGING_SQL, TARGET, RECON_L4, FIGURES, ROLES, FIXTURE, REFDATA)


@pytest.mark.parametrize("problem", ["unknown base", "no git", "broken manifest"])
def test_when_in_doubt_existing_oracles_are_blocked(repo_at: RepoAt, problem: str) -> None:
    """In state `inventoried` most of these would be drafts, if the guard could be sure."""
    repo = repo_at("inventoried")
    env = {}
    if problem == "unknown base":
        env = {"HARNESS_BASE_REF": "no-such-branch"}
    elif problem == "no git":
        shutil.rmtree(repo.root / ".git")
    else:
        (repo.root / MANIFEST).write_text("id: [\n", encoding="utf-8")
        repo.commit_to_base()
    assert [path for path in ORACLES if not blocked(repo, path, env)] == []
    for path in (MART_SQL, ANALYSIS, PIPELINE):
        assert not blocked(repo, path, env), path


def test_broken_manifest_in_the_working_tree_unlocks_nothing(repo: GitRepo) -> None:
    (repo.root / MANIFEST).write_text("id: [\n", encoding="utf-8")
    assert [path for path in BLOCKED if not blocked(repo, path)] == []


# --- spelling of the path -------------------------------------------------------------------------


def test_path_can_be_written_in_many_ways(repo: GitRepo, tmp_path: Path) -> None:
    name = TARGET.rpartition("/")[2]
    for path in (
        str(repo.root / TARGET),
        f"./{TARGET}",
        f"transforms/../{TARGET}",
        f"transforms/no-such-folder/../../{TARGET}",
        TARGET.replace("/", "//"),
        f"../{repo.root.name}/{TARGET}",
        f"catalog/contracts/input/../target/{name}",
    ):
        assert blocked(repo, path), path
    (tmp_path / "other").symlink_to(repo.root, target_is_directory=True)
    assert blocked(repo, str(tmp_path / "other" / TARGET))
    assert check_path(tmp_path / "other", str(repo.root / TARGET), {}) is not None


def test_symlinks_to_an_oracle_are_blocked(repo: GitRepo, tmp_path: Path) -> None:
    (repo.root / "pipelines" / "link.yaml").symlink_to(repo.root / TARGET)
    (repo.root / "pipelines" / "folder").symlink_to((repo.root / LEGACY).parent)
    (tmp_path / "outside.yaml").symlink_to(repo.root / TARGET)
    assert blocked(repo, "pipelines/link.yaml")
    assert blocked(repo, f"pipelines/folder/{LEGACY.rpartition('/')[2]}")
    assert blocked(repo, str(tmp_path / "outside.yaml"))


def test_oracle_that_became_a_symlink_is_still_blocked(repo: GitRepo) -> None:
    path = repo.root / TARGET
    path.unlink()
    path.symlink_to(repo.root / PIPELINE)
    assert blocked(repo, TARGET)


def test_paths_outside_the_project_are_not_our_business(repo: GitRepo, tmp_path: Path) -> None:
    for path in (str(tmp_path / "notes.md"), "../notes.md", str(tmp_path / TARGET), "/etc/hosts"):
        assert not blocked(repo, path), path
