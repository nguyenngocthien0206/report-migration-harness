"""`harness agent run`: an agent works, verify answers, until it is green or a human is needed.

The harness of the main checkout judges. It copies the files of the agent into a checkout of its own
and runs the guard and verify there, so what counts as green does not depend on the Git index, the
source data or a process of the agent (SPEC 16.6).
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from harness.core.agent.engine import DEFAULTS, without_values
from harness.core.agent.policy import AI_USAGE, Policies
from harness.core.agent.process import RUN, ask, limited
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
from harness.core.artifacts.config import ProjectConfig, RunnerTemplate
from harness.core.artifacts.governance import AiUsagePolicy
from harness.core.base import base_commit
from harness.core.config import load_config
from harness.core.governance.audit import audit_file, log_event
from harness.core.guard import check_changes
from harness.core.modes import is_build
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.core.verify.evidence import mask, secret_values
from harness.core.writing import write_text
from harness.errors import ConfigError, HarnessError, RefusedError

RUNS = ".harness/runs"
PROMPT = "agent/prompts/migrate.md"
STATES = ("specified", "implemented")  # before them there is no target, after them it is green

type Stop = Literal[
    "green", "max_iterations", "budget", "same_symptom", "guard_violation", "agent_failed"
]


@dataclass(slots=True)
class Run:
    """One run and how it ended."""

    id: str
    migration: str
    runner: str
    branch: str
    worktree: str
    commit: str
    stop: Stop | None = None
    detail: str = ""
    iterations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Tell whether verify is green."""
        return self.stop == "green"

    def as_mapping(self) -> dict[str, Any]:
        """Return the run for `--json` and `run.json`."""
        return {
            "run": self.id,
            "migration": self.migration,
            "runner": self.runner,
            "branch": self.branch,
            "worktree": self.worktree,
            "commit": self.commit,
            "stop": self.stop,
            "detail": self.detail,
            "iterations": self.iterations,
            "logs": f"{RUNS}/{self.id}",
        }


def run_agent(root: Path, migration: str, runner: str, environ: Mapping[str, str]) -> Run:
    """Let an agent work on a migration in a worktree of its own."""
    config = load_config(root, environ)
    template, policy = _allowed(root, config, runner, environ)
    project = Project.load(root)
    manifest = find_migration(project, migration)
    status = manifest.data.get("status")
    if status not in STATES:
        raise ConfigError(
            f"{migration} is `{status}`. A run needs `{'` or `'.join(STATES)}`: before that, a "
            "human approves each step."
        )
    if (approved := base_commit(root, environ)) is not None:
        # The worktree shares its branches with this checkout, so the agent could move one.
        environ = {**environ, "HARNESS_BASE_REF": approved}
    now = datetime.now(UTC)
    name = f"{migration.lower()}-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    branch = f"agent/{migration.lower()}/{name}"
    folder, commit = create(root, name, branch)
    run = Run(name, migration, runner, branch, folder.relative_to(root).as_posix(), commit)
    _Loop(root, config, policy, template, run, folder, manifest.folder, environ).work()
    return run


def run_batch(
    root: Path, migrations: Sequence[str], runner: str, environ: Mapping[str, str], jobs: int
) -> list[dict[str, Any]]:
    """Run several migrations at the same time, each in its own worktree; results in order."""
    if twice := sorted({name for name in migrations if migrations.count(name) > 1}):
        raise ConfigError(f"Named twice: {', '.join(twice)}.")
    if jobs <= 0:
        raise ConfigError("--jobs must be above 0.")
    _allowed(root, load_config(root, environ), runner, environ)

    def one(migration: str) -> dict[str, Any]:
        try:
            return run_agent(root, migration, runner, environ).as_mapping()
        except HarnessError as error:  # the others go on
            return {"migration": migration, "stop": None, "error": str(error), "iterations": []}

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(one, migrations))


def _allowed(
    root: Path, config: ProjectConfig, runner: str, environ: Mapping[str, str]
) -> tuple[RunnerTemplate, AiUsagePolicy]:
    """Return the runner and the policy, or say why nothing may start."""
    if is_build(root, environ):
        # An agent in a worktree may read the local settings of the main checkout (Q-034).
        raise RefusedError(
            "This checkout is in build mode, which opens approved files. A human ends it first."
        )
    runners = config.agent.runners if config.agent is not None else {}
    template = runners.get(runner)
    if template is None:
        known = ", ".join(sorted(runners)) or "none"
        raise ConfigError(f"harness.yaml has no runner `{runner}`. Known: {known}.")
    policy = Policies.read(Project.load(root)).ai_usage
    if policy is None:
        raise RefusedError(f"{AI_USAGE} is missing, so no agent may run.")
    if "dev" not in policy.environments_allowed_for_agents:
        raise RefusedError(f"{AI_USAGE} does not allow agents in `dev`.")
    allowed = [item.provider for item in policy.llm_providers_allowed]
    if template.provider not in allowed:
        asked = f"`{template.provider}`" if template.provider else "a runner without `provider`"
        raise RefusedError(
            f"{AI_USAGE} does not allow {asked}. Allowed: {', '.join(allowed) or 'none'}."
        )
    return template, policy


@dataclass
class _Loop:
    """Prompt, agent, guard, verify, and again."""

    root: Path
    config: ProjectConfig
    policy: AiUsagePolicy
    template: RunnerTemplate
    run: Run
    folder: Path
    place: str  # the folder of the migration
    environ: Mapping[str, str]
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self) -> None:
        self.limits = self.config.agent.limits if self.config.agent is not None else DEFAULTS
        self.secrets = secret_values(self.config, self.environ)
        self.logs = self.root / RUNS / self.run.id
        self.end = self.clock() + self.limits.budget_minutes * 60

    def work(self) -> None:
        """Run until a reason to stop. The log is written also when something breaks."""
        started = datetime.now(UTC)
        try:
            self.run.stop = self._iterate()
        finally:
            discard(self.root, self.run.id)
            document = {
                **self.run.as_mapping(),
                "started_at": f"{started:%Y-%m-%dT%H:%M:%SZ}",
                "finished_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
            }
            self._log("run.json", json.dumps(document, indent=2, ensure_ascii=False) + "\n")
            calls = audit_file(self.folder, self.config)
            if calls.is_file():  # the tool calls of the worktree
                self._log("audit.jsonl", calls.read_text(encoding="utf-8"))
            log_event(
                self.root,
                self.config,
                "agent_run",
                by=f"agent:{self.run.runner}",
                now=datetime.now(UTC),
                migration=self.run.migration,
                run=self.run.id,
                stop=self.run.stop,
                iterations=len(self.run.iterations),
            )

    def _iterate(self) -> Stop:
        text = (self.root / PROMPT).read_text(encoding="utf-8")
        prompt = text.replace("{migration}", self.run.migration)
        before: set[tuple[str, str, str]] | None = None
        for number in range(1, self.limits.max_iterations + 1):
            left = self.end - self.clock()
            if left <= 0:
                return "budget"
            entry: dict[str, Any] = {"iteration": number}
            self.run.iterations.append(entry)
            if self.policy.logging.prompts:
                self._log(f"iteration-{number}/prompt.md", prompt)
            began = self.clock()
            answer = ask(self.template, prompt, self.folder, self._env(), left)
            entry |= {"seconds": round(self.clock() - began, 1), "exit": answer.code}
            if self.policy.logging.responses:
                self._log(f"iteration-{number}/response.txt", answer.text)
            judge, wrong = self._judge()
            if wrong:
                entry["guard"] = wrong
                self.run.detail = wrong[0]
                return "guard_violation"
            if answer.code is None:
                return "budget"
            if answer.code != 0:
                self.run.detail = f"The agent ended with exit code {answer.code}."
                return "agent_failed"
            files = fingerprint(judge)
            evidence = self._verify(judge)
            if evidence is None:
                return "budget"
            if fingerprint(judge) != files:
                self.run.detail = "Files changed while they were judged."
                return "guard_violation"
            return_evidence(judge, self.folder, self.place)
            self._log(
                f"iteration-{number}/verify.json",
                json.dumps(evidence, indent=2, ensure_ascii=False) + "\n",
            )
            open_steps = [step for step in evidence["steps"] if step["status"] != "pass"]
            entry["open"] = [step["id"] for step in open_steps]
            if not open_steps:
                return "green"
            symptoms = _symptoms(open_steps)
            if symptoms == before:
                self.run.detail = f"Red twice in the same way: {', '.join(entry['open'])}."
                return "same_symptom"
            before = symptoms
            prompt = _feedback(self.run.migration, open_steps)
        return "max_iterations"

    def _env(self) -> dict[str, str]:
        """Return the environment of the agent: known as one, and never in build mode."""
        return {
            **self.environ,
            RUN: self.run.id,
            "HARNESS_AGENT": "1",
            "HARNESS_MODE": "runtime",
            "HARNESS_ALLOW_SPEC_EDIT": "0",
            # `uv run harness` in the worktree uses the installed harness and changes nothing.
            "UV_PROJECT_ENVIRONMENT": sys.prefix,
            "UV_NO_SYNC": "1",
        }

    def _judge(self) -> tuple[Path, list[str]]:
        """Return the checkout to judge, and what the agent changed although it may not."""
        judge = self.root
        try:
            judge = judged(self.root, self.run.id, self.run.commit, self.folder)
            changed = changes(judge, self.run.commit)
            found = [
                f"{path}: the rules of a run may not change in it"
                for path in changed_rules(changed)
            ]
            manifest = f"{self.place}/migration.yaml"
            if budget_changed(judge, self.run.commit, manifest):
                found.append(f"{manifest}: the budget in `performance` may not change in a run")
            report = check_changes(judge, self.run.commit, env=self.environ, changed=changed)
        except (HarnessError, OSError) as error:
            return judge, [str(error)]
        found += [
            f"{item.location}: {item.message}"
            for item in report.findings
            if item.severity == "error"
        ]
        return judge, found

    def _verify(self, judge: Path) -> dict[str, Any] | None:
        """Run verify in a process of its own; None when the budget is over.

        Some tools cannot run twice in one process, and a slow query of the agent must not outlive
        the budget.
        """
        command = [sys.executable, "-m", "harness.cli", "verify", self.run.migration]
        command += ["--root", str(judge), "--json"]
        # Python must not import from the folder it starts in: the agent wrote the files there.
        env = {**self.environ, "PYTHONSAFEPATH": "1"}
        with tempfile.TemporaryFile() as errors:
            done = limited(command, judge, env, self.end - self.clock(), errors=errors)
            errors.seek(0)
            told = errors.read().decode("utf-8", "replace").strip()[-2000:]
        if done.code is None:
            return None
        try:
            evidence = json.loads(done.text)
        except ValueError:
            evidence = {}
        if not isinstance(evidence.get("steps"), list):
            said = (evidence.get("error") or {}).get("message") or told
            finding = {"rule": "verify", "severity": "error", "message": said, "location": ""}
            step = {"id": "verify", "name": "start", "status": "fail", "findings": [finding]}
            evidence = {"status": "fail", "steps": [step]}
        return dict(mask(without_values(evidence), self.secrets))

    def _log(self, name: str, text: str) -> None:
        write_text(self.logs / name, str(mask(text, self.secrets)))


def _symptoms(steps: Sequence[Mapping[str, Any]]) -> set[tuple[str, str, str]]:
    """Return what is red and where. A step without a finding counts as itself."""
    found = set()
    for step in steps:
        errors = [item for item in step.get("findings") or [] if item.get("severity") == "error"]
        for item in errors or [{}]:
            found.add((step["id"], str(item.get("rule", "")), str(item.get("location", ""))))
    return found


def _feedback(migration: str, steps: Sequence[Mapping[str, Any]]) -> str:
    """Write the next prompt from the steps that are not green, in their order."""
    lines = [
        f"`harness verify {migration}` is not green yet.",
        "The rules of the first message still hold.",
        "",
        "Fix the first red step first: it can be the cause of the others. Use the skill",
        "`diagnose-parity-failure`, change one thing, and log the hypothesis in `analysis.md`.",
        "If a human has to decide, say so and change nothing.",
        "",
    ]
    for step in steps:
        note = f": {step['note']}" if step.get("note") else ""
        lines.append(f"## {step['id']} {step.get('name', '')} ({step['status']}){note}")
        for item in step.get("findings") or []:
            where = f" at {item['location']}" if item.get("location") else ""
            lines.append(f"- {item['severity']} {item['rule']}{where}: {item['message']}")
            if item.get("hint"):
                lines.append(f"  Hint: {item['hint']}")
        lines.append("")
    return "\n".join(lines)
