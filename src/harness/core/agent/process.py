"""Starts the command of an agent, gives it the prompt and stops it when its time is over."""

from __future__ import annotations

import contextlib
import os
import shlex
import signal
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from harness.core.artifacts.config import RunnerTemplate
from harness.errors import ConfigError, InfrastructureError

PROMPT = ".harness/prompt.md"  # for `prompt_via: file`; Git ignores the folder


@dataclass(frozen=True, slots=True)
class Answer:
    """What the command printed. `code` is None when it was stopped."""

    code: int | None
    text: str


def ask(
    template: RunnerTemplate, prompt: str, folder: Path, env: Mapping[str, str], seconds: float
) -> Answer:
    """Run the command once in a folder. It and what it started are stopped after `seconds`."""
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
    try:
        process = subprocess.Popen(  # noqa: S603 - the command stands in harness.yaml
            command,
            cwd=folder,
            env=dict(env),
            stdin=subprocess.PIPE if given is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,  # a group of its own, so that its children stop with it
        )
    except OSError as error:
        raise InfrastructureError(f"The agent `{command[0]}` does not start: {error}") from error
    try:
        text, _ = process.communicate(given, timeout=max(seconds, 0.1))
        return Answer(process.returncode, text)
    except subprocess.TimeoutExpired:
        _stop(process, signal.SIGTERM)
        try:
            text, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            _stop(process, signal.SIGKILL)
            text, _ = process.communicate()
        return Answer(None, text)


def _command(template: RunnerTemplate) -> list[str]:
    try:
        command = shlex.split(template.cmd)
    except ValueError as error:
        raise ConfigError(f"The command of the runner cannot be read: {error}.") from error
    if not command:
        raise ConfigError("The command of the runner is empty.")
    return command


def _stop(process: subprocess.Popen[str], how: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, how)
