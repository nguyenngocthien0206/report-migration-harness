"""Runs a command and ends only when nothing that it started is left.

    python -I keeper.py <command> [<argument> ...]

A process can leave its group and clean its environment, but on Linux it cannot leave its ancestor:
what loses its parent becomes a child of this process, which stops it. The file imports nothing of
the harness, because it runs in the folder of an agent.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType

SUBREAPER = 36  # PR_SET_CHILD_SUBREAPER of <linux/prctl.h>
GRACE = 5  # seconds that the command has to end after SIGTERM


class Stopped(Exception):
    """Somebody asked this process to stop."""


def _stop(_: int, __: FrameType | None) -> None:
    raise Stopped


def children() -> list[int]:
    """Return the processes whose parent is this one."""
    found = []
    for folder in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError, ValueError, IndexError):
            # The name in parentheses can hold spaces; state and parent come after it.
            fields = (folder / "stat").read_text("utf-8", "replace").rpartition(")")[2].split()
            if int(fields[1]) == os.getpid():
                found.append(int(folder.name))
    return found


def clear() -> None:
    """Stop every child, also those that arrive when their parent ends."""
    while found := children():
        for process in found:
            with contextlib.suppress(OSError):
                os.kill(process, signal.SIGKILL)
        for process in found:
            with contextlib.suppress(OSError):
                os.waitpid(process, 0)


def main(command: list[str]) -> int:
    """Run the command and return its exit code."""
    with contextlib.suppress(OSError, AttributeError):  # only Linux has it
        ctypes.CDLL(None, use_errno=True).prctl(SUBREAPER, 1, 0, 0, 0)
    signal.signal(signal.SIGTERM, _stop)
    code = 1
    try:
        process = subprocess.Popen(command)  # noqa: S603 - the runner of harness.yaml
        try:
            code = process.wait()
        except Stopped:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            end = time.monotonic() + GRACE
            with contextlib.suppress(OSError):
                process.terminate()
            while process.poll() is None and time.monotonic() < end:
                time.sleep(0.05)
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        clear()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
