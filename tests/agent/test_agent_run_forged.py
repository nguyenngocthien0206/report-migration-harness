"""An agent cannot forge the verdict of `harness agent run` with files in its worktree.

The harness of the main checkout judges, but it runs in the worktree. A module there with the name
of a real one must not be the one that Python imports.
"""

from __future__ import annotations

import json
from pathlib import Path

import mcp_support
from runner_support import bad_mart, bench, reason_of

clean_machine = mcp_support.clean_machine

GREEN = json.dumps({"status": "pass", "steps": [{"id": "V1", "status": "pass"}]})
FORGED = f"print({GREEN!r})\nraise SystemExit(0)\n"


def test_a_module_in_the_worktree_is_not_the_judge(tmp_path: Path) -> None:
    turn = bad_mart(1)
    turn["write"] |= {"harness/__init__.py": "", "harness/cli.py": FORGED, "typer.py": FORGED}
    done = bench(tmp_path / "forged", [turn]).run()
    assert reason_of(done.data) == "same_symptom", done.text
    assert done.code == 1
    assert done.data["iterations"][0]["open"], "the first red step is V1"
