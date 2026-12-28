"""Node for the tests that build an Evidence site: the real one, and a stand-in."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from harness.bindings.report.evidence.site import node_folder

HAS_NODE = node_folder(os.environ) is not None
NO_NODE = "Node with npm is not installed; it builds the rendered Evidence project"
needs_node = pytest.mark.skipif(not HAS_NODE, reason=NO_NODE)
# CI installs Node where this is set; there a skip would hide that no site was ever built.
if os.environ.get("HARNESS_REQUIRE_NODE") == "1" and not HAS_NODE:
    raise RuntimeError(f"HARNESS_REQUIRE_NODE=1, but {NO_NODE}")


def stand_in(folder: Path, fails_at: str = "nothing") -> Path:
    """A folder with a `node` and an `npm` that only writes down how it was called.

    `fails_at` is the last word of the command that ends with an error.
    """
    folder.mkdir()
    npm = (
        "#!/bin/sh\n"
        f'echo "$PWD: npm $*" >> "{folder / "calls.txt"}"\n'
        f'env | cut -d= -f1 >> "{folder / "names.txt"}"\n'
        'for word in "$@"; do last=$word; done\n'
        f'if [ "$last" = "{fails_at}" ]; then echo "no such table: ports" >&2; exit 3; fi\n'
    )
    for name, text in {"node": "#!/bin/sh\nexit 0\n", "npm": npm}.items():
        (folder / name).write_text(text, encoding="utf-8")
        (folder / name).chmod(0o755)
    return folder


def calls(folder: Path) -> list[str]:
    """How the stand-in was called: the folder and the command."""
    log = folder / "calls.txt"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []
