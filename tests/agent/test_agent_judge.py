"""The judge of a run trusts nothing that the agent can change: not its index, not its data.

The agent works in a worktree. `judged` puts its files into a fresh checkout, and the guard and
`verify` see only that one (SPEC 16.6).
"""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import mcp_support
import pytest
from mcp_support import LEGACY_DB, tree
from runner_support import DROP, Bench, bad_mart, bench, is_running, reason_of

from git_repo import EVIDENCE, LEGACY, MANIFEST, MART, MART_SQL
from harness.core.agent import runner
from harness.core.agent.worktree import (
    budget_changed,
    changed_rules,
    changes,
    create,
    discard,
    fingerprint,
    judged,
    return_evidence,
)
from harness.core.git import resolve
from harness.core.guard import check_changes
from harness.errors import RefusedError

clean_machine = mcp_support.clean_machine
NAME = "one"


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Bench:
    with pytest.MonkeyPatch.context() as patch:
        mcp_support.isolate(patch)
        return bench(tmp_path_factory.mktemp("judge") / "one")


type Judge = Callable[[], tuple[Path, list[str]]]


@pytest.fixture
def work(project: Bench) -> Iterator[tuple[Path, Judge]]:
    """The worktree of an agent, and what the judge finds in it: its folder and the errors."""
    name = f"run-{time.monotonic_ns()}"
    folder, commit = create(project.root, name, f"agent/{name}")

    def judge() -> tuple[Path, list[str]]:
        found = judged(project.root, name, commit, folder)
        changed = changes(found, commit)
        report = check_changes(found, commit, env={}, changed=changed)
        errors = [item.location for item in report.findings if item.severity == "error"]
        return found, [*changed_rules(changed), *errors]

    yield folder, judge
    discard(project.root, name)


def git(folder: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)


def change(folder: Path, file: str) -> None:
    path = folder / file
    path.write_text(path.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")


def test_the_work_itself_is_taken_over(work: tuple[Path, Judge]) -> None:
    folder, judge = work
    (folder / MART_SQL).write_text("select 1\n", encoding="utf-8")
    (folder / MART).unlink()
    found, wrong = judge()
    assert wrong == []
    assert (found / MART_SQL).read_text(encoding="utf-8") == "select 1\n"
    assert not (found / MART).exists()


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_the_index_of_the_agent_hides_no_change(work: tuple[Path, Judge], flag: str) -> None:
    folder, judge = work
    git(folder, "update-index", flag, LEGACY)
    change(folder, LEGACY)
    assert any(LEGACY in item for item in judge()[1])


def blind(project: Bench, folder: Path, how: str) -> None:
    """Settings of the repository that the worktree shares with the main checkout."""
    if how == "ignoreStat":
        git(folder, "config", "core.ignoreStat", "true")
    elif how == "replace":
        text = (folder / LEGACY).read_bytes() + b"# changed\n"
        old = project.repo.git("rev-parse", f"HEAD:{LEGACY}").strip()
        command = ["git", "hash-object", "-w", "--stdin"]
        done = subprocess.run(command, cwd=folder, input=text, check=True, capture_output=True)
        git(folder, "replace", old, done.stdout.decode().strip())
    else:
        info = project.root / ".git" / "info"
        info.mkdir(exist_ok=True)
        (info / "attributes").write_text(f"{LEGACY} filter=same\n", encoding="utf-8")
        clean = f"touch {project.plan}/filter-ran; git cat-file blob HEAD:{LEGACY}"
        git(folder, "config", "filter.same.clean", clean)
        git(folder, "config", "filter.same.smudge", clean)


def see_again(project: Bench) -> None:
    """Undo `blind`: the repository is shared by the tests of this module."""
    config = (project.root / ".git" / "config").read_text(encoding="utf-8")
    for name in ("core.ignoreStat", "filter.same.clean", "filter.same.smudge"):
        if name.split(".")[-1] in config.replace("ignorestat", "ignoreStat"):
            project.repo.git("config", "--unset-all", name)
    for ref in project.repo.git("replace", "-l").split():
        project.repo.git("replace", "-d", ref)
    (project.root / ".git" / "info" / "attributes").unlink(missing_ok=True)


@pytest.mark.parametrize("how", ["ignoreStat", "replace", "filter"])
def test_the_settings_of_the_agent_hide_no_change(
    work: tuple[Path, Judge], project: Bench, how: str
) -> None:
    folder, judge = work
    blind(project, folder, how)
    try:
        change(folder, LEGACY)
        found, wrong = judge()
        assert any(LEGACY in item for item in wrong)
        ran = project.plan / "filter-ran"
        ran.unlink(missing_ok=True)
        for args in (["status"], ["diff", "HEAD"], ["add", "-A"]):
            git(found, *args)
        assert not ran.exists(), "Git ran a command of the agent in the folder of the judge"
    finally:
        see_again(project)


def test_a_changed_file_in_the_judged_folder_is_noticed(work: tuple[Path, Judge]) -> None:
    found, _ = work[1]()
    before = fingerprint(found)
    (found / "build").mkdir(exist_ok=True)
    (found / "build" / "made-by-verify").write_text("x", encoding="utf-8")
    assert fingerprint(found) == before
    for file in (MART_SQL, LEGACY_DB, DROP):
        kept = (found / file).read_bytes()
        (found / file).write_bytes(kept + b"x")
        assert fingerprint(found) != before, file
        (found / file).write_bytes(kept)
    assert fingerprint(found) == before
    (found / "transforms" / "new.sql").write_text("select 1\n", encoding="utf-8")
    assert fingerprint(found) != before


@pytest.mark.parametrize(
    "file",
    [
        "packs/retail-ecommerce/parity_profiles/loose.yaml",
        "standards/waivers.yaml",
        "platforms/duckdb/profile.yaml",
        "governance/policies/ai_usage.yaml",
        ".gitattributes",
        "harness.yaml",
    ],
)
def test_what_decides_about_the_work_may_not_change(work: tuple[Path, Judge], file: str) -> None:
    folder, judge = work
    path = folder / file
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write("# changed\n")
    assert file in judge()[1]


def test_the_budget_of_a_run_may_not_change(work: tuple[Path, Judge]) -> None:
    """A person may change it, with a review. A run that does it makes its own V11 green."""
    folder, judge = work
    path = folder / MANIFEST
    start = path.read_text(encoding="utf-8")
    assert start.count("max_seconds: 5}") == 1
    commit = resolve(folder, "HEAD")
    assert not budget_changed(judge()[0], commit, MANIFEST)
    path.write_text(start.replace("max_seconds: 5}", "max_seconds: 500}"), encoding="utf-8")
    assert budget_changed(judge()[0], commit, MANIFEST)


def test_a_file_that_git_ignores_does_not_count(work: tuple[Path, Judge], project: Bench) -> None:
    """The guard would not see it, so `verify` must not either."""
    folder, judge = work
    exclude = project.root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text("standards/\n", encoding="utf-8")
    try:
        file = "standards/more.yaml"
        (folder / file).parent.mkdir(exist_ok=True)
        (folder / file).write_text("rules: []\n", encoding="utf-8")
        found, wrong = judge()
        assert file in wrong or not (found / file).exists()
    finally:
        exclude.unlink()


@pytest.mark.parametrize("file", [LEGACY_DB, DROP])
def test_the_source_data_comes_from_the_main_checkout(
    work: tuple[Path, Judge], project: Bench, file: str
) -> None:
    """Another old system would give the numbers that the mart gives."""
    folder, judge = work
    (folder / file).write_bytes(b"other data")
    found, wrong = judge()
    assert wrong == []
    assert (found / file).read_bytes() == (project.root / file).read_bytes() != b"other data"


def test_evidence_of_the_agent_is_no_evidence(work: tuple[Path, Judge]) -> None:
    folder, judge = work
    (folder / EVIDENCE).write_text("of the agent", encoding="utf-8")
    found, _ = judge()
    assert (found / EVIDENCE).read_text(encoding="utf-8") != "of the agent"
    (found / EVIDENCE).write_text("of the judge", encoding="utf-8")
    return_evidence(found, folder, str(Path(MANIFEST).parent))
    assert (folder / EVIDENCE).read_text(encoding="utf-8") == "of the judge"


@pytest.mark.parametrize("kind", ["link", "folder link", "pipe", "repository"])
def test_only_plain_files_are_taken_over(
    work: tuple[Path, Judge], tmp_path: Path, kind: str
) -> None:
    folder, judge = work
    place = folder / "transforms" / "new"
    if kind == "link":
        place.symlink_to(folder / LEGACY)
    elif kind == "folder link":
        place.symlink_to(tmp_path, target_is_directory=True)
    elif kind == "pipe":
        os.mkfifo(place)
    else:
        (place / ".git").mkdir(parents=True)
        (place / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    with pytest.raises(RefusedError):
        judge()


def test_judging_changes_nothing_in_the_main_checkout(
    work: tuple[Path, Judge], project: Bench
) -> None:
    def files() -> dict[str, str]:
        ours = (".git/", ".harness/")
        return {
            path: item for path, item in tree(project.root).items() if not path.startswith(ours)
        }

    before = files()
    change(work[0], MART_SQL)
    work[1]()
    assert files() == before


# --- whole runs ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "start",
    ["", "setsid ", "env -i setsid ", "env -i setsid setsid -f "],
    ids=["child", "own session", "no variables", "a daemon"],
)
def test_nothing_of_the_agent_runs_while_it_is_judged(tmp_path: Path, start: str) -> None:
    """A process that stays behind could change the files between the guard and `verify`."""
    pid = tmp_path / "pid"
    turn = bad_mart(1)
    turn["shell"] = f"{start}bash -c 'echo $$ > {pid}; exec sleep 600' >/dev/null 2>&1 & sleep 1"
    done = bench(tmp_path / "left", [turn]).run()
    assert reason_of(done.data) == "same_symptom", done.text
    assert not is_running(int(pid.read_text(encoding="utf-8")))


def test_an_agent_that_stops_its_keeper_never_gets_green(tmp_path: Path) -> None:
    """What it starts after that is found by nobody, so the run ends."""
    turn = bad_mart(1)
    turn["shell"] = "kill -9 $(ps -o ppid= -p $PPID)"
    done = bench(tmp_path / "killed", [turn]).run()
    assert reason_of(done.data) == "agent_failed", done.text


def test_a_change_during_verify_ends_the_run(
    project: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever does it: the result does not belong to the files that the guard saw."""

    def verify(_: object, judge: Path) -> dict[str, Any]:
        change(judge, MART_SQL)
        return {"status": "pass", "steps": [{"id": "V1", "status": "pass"}]}

    monkeypatch.setattr(runner._Loop, "_verify", verify)
    for name, value in project.env.items():
        monkeypatch.setenv(name, value)
    run = runner.run_agent(project.root, "RET-001", "fake", dict(os.environ))
    assert run.stop == "guard_violation"
    assert "while they were judged" in run.detail


def test_the_agent_cannot_move_the_base(tmp_path: Path) -> None:
    """It has the branches of the main checkout. The run names the commit that was approved."""
    base = tmp_path / "base"
    commit = "git -c user.name=A -c user.email=a@example.com commit -q --allow-empty -m x"
    move = f'printf %s "$HARNESS_BASE_REF" > {base}; {commit}; git update-ref refs/heads/main HEAD'
    found = bench(tmp_path / "moved", [{**bad_mart(1), "shell": move}])
    approved = found.repo.git("rev-parse", "main").strip()
    done = found.run()
    assert reason_of(done.data) == "same_symptom", done.text
    assert base.read_text(encoding="utf-8") == approved
    assert found.repo.git("rev-parse", "main").strip() != approved, "the agent did move it"
