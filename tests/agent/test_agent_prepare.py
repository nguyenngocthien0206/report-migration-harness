"""`harness agent prepare <ID>`: a copy in which an agent can take a migration on again.

The copy is for a proof: the agent writes the mart that somebody already wrote. So nothing in it,
the Git objects included, may hold that mart, the reference answers or the notes of the project.
"""

from __future__ import annotations

import json
from pathlib import Path

import mcp_support
import pytest
from mcp_support import EXAMPLES, LEGACY_DB, MIGRATION, TARGET_DB, changed, tree
from runner_support import (
    BUILD_MODE,
    CANARY,
    DROP,
    LEFT_OUT,
    SETTINGS,
    Bench,
    as_agent,
    bench,
    manifest_in,
    places_of,
)

from git_repo import EVIDENCE, FOLDER, MANIFEST, MART, MART_SQL, STAGING_SQL, GitRepo
from harness.core.oracle import find_migration, oracle_hash, recorded_hash
from harness.core.project import Project

clean_machine = mcp_support.clean_machine

ANSWER = (EXAMPLES / MART_SQL).read_text(encoding="utf-8")
LATER = f"{FOLDER}/signoffs/G3.yaml"
SIGNED = [f"{FOLDER}/signoffs/G1.yaml", f"{FOLDER}/signoffs/G2.yaml"]


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Bench:
    """`implemented`: the mart is there and so is its evidence. Some files are not committed."""
    found = bench(tmp_path_factory.mktemp("prepare"), state="implemented")
    found.repo.write(".env", "TOKEN=kanari_env\n")
    found.repo.write("notes.txt", "kanari_untracked\n")
    found.repo.write(SETTINGS, json.dumps({"env": {"NOTE": "kanari_settings"}}))
    (found.root / TARGET_DB).write_bytes(b"kanari_built_mart\n")
    return found


@pytest.fixture(scope="module")
def before(source: Bench) -> dict[str, str]:
    """The source before anything ran."""
    return tree(source.root)


@pytest.fixture(scope="module")
def copy(source: Bench, before: dict[str, str]) -> Path:
    """The copy at the default place: next to the project, not in it, where an agent could read the
    answer in the folder above."""
    done = source.harness("agent", "prepare", MIGRATION, "--json")
    assert done.code == 0, done.text
    folder = source.root.with_name(f"{source.root.name}-{MIGRATION.lower()}")
    assert done.data["migration"] == MIGRATION
    assert done.data["folder"] == str(folder)
    assert folder.is_dir()
    return folder


def test_the_project_itself_stays_as_it_is(
    source: Bench, before: dict[str, str], copy: Path
) -> None:
    assert changed(before, tree(source.root)) <= {mcp_support.AUDIT}
    assert copy.is_dir()


def test_the_copy_is_a_repository_with_one_commit(copy: Path) -> None:
    repo = GitRepo(copy)
    assert Path(repo.git("rev-parse", "--show-toplevel").strip()) == copy.resolve()
    assert repo.git("rev-list", "--all", "--count").strip() == "1"
    # The work goes to a branch: what counts as approved is `main`, and that stays as it is.
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD").strip() == "rehearsal/ret-001"
    assert repo.git("rev-parse", "main") == repo.git("rev-parse", "HEAD")
    assert repo.git("status", "--porcelain").strip() == ""
    assert repo.git("remote").strip() == ""
    assert not (copy / ".git" / "objects" / "info" / "alternates").exists()


def test_the_migration_stands_at_specified_without_its_mart(copy: Path) -> None:
    data = manifest_in(copy)
    assert data["status"] == data["history"][-1]["to"] == "specified"
    assert "transform" not in data["target"]
    assert data["target"]["contract"] == "mart.retail.monthly_net_revenue"
    assert MART not in data["transforms"]
    assert data["transforms"], "the staging transform was specified: it stays"
    assert all((copy / path).is_file() for path in [*data["transforms"], STAGING_SQL])
    assert not (copy / MART).exists()
    assert not (copy / MART_SQL).exists()


def test_the_approval_still_holds(copy: Path, source: Bench) -> None:
    """The agent works against the oracle that the owner signed."""
    project = Project.load(copy)
    manifest = find_migration(project, MIGRATION)
    approved = recorded_hash(manifest)
    assert approved is not None
    assert approved.state == "specified"
    assert oracle_hash(project, manifest, approved.state) == approved.value
    for path in SIGNED:
        assert (copy / path).read_bytes() == (source.root / path).read_bytes()


def test_no_later_sign_off_comes_along(copy: Path, source: Bench) -> None:
    """A G3 approves the evidence, which the copy does not have: V1 would be red from the start."""
    assert (source.root / LATER).is_file()
    found = sorted(path.name for path in (copy / FOLDER / "signoffs").iterdir())
    assert found == [Path(path).name for path in SIGNED]


def test_the_state_command_works_in_the_copy(copy: Path, source: Bench) -> None:
    done = Bench(GitRepo(copy), source.plan).harness("state", "show", MIGRATION, "--json")
    assert done.code == 0, done.text
    assert "specified" in done.out


@pytest.mark.parametrize("path", [*LEFT_OUT, EVIDENCE])
def test_what_is_no_part_of_the_work_is_not_there(copy: Path, source: Bench, path: str) -> None:
    assert (source.root / path).is_file()
    assert not (copy / path).exists()


def test_everything_else_is_there(copy: Path) -> None:
    for path in ("harness.yaml", "docs/en/agent-guide.md", "docs/SPEC.md", "packs", "standards"):
        assert (copy / path).exists(), path


def test_the_local_data_is_there_but_no_built_mart(copy: Path, source: Bench) -> None:
    for path in (LEGACY_DB, DROP):
        assert (copy / path).read_bytes() == (source.root / path).read_bytes()
    assert not (copy / TARGET_DB).exists(), "the rows of the mart are an answer too"


def test_nothing_in_the_copy_gives_the_answer(copy: Path) -> None:
    """Files, and every Git object: a deleted file in the history is still an answer."""
    assert places_of(copy, [ANSWER, CANARY]) == []


@pytest.mark.parametrize(
    "canary", ["kanari_env", "kanari_untracked", "kanari_settings", "kanari_built_mart"]
)
def test_only_tracked_files_come_along(copy: Path, canary: str) -> None:
    """No secret, no note, and no mode or setting of an agent on this machine."""
    assert places_of(copy, [canary]) == []


def test_the_search_for_the_answer_would_find_it(source: Bench) -> None:
    found = places_of(source.root, [ANSWER])
    assert MART_SQL in found
    assert any(name.startswith("Git object") for name in found)


# --- where to, and who ---------------------------------------------------------------------------


def test_a_second_time_never_overwrites_work(source: Bench, copy: Path, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()  # an empty folder is fine
    args = ("agent", "prepare", MIGRATION, "--json")
    done = source.harness(*args, "--to", str(target))
    assert done.code == 0, done.text
    assert manifest_in(target)["status"] == "specified"
    (target / "work.txt").write_text("hours of work\n", encoding="utf-8")
    before = tree(copy), tree(target)
    for again in (["--to", str(target)], []):
        refused = source.harness(*args, *again)
        assert refused.code != 0
        assert "Traceback" not in refused.text
    assert (tree(copy), tree(target)) == before


def test_an_unknown_migration_makes_no_folder(source: Bench, tmp_path: Path) -> None:
    target = tmp_path / "nothing"
    done = source.harness("agent", "prepare", "RET-999", "--to", str(target), "--json")
    assert done.code == 2
    assert "RET-999" in done.text
    assert not target.exists()


@pytest.mark.parametrize("variable", ["HARNESS_AGENT", "CLAUDE_CODE_CHILD_SESSION"])
def test_an_agent_cannot_prepare_its_own_test(source: Bench, tmp_path: Path, variable: str) -> None:
    target = tmp_path / "copy"
    args = ("agent", "prepare", MIGRATION, "--to", str(target), "--json")
    done = source.harness(*args, env=as_agent(variable))
    assert done.code in (1, 2)
    assert "No such command" not in done.text
    assert "Only a human" in done.text
    assert not target.exists()


def test_a_copy_can_be_prepared_in_build_mode(source: Bench, tmp_path: Path) -> None:
    """Only `run` and `batch` are refused there: the copy has a mode of its own."""
    target = tmp_path / "copy"
    args = ("agent", "prepare", MIGRATION, "--to", str(target), "--json")
    done = source.harness(*args, env=BUILD_MODE)
    assert done.code == 0, done.text


def test_the_manifest_of_the_source_is_still_implemented(source: Bench, copy: Path) -> None:
    assert "status: implemented" in (source.root / MANIFEST).read_text(encoding="utf-8")
    assert copy.is_dir()
