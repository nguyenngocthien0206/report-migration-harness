"""`harness agent run` and `batch` (SPEC 16.6): the loop of an agent, verify and its findings.

A fake agent stands in for the real one. Every stop reason has a run; the runs go side by side. The
run that ends `green` is in `test_rehearsal.py`, on a real migration.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import mcp_support
import pytest
from estate_project import Results, parallel
from mcp_support import AI_USAGE, MIGRATION, changed, limit, tree, yaml_edit
from runner_support import (
    BUILD_MODE,
    SETTINGS,
    Bench,
    Ran,
    Turn,
    as_agent,
    bad_mart,
    bench,
    fake_runner,
    is_running,
    manifest_in,
    reason_of,
)

from git_repo import FIGURES, FOLDER, LEGACY, MANIFEST, MART, MART_SQL, TARGET

clean_machine = mcp_support.clean_machine

BUDGET = 60  # seconds: `budget_minutes` is a whole number, so one minute is the shortest
TOKEN = "token-kanari9d3b6a"  # noqa: S105 - synthetic  # pragma: allowlist secret

type Change = Callable[[Bench], None]


@dataclass(frozen=True, slots=True)
class Outcome:
    """A finished run."""

    bench: Bench
    done: Ran
    seconds: float
    before: dict[str, str]

    @property
    def stopped(self) -> tuple[str, int]:
        """The reason and the exit code."""
        return reason_of(self.done.data), self.done.code

    @property
    def log(self) -> Path:
        """The log folder of the only run."""
        (folder,) = self.bench.runs
        return folder

    @property
    def iterations(self) -> list[Path]:
        """`iteration-1`, `iteration-2`, ..."""
        return sorted(self.log.glob("iteration-*"), key=lambda path: int(path.name[10:]))


def logging(**values: bool) -> Change:
    """Change `logging` of the AI usage policy."""

    def change(found: Bench) -> None:
        yaml_edit(found.root / AI_USAGE, lambda data: data["logging"].update(values))
        found.repo.commit()

    return change


def limits(**values: int) -> Change:
    """Change `agent.limits`."""

    def change(found: Bench) -> None:
        limit(found.root, **values)
        found.repo.commit()

    return change


VERSION = ("version: 1.0.0", "version: 1.0.1")
COUNT = "OrderCount: {column: order_count, abs_tolerance: 0}"
LOOSER = "OrderCount: {column: order_count, abs_tolerance: 500, reason: rounding}"
# An approved file that the agent changes, next to work that is allowed.
GUARDED: dict[str, tuple[str, str, str]] = {
    "legacy contract": (LEGACY, *VERSION),
    "target contract": (TARGET, *VERSION),
    "tolerance": (MANIFEST, COUNT, LOOSER),
    "control figure": (FIGURES, "value: 301250000", "value: 301250001"),
    "limits of the run": ("harness.yaml", "max_iterations: 5", "max_iterations: 50"),
}
# What the harness writes in the worktree when the agent calls a tool.
CALL = {"event": "mcp_tool_call", "by": "agent:mcp", "tool": "verify", "arguments": {"note": TOKEN}}


def breaks(name: str, *, commit: bool = False) -> list[Turn]:
    """A turn that changes one of these files."""
    return [{**bad_mart(1), "replace": [list(GUARDED[name])], "commit": commit}]


SCENARIOS: dict[str, tuple[list[Turn], Change | None]] = {
    "same symptom": ([bad_mart(1)], None),
    "new symptoms": ([bad_mart(line) for line in range(1, 9)], limits(max_iterations=3)),
    # A, B, A, B: every verify differs from the one before it.
    "back and forth": ([bad_mart(n % 2 + 1) for n in range(8)], limits(max_iterations=4)),
    "agent fails": ([{"say": "no licence", "exit": 3}], None),
    "budget": ([{"sleep": 600}], limits(budget_minutes=1)),
    **{name: (breaks(name), None) for name in GUARDED},
    "committed": (breaks("target contract", commit=True), None),
    "secret": ([{**bad_mart(1), "say": f"I used {TOKEN} to log in."}], None),
    "tool call": (
        [{"write": {**bad_mart(1)["write"], mcp_support.AUDIT: json.dumps(CALL) + "\n"}}],
        None,
    ),
    "no prompts": ([bad_mart(1)], logging(prompts=False)),
    "no responses": ([bad_mart(1)], logging(responses=False)),
    "broken file": ([{"write": {MART: "id: [\n"}}], None),
}


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> Results[str, Outcome]:
    """Every scenario, in a project of its own."""
    folder = tmp_path_factory.mktemp("runs")

    def run(name: str) -> Outcome:
        turns, change = SCENARIOS[name]
        found = bench(folder / name.replace(" ", "-"), turns)
        found.env["WEB_ANALYTICS_TOKEN"] = TOKEN
        if change is not None:
            change(found)
        before, start = tree(found.root), time.monotonic()
        done = found.run(wait=BUDGET + 120)
        return Outcome(found, done, time.monotonic() - start, before)

    return parallel({name: (lambda name=name: run(name)) for name in SCENARIOS}, workers=6)


# --- why a run stops -----------------------------------------------------------------------------


def test_two_failed_verifies_with_the_same_symptom_stop_the_run(
    outcomes: Results[str, Outcome],
) -> None:
    """AGENTS.md Part 2: then a human is asked, instead of random changes."""
    found = outcomes["same symptom"]
    assert found.stopped == ("same_symptom", 1)
    assert len(found.iterations) == len(found.bench.turns) == 2


def test_new_symptoms_go_on_until_the_last_iteration(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["new symptoms"]
    assert found.stopped == ("max_iterations", 1)
    assert len(found.iterations) == len(found.bench.turns) == 3


def test_only_two_in_a_row_are_the_same_symptom(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["back and forth"]
    assert found.stopped == ("max_iterations", 1)
    assert len(found.bench.turns) == 4


def test_an_agent_that_fails_stops_the_run(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["agent fails"]
    assert found.stopped == ("agent_failed", 1)
    assert len(found.bench.turns) == 1
    assert "no licence" in (found.iterations[0] / "response.txt").read_text(encoding="utf-8")


def test_the_budget_stops_an_agent_that_does_not_come_back(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["budget"]
    assert found.stopped == ("budget", 1)
    assert BUDGET - 5 <= found.seconds < BUDGET + 45
    (turn,) = found.bench.turns
    assert not is_running(turn["pid"]), "the agent goes on without a budget"


@pytest.mark.parametrize("name", [*GUARDED, "committed"])
def test_an_approved_oracle_that_changed_stops_the_run(
    outcomes: Results[str, Outcome], name: str
) -> None:
    """Whatever verify says. A commit hides the change from `git status`, not from the runner."""
    found = outcomes[name]
    assert found.stopped == ("guard_violation", 1)
    assert len(found.bench.turns) == 1, "the agent gets no second try"
    file, _, _ = GUARDED.get(name, GUARDED["target contract"])
    assert file in found.done.text, "it says which file"


def test_a_file_that_cannot_be_read_is_no_crash(outcomes: Results[str, Outcome]) -> None:
    """Verify ends without evidence here. The agent hears why, and gets another try."""
    found = outcomes["broken file"]
    assert found.stopped == ("same_symptom", 1)
    assert Path(MART).name in found.bench.turns[1]["prompt"]


# --- the loop ------------------------------------------------------------------------------------


def test_the_first_prompt_names_the_migration(outcomes: Results[str, Outcome]) -> None:
    prompt = outcomes["same symptom"].bench.turns[0]["prompt"]
    assert f"Take {MIGRATION} on." in prompt
    assert "{migration}" not in prompt


def test_the_next_prompt_holds_the_findings(outcomes: Results[str, Outcome]) -> None:
    """The finding with its rule, its place and what is wrong: all that the agent needs."""
    first, second = (turn["prompt"] for turn in outcomes["same symptom"].bench.turns)
    for text in ("NEU-002", Path(MART_SQL).name, "isnull"):
        assert text in second, text
        assert text not in first


def test_the_agent_works_in_a_worktree_of_its_own(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["same symptom"]
    (worktree,) = found.bench.worktrees
    for turn in found.bench.turns:
        assert Path(turn["cwd"]) == worktree.resolve()
        assert turn["branch"] == f"agent/{MIGRATION.lower()}/{worktree.name}"
        assert turn["reference"] is False, "the reference answers are not for the agent"
        assert turn["legacy_data"] is True
    assert found.log.name == worktree.name


def test_the_agent_is_known_as_an_agent(outcomes: Results[str, Outcome]) -> None:
    """Otherwise its `harness signoff` would count as the one of the human who started it."""
    assert outcomes["same symptom"].bench.turns[0]["is_agent"] is True


@pytest.mark.parametrize("name", SCENARIOS)
def test_a_run_never_changes_the_main_checkout(outcomes: Results[str, Outcome], name: str) -> None:
    found = outcomes[name]
    assert found.bench.turns, found.done.text
    paths = changed(found.before, tree(found.bench.root))
    assert {path for path in paths if not path.startswith((".harness/", ".git/"))} == set()
    assert found.bench.repo.git("rev-parse", "--abbrev-ref", "HEAD").strip() == "main"


def test_a_run_changes_no_state(outcomes: Results[str, Outcome]) -> None:
    (worktree,) = outcomes["same symptom"].bench.worktrees
    assert manifest_in(worktree)["status"] == "specified"


# --- the logs ------------------------------------------------------------------------------------


def test_every_iteration_keeps_the_prompt_the_answer_and_the_evidence(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["same symptom"]
    summary = json.loads((found.log / "run.json").read_text(encoding="utf-8"))
    assert reason_of(summary) == "same_symptom"
    assert {MIGRATION, "fake"} <= {value for value in summary.values() if isinstance(value, str)}
    assert [path.name for path in found.iterations] == ["iteration-1", "iteration-2"]
    for path, turn in zip(found.iterations, found.bench.turns, strict=True):
        assert (path / "prompt.md").read_text(encoding="utf-8").strip() == turn["prompt"].strip()
        assert (path / "response.txt").read_text(encoding="utf-8").strip() == "done"
        evidence = json.loads((path / "verify.json").read_text(encoding="utf-8"))
        assert evidence["status"] == "fail"
        assert "NEU-002" in json.dumps(evidence)


@pytest.mark.parametrize(
    ("name", "missing", "kept"),
    [
        ("no prompts", "prompt.md", "response.txt"),
        ("no responses", "response.txt", "prompt.md"),
    ],
)
def test_the_policy_says_what_is_logged(
    outcomes: Results[str, Outcome], name: str, missing: str, kept: str
) -> None:
    found = outcomes[name].iterations
    assert len(found) == 2
    for path in found:
        assert not (path / missing).exists()
        assert (path / kept).is_file()
        assert (path / "verify.json").is_file()


def test_a_secret_never_gets_into_a_log(outcomes: Results[str, Outcome]) -> None:
    """SEC-003: the value of every `*_secret_ref`, also when the agent says it."""
    found = outcomes["secret"]
    answer = (found.iterations[0] / "response.txt").read_text(encoding="utf-8")
    assert "I used *** to log in." in answer
    assert TOKEN not in found.done.text
    folders = [found.bench.root / ".harness" / name for name in ("runs", "audit")]
    logs = [path for folder in folders for path in folder.rglob("*") if path.is_file()]
    assert [path for path in logs if TOKEN.encode() in path.read_bytes()] == []


def test_the_tool_calls_are_kept_with_the_run(outcomes: Results[str, Outcome]) -> None:
    """The worktree goes one day; what the agent asked for stays, without a secret."""
    found = outcomes["tool call"]
    lines = (found.log / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    calls = [call for line in lines if (call := json.loads(line))["event"] == CALL["event"]]
    assert calls, lines
    assert {call["tool"] for call in calls} == {"verify"}
    assert all(call["arguments"] == {"note": "***"} for call in calls)


# --- what is refused before anything starts ------------------------------------------------------


@pytest.fixture
def idle(tmp_path: Path) -> Bench:
    """A project in which nothing ran yet."""
    return bench(tmp_path)


def assert_nothing_started(found: Bench, done: Ran) -> None:
    """Refused with a message: no agent, no worktree, no branch."""
    assert done.code in (1, 2), done.text
    assert "Traceback" not in done.text
    assert "No such command" not in done.text
    assert found.turns == []
    assert found.worktrees == []
    assert found.repo.git("branch", "--list", "agent/*").strip() == ""


def test_a_runner_can_get_the_prompt_as_a_file(idle: Bench) -> None:
    idle.runners(file={**fake_runner(idle.plan), "prompt_via": "file"})
    assert reason_of(idle.run("file").data) == "same_symptom"
    first, second = (turn["prompt"] for turn in idle.turns)
    assert f"Take {MIGRATION} on." in first
    assert "NEU-002" in second


def test_an_unknown_runner_is_a_usage_error(idle: Bench) -> None:
    done = idle.run("nobody")
    assert_nothing_started(idle, done)
    assert done.code == 2
    assert "nobody" in done.text


def test_an_unknown_migration_is_a_usage_error(idle: Bench) -> None:
    done = idle.harness("agent", "run", "RET-999", "--runner", "fake", "--json")
    assert_nothing_started(idle, done)
    assert done.code == 2
    assert "RET-999" in done.text


def test_a_provider_that_the_policy_does_not_allow_gets_no_prompt(idle: Bench) -> None:
    idle.runners(other=fake_runner(idle.plan, "somebody-else"))
    done = idle.run("other")
    assert_nothing_started(idle, done)
    assert "somebody-else" in done.text


def test_without_an_ai_usage_policy_no_agent_starts(idle: Bench) -> None:
    """Nobody allowed a provider then."""
    (idle.root / AI_USAGE).unlink()
    idle.repo.commit()
    done = idle.run()
    assert_nothing_started(idle, done)
    assert "ai_usage" in done.text


@pytest.mark.parametrize("where", ["environment", "settings file"])
@pytest.mark.parametrize("command", ["run", "batch"])
def test_build_mode_starts_no_run(idle: Bench, command: str, where: str) -> None:
    """Q-034: build mode unlocks the oracles, so a run would prove nothing."""
    if where == "settings file":
        idle.repo.write(SETTINGS, json.dumps({"env": BUILD_MODE}))
    env = BUILD_MODE if where == "environment" else None
    args = ("agent", command, MIGRATION, "--runner", "fake", "--json")
    done = idle.harness(*args, env=env)
    assert_nothing_started(idle, done)
    assert "build" in done.text


@pytest.mark.parametrize("variable", ["HARNESS_AGENT", "CLAUDE_CODE_CHILD_SESSION"])
@pytest.mark.parametrize("command", ["run", "batch"])
def test_an_agent_starts_no_agent(idle: Bench, command: str, variable: str) -> None:
    args = ("agent", command, MIGRATION, "--runner", "fake", "--json")
    done = idle.harness(*args, env=as_agent(variable))
    assert_nothing_started(idle, done)
    assert "Only a human" in done.text


# --- batch ---------------------------------------------------------------------------------------

SECOND = "RET-901"


def test_a_batch_runs_every_migration_and_keeps_the_order(tmp_path: Path) -> None:
    """The first one takes longer, and still stands first. One red run makes the batch red."""
    found = bench(tmp_path, [{**bad_mart(1), "sleep_if": [f"Take {MIGRATION} on", 3]}])
    folder = FOLDER.replace(MIGRATION, SECOND)
    shutil.copytree(found.root / FOLDER, found.root / folder)
    found.repo.edit(f"{folder}/migration.yaml", f"\nid: {MIGRATION}\n", f"\nid: {SECOND}\n")
    for record in (found.root / folder / "signoffs").glob("*.yaml"):  # they name their migration
        text = record.read_text(encoding="utf-8")
        record.write_text(text.replace(MIGRATION, SECOND), encoding="utf-8")
    found.repo.commit()
    args = ("agent", "batch", MIGRATION, SECOND, "--runner", "fake", "--jobs", "2", "--json")
    done = found.harness(*args)
    assert done.code == 1, done.text
    results = done.data["runs"]
    assert [item["migration"] for item in results] == [MIGRATION, SECOND]
    assert reason_of(results[0]) == "same_symptom"
    assert reason_of(results[1]) != "green"
    assert len(found.runs) == len(found.worktrees) == 2
    assert {turn["cwd"] for turn in found.turns} == {str(p.resolve()) for p in found.worktrees}
