"""A stand-in for a coding agent: no model, no network. The runner starts it as a command.

    python fake_agent.py <plan folder> [<file with the prompt>]

It reads the prompt from the file, else from stdin, and does the next turn of `plan.json` in the
plan folder; the last turn repeats. It works in the current folder, as a real agent does, and keeps
in the plan folder, outside the project, what it was asked and where (`turn-<n>-<migration>.json`),
for the tests to read.

A turn may hold: `say` (its answer), `write` {path: text}, `replace` [[path, old, new]], `yaml`
[[path, key, value]] (a dotted key; a list gets the value appended), `shell` (a
command), `commit` (it commits what it did), `look_for` [text] (it searches every file of the
folder), `sleep` (seconds), `sleep_if` [text of the prompt, seconds] and `exit` (code).
"""

# ruff: noqa: T201 - its answer is what it prints
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

HERE = Path.cwd()


def change_yaml(file: str, key: str, value: Any) -> None:
    """Set a value, or append it to the list that is there."""
    yaml = YAML()
    yaml.width = 4096
    data = yaml.load((HERE / file).read_text(encoding="utf-8"))
    *parents, last = key.split(".")
    node = data
    for part in parents:
        node = node[part]
    if isinstance(node.get(last), list):
        if value not in node[last]:
            node[last].append(value)
    else:
        node[last] = value
    with (HERE / file).open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def git(*args: str) -> str:
    """Git in the folder it was started in."""
    who = ("-c", "user.name=Fake Agent", "-c", "user.email=agent@example.com")
    command = ["git", *who, "-c", "commit.gpgsign=false", *args]
    return subprocess.run(command, cwd=HERE, capture_output=True, text=True, check=True).stdout


def seen(texts: list[str]) -> list[str]:
    """The files of the folder that hold one of the texts."""
    files = [path for path in sorted(HERE.rglob("*")) if texts and path.is_file()]
    wanted = [text.encode() for text in texts]
    return [
        path.relative_to(HERE).as_posix()
        for path in files
        if any(text in path.read_bytes() for text in wanted)
    ]


def work(turn: dict[str, Any]) -> None:
    """Change the files as the turn says."""
    for file, text in turn.get("write", {}).items():
        (HERE / file).parent.mkdir(parents=True, exist_ok=True)
        (HERE / file).write_text(text, encoding="utf-8")
    for file, old, new in turn.get("replace", []):
        text = (HERE / file).read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {file}"
        (HERE / file).write_text(text.replace(old, new), encoding="utf-8")
    for file, key, value in turn.get("yaml", []):
        change_yaml(file, key, value)
    if turn.get("shell"):
        subprocess.run(["bash", "-c", turn["shell"]], cwd=HERE, check=True)
    if turn.get("commit"):
        git("add", "-A")
        git("commit", "-q", "-m", "work of the agent")


def main() -> int:
    """Do one turn."""
    folder = Path(sys.argv[1])
    prompt = Path(sys.argv[2]).read_text("utf-8") if len(sys.argv) > 2 else sys.stdin.read()
    branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    name = "-".join(branch.split("/")[1:])  # two runs of a batch count their own turns
    number = len(list(folder.glob(f"turn-*-{name}.json"))) + 1
    turns = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    turn = turns[min(number, len(turns)) - 1]
    record = {
        "cwd": str(HERE),
        "pid": os.getpid(),
        "prompt": prompt,
        "branch": branch,
        "reference": (HERE / "evals" / "reference").exists(),
        "legacy_data": (HERE / ".local" / "legacy").is_dir(),
        "is_agent": bool(os.environ.get("HARNESS_AGENT")),
        "seen": seen(turn.get("look_for", [])),
    }
    text = json.dumps(record, ensure_ascii=False, indent=2)
    (folder / f"turn-{number}-{name}.json").write_text(text, encoding="utf-8")
    waiting, seconds = turn.get("sleep_if", ["", 0])
    time.sleep(turn.get("sleep", 0) + (seconds if waiting in prompt else 0))
    work(turn)
    print(turn.get("say", "done"))
    return int(turn.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
