"""Builds the site with Node and reads the numbers that its pages hold.

`evidence build:strict` ends with exit code 0 even when a query fails, so the result of every query
is read back. The build reaches the network: npm for the packages of the lock file, and
`extensions.duckdb.org` for the Parquet extension of the DuckDB that Evidence runs.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from harness.bindings.report.evidence.readback import QUERY, read_all
from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import ExecResult, Finding, ReportOutput

NODE = "HARNESS_NODE"  # the folder that holds `node` and `npm`, when they are not on the PATH
STEPS = (
    ("npm", "ci", "--ignore-scripts"),
    ("npm", "run", "sources"),
    ("npm", "run", "build"),
)
# What the build may see. No secret of the harness goes to npm.
PASSED_ON = ("HOME", "TMPDIR", "LANG", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "npm_config_cache")
MINUTES = 10


def node_folder(environ: Mapping[str, str]) -> str | None:
    """Return the folder of Node with npm, or None. The Windows npm that WSL shows has no Node."""
    if given := environ.get(NODE):
        return given if (Path(given) / "node").is_file() else None
    node = shutil.which("node", path=environ.get("PATH"))
    return str(Path(node).parent) if node and (Path(node).parent / "npm").exists() else None


def build_site(out: Path) -> ExecResult:
    """Install the locked packages without their scripts, and build."""
    folder = node_folder(os.environ)
    if folder is None:
        raise InfrastructureError(
            f"Node is not installed. Install Node 22, or name its folder in {NODE}."
        )
    environment = {name: os.environ[name] for name in PASSED_ON if name in os.environ}
    environment["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
    for step in STEPS:
        command = [str(Path(folder) / step[0]), *step[1:]]
        try:
            done = subprocess.run(  # noqa: S603 - fixed commands
                command,
                cwd=out,
                env=environment,
                capture_output=True,
                text=True,
                timeout=MINUTES * 60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InfrastructureError(f"`{' '.join(step)}` did not finish: {error}") from error
        if done.returncode != 0:
            tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
            message = f"`{' '.join(step)}` failed: {tail}"
            return ExecResult(False, (Finding("report/evidence", "error", message),))
    return ExecResult(True)


def read_site(out: Path) -> Sequence[ReportOutput]:
    """Read the pages with the rows that the build saved for each query."""
    api = out / "build" / "api"
    if not api.is_dir():
        raise CheckFailedError(f"{out.name}: the site is not built.")

    def run(page: Path, name: str, sql: str) -> list[dict[str, Any]]:
        route = f"/{page.parent.name}/{page.stem}"
        folder = api / hashlib.md5(route.encode(), usedforsecurity=False).hexdigest()
        saved: dict[str, str] = {}
        for file in sorted(folder.glob("*/all-queries.json")):
            saved |= json.loads(file.read_text("utf-8"))
        # Evidence runs queries with the same text once, and saves the result under one name only.
        written = dict(QUERY.findall(page.read_text("utf-8")))
        same = [name, *(other for other, text in written.items() if text == written[name])]
        found = next((saved[f"{key}_data"] for key in same if f"{key}_data" in saved), None)
        rows = api / "prerendered_queries" / f"{found}.arrow"
        if not rows.is_file():
            raise CheckFailedError(f"{route}: the build has no result of `{name}`.")
        return _arrow(rows)

    return read_all(out, {}, run)


def _arrow(path: Path) -> list[dict[str, Any]]:
    try:
        import pyarrow as pa
    except ImportError as error:
        raise ConfigError("Reading a built site needs the extra `evidence` (pyarrow).") from error
    with pa.ipc.open_stream(path.read_bytes()) as stream:
        rows: list[dict[str, Any]] = stream.read_all().to_pylist()
    return rows
