"""Starts the command of an agent, gives it the prompt, and leaves nothing of it running."""

from __future__ import annotations

import contextlib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from harness.core.agent import keeper
from harness.core.artifacts.config import RunnerTemplate
from harness.errors import ConfigError, InfrastructureError

PROMPT = ".harness/prompt.md"  # for `prompt_via: file`; Git ignores the folder
RUN = "HARNESS_AGENT_RUN"  # every process that the agent starts inherits this variable
GRACE = 10  # seconds between asking to stop and stopping


@dataclass(frozen=True, slots=True)
class Answer:
    """What a command printed. `code` is None when it was stopped."""

    code: int | None
    text: str


def ask(
    template: RunnerTemplate, prompt: str, folder: Path, env: Mapping[str, str], seconds: float
) -> Answer:
    """Run the command of an agent once, and stop what it leaves running.

    `keeper` finds every process that comes from the command. That needs Linux. An agent that
    stops the keeper itself ends with an error, and processes with its variable are stopped here.
    """
    command = _command(template)
    given = None
    if template.prompt_via == "stdin":
        given = prompt
    elif template.prompt_via == "argument":
        command.append(prompt)
    else:
        path = folder / PROMPT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prompt, encoding="utf-8")
        command.append(str(path))
    if (
        shutil.which(command[0], path=env.get("PATH")) is None
        and not (folder / command[0]).exists()
    ):
        raise InfrastructureError(f"`{command[0]}` does not start: there is no such command.")
    kept = [sys.executable, "-I", keeper.__file__, *command]
    try:
        return limited(kept, folder, env, seconds, given)
    finally:
        if marker := env.get(RUN):
            _stop_marked(marker)


def limited(
    command: Sequence[str],
    folder: Path,
    env: Mapping[str, str],
    seconds: float,
    given: str | None = None,
    *,
    errors: IO[bytes] | None = None,
) -> Answer:
    """Run a command in a process group of its own, and stop the group after `seconds`.

    The output goes to a file, so a child that keeps it open does not keep us waiting.
    """
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as prompt:
        prompt.write((given or "").encode())
        prompt.seek(0)
        try:
            process = subprocess.Popen(  # noqa: S603 - from harness.yaml, or a fixed command
                list(command),
                cwd=folder,
                env=dict(env),
                stdin=prompt,
                stdout=output,
                stderr=errors or subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as error:
            raise InfrastructureError(f"`{command[0]}` does not start: {error}") from error
        code: int | None
        try:
            code = process.wait(timeout=max(seconds, 0.1))
        except subprocess.TimeoutExpired:
            code = None
            _signal_group(process.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=GRACE)
        finally:
            _signal_group(process.pid, signal.SIGKILL)  # also children it left behind
            process.wait()
        output.seek(0)
        return Answer(code, output.read().decode("utf-8", "replace"))


def _command(template: RunnerTemplate) -> list[str]:
    try:
        command = shlex.split(template.cmd)
    except ValueError as error:
        raise ConfigError(f"The command of the runner cannot be read: {error}.") from error
    if not command:
        raise ConfigError("The command of the runner is empty.")
    return command


def _signal_group(group: int, how: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, how)


def _stop_marked(marker: str) -> None:
    """Stop processes that left the group of the agent, such as a daemon.

    They are known by the variable that they inherited. Only Linux tells it (`/proc`).
    """
    deadline = time.monotonic() + GRACE
    while found := list(_marked(marker)):
        for process in found:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(process, signal.SIGKILL)
        if time.monotonic() > deadline:
            raise InfrastructureError(f"Processes of the agent do not stop: {found}.")
        time.sleep(0.05)


def _marked(marker: str) -> Iterator[int]:
    wanted = f"{RUN}={marker}".encode()
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            if wanted in (folder / "environ").read_bytes().split(b"\0"):
                yield int(folder.name)
        except OSError:
            continue  # it ended, or belongs to somebody else
