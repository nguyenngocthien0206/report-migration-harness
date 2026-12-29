"""Projects and plans for the tests of `harness agent prepare|run|batch` (SPEC 16.6).

The project is the example project at `specified` with the old database, in a Git repository of its
own. V1 stops at the first function that is not canonical, so a verify of a wrong mart takes two
seconds, and its finding stands at the line of the function: a turn that moves the line gives
another symptom, and a turn that changes nothing gives the same one.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp_support import EXAMPLES, LEGACY_DB, MIGRATION, _legacy, yaml_edit

from git_repo import EVAL_ANSWER, EXTRA, MART_SQL, GitRepo, clean_env, put_at_state
from harness.core.loading import parse_yaml

REASONS = frozenset(
    {"green", "max_iterations", "budget", "same_symptom", "guard_violation", "agent_failed"}
)
FAKE = Path(__file__).with_name("fake_agent.py")
PROVIDER = "example-provider"  # the one that the policy of the example project allows
SETTINGS = ".claude/settings.local.json"
DROP = ".local/drops/adspend/2026-02-01.csv"
# Files of a repository that give the answer away or are no part of the work. Each holds a canary.
LEFT_OUT = (
    EVAL_ANSWER,
    "evals/reference/RET-001/mart.sql",
    "tests/golden/answer.sql",
    "demo/estate/answer.py",
    "docs/examples/mart.sql",
    "docs/problems/agent-runtime.md",
    "PROGRESS.md",
)
CANARY = "kanari_answer"
BAD = "isnull(count(*), 0)"  # `isnull` is no canonical function: NEU-002 in V1

type Turn = dict[str, Any]


def bad_mart(line: int) -> Turn:
    """A turn that leaves the same mistake at another line."""
    good = (EXAMPLES / MART_SQL).read_text(encoding="utf-8")
    assert good.count("count(*)") == 1
    return {"write": {MART_SQL: "-- a try\n" * line + good.replace("count(*)", BAD)}}


def squeezed(text: str) -> str:
    """Without white space and SQL comments, so that another layout hides nothing."""
    return re.sub(r"\s+", "", re.sub(r"--[^\n]*", "", text))


@dataclass(frozen=True, slots=True)
class Ran:
    """A finished command."""

    code: int
    out: str
    err: str

    @property
    def text(self) -> str:
        """Everything that a person can read."""
        return f"{self.out}\n{self.err}"

    @property
    def data(self) -> dict[str, Any]:
        """What `--json` printed, and nothing else on stdout."""
        assert "Traceback" not in self.text, self.text
        found = json.loads(self.out)
        assert isinstance(found, dict), self.out
        return found


def reason_of(data: Mapping[str, Any]) -> str:
    """Why a run stopped: one of the reasons of the interface."""
    assert data["stop"] in REASONS, data
    return str(data["stop"])


def git_config(folder: Path, *lines: str) -> dict[str, str]:
    """The Git settings of a person who commits: `prepare` makes a commit in a new repository."""
    path = folder / "gitconfig"
    text = "[user]\n\tname = Test\n\temail = test@example.com\n"
    path.write_text(text + "".join(f"{line}\n" for line in lines), encoding="utf-8")
    return {"GIT_CONFIG_GLOBAL": str(path)}


def fake_runner(plan: Path, provider: str = PROVIDER) -> dict[str, str]:
    """The entry of `agent.runners` that starts the fake agent."""
    command = shlex.join([sys.executable, str(FAKE), str(plan)])
    return {"cmd": command, "prompt_via": "stdin", "provider": provider}


def write_plan(folder: Path, turns: Sequence[Turn]) -> None:
    """What the agent does, turn by turn."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.json").write_text(json.dumps(list(turns)), encoding="utf-8")


def turns_of(plan: Path) -> list[dict[str, Any]]:
    """What the agent saw, turn by turn."""
    files = sorted(plan.glob("turn-*.json"), key=lambda path: int(path.name.split("-")[1]))
    return [json.loads(path.read_text(encoding="utf-8")) for path in files]


def folders_in(folder: Path) -> list[Path]:
    """The folders of a folder that may not exist."""
    return sorted(path for path in folder.glob("*") if path.is_dir())


@dataclass
class Bench:
    """A project, and the plan folder of its fake agent."""

    repo: GitRepo
    plan: Path
    env: dict[str, str] = field(default_factory=dict)

    @property
    def root(self) -> Path:
        """The main checkout."""
        return self.repo.root

    def runners(self, **more: Mapping[str, str]) -> None:
        """Write the runner `fake`, and others, to `harness.yaml`, and commit it."""

        def change(data: Any) -> None:
            data["agent"]["runners"] = {"fake": fake_runner(self.plan), **more}

        yaml_edit(self.root / "harness.yaml", change)
        self.repo.commit()

    @property
    def turns(self) -> list[dict[str, Any]]:
        """What the agent saw, turn by turn."""
        return turns_of(self.plan)

    def harness(self, *args: str, env: Mapping[str, str] | None = None, wait: int = 300) -> Ran:
        """Run a command as a human in a terminal: without the settings of this machine."""
        full = {k: v for k, v in clean_env().items() if not k.startswith("CLAUDE")}
        full = {k: v for k, v in full.items() if not k.endswith(("_URL", "_TOKEN"))}
        full |= {"COLUMNS": "240", "NO_COLOR": "1", **self.env, **(env or {})}
        done = subprocess.run(
            [str(Path(sys.executable).parent / "harness"), *args, "--root", str(self.root)],
            cwd=self.root,
            env=full,
            capture_output=True,
            text=True,
            timeout=wait,
            check=False,
        )
        return Ran(done.returncode, done.stdout, done.stderr)

    def run(self, runner: str = "fake", **options: Any) -> Ran:
        """`harness agent run RET-001`."""
        return self.harness("agent", "run", MIGRATION, "--runner", runner, "--json", **options)

    @property
    def runs(self) -> list[Path]:
        """The log folder of every run."""
        return folders_in(self.root / ".harness" / "runs")

    @property
    def worktrees(self) -> list[Path]:
        """The working copy of every run."""
        return folders_in(self.root / ".harness" / "worktrees")


def bench(target: Path, turns: Sequence[Turn] = (), *, state: str = "specified") -> Bench:
    """A committed project whose runner `fake` does these turns."""
    target.mkdir(parents=True, exist_ok=True)
    root = Path(shutil.copytree(EXAMPLES, target / "project"))
    put_at_state(root, state)
    repo = GitRepo(root)
    for file, content in EXTRA.items():
        repo.write(file, "")
        (root / file).write_bytes(content)
    for file in LEFT_OUT:
        repo.write(file, f"-- {CANARY}\n")
    repo.write("docs/en/agent-guide.md", "# Agent guide\n")
    repo.write(".gitignore", ".harness/\n.local/\nbuild/\n.claude/settings.local.json\n.env\n")
    repo.write("agent/prompts/migrate.md", "# Migrate\n\nTake {migration} on.\n")
    repo.write(DROP, "day\n")
    _legacy(root / LEGACY_DB)
    repo.git("init", "-q", "-b", "main", "--template=")
    repo.commit()
    found = Bench(repo, target / "plan", git_config(target))
    write_plan(found.plan, turns or [bad_mart(1)])
    found.runners()
    return found


# --- looking into a copy -------------------------------------------------------------------------


def git_blobs(root: Path) -> list[bytes]:
    """The content of every blob in the repository, reachable or not."""

    def cat(*args: str, stdin: bytes = b"") -> bytes:
        command = ["git", "cat-file", *args]
        done = subprocess.run(
            command, cwd=root, env=clean_env(), input=stdin, capture_output=True, check=True
        )
        return done.stdout

    listed = cat("--batch-all-objects", "--batch-check=%(objectname) %(objecttype)")
    names = [line.split()[0] for line in listed.splitlines() if line.endswith(b" blob")]
    data = cat("--batch", stdin=b"\n".join(names) + b"\n")
    found, position = [], 0
    while position < len(data):
        end = data.index(b"\n", position)
        size = int(data[position:end].split()[2])
        found.append(data[end + 1 : end + 1 + size])
        position = end + 1 + size + 1
    assert len(found) == len(names)
    return found


def places_of(root: Path, words: Sequence[str]) -> list[str]:
    """Files and Git objects that hold one of the texts, whatever their layout."""
    texts = {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    texts |= {f"Git object {number}": data for number, data in enumerate(git_blobs(root), 1)}
    wanted = [squeezed(word) for word in words]
    assert all(wanted)

    def holds(data: bytes) -> bool:
        text = data.decode("utf-8", errors="replace")
        # A comment is no hiding place either: a canary may stand in one.
        both = re.sub(r"\s+", "", text) + squeezed(text)
        return any(word in both for word in wanted)

    return [name for name, data in texts.items() if holds(data)]


def manifest_in(root: Path) -> dict[str, Any]:
    """The manifest of RET-001 in a project."""
    (path,) = root.glob("migrations/RET-001-*/migration.yaml")
    data: dict[str, Any] = parse_yaml(path.read_text(encoding="utf-8")).data
    return data


def is_running(pid: int) -> bool:
    """Tell whether a process is still there and at work."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    return text.rpartition(")")[2].split()[0] != "Z"


def as_agent(variable: str) -> dict[str, str]:
    """The environment of a command that an agent runs."""
    return {variable: "1"}


BUILD_MODE = {"HARNESS_MODE": "build"}
