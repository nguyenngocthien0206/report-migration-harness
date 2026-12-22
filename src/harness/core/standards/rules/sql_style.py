"""SQL-001: canonical SQL is formatted by sqlfluff with `standards/sql/.sqlfluff` (SPEC 14).

sqlfluff is a tool, so core runs its CLI as a subprocess and never imports it (NEU-003).
Flags, JSON shape and exit codes: docs/REFERENCES.md (sqlfluff 4.6.1).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.standards.registry import Context, Hit, rule
from harness.errors import InfrastructureError

INSTALL = "Install it with `uv sync --extra sqlfluff` (or `--extra dev-all`)."
TIMEOUT = 300


@rule("SQL-001")
def formatted(context: Context, item: Rule) -> Iterator[Hit]:
    """Lint every canonical SQL file of the project with the org configuration."""
    files = sorted(sql.path for sql in context.project.of("canonical_sql"))
    if not files:
        return
    config = str(item.params.get("config", "standards/sql/.sqlfluff"))
    dialect = str(item.params.get("dialect", "ansi"))
    if not (context.root / config).is_file():
        for path in files:
            yield Hit(
                path,
                {"code": "config", "description": f"{config} is missing"},
                hint=f"Add {config} (example in docs/examples/README.md).",
            )
        return
    executable = shutil.which("sqlfluff")
    if executable is None:
        raise InfrastructureError(f"SQL-001 needs sqlfluff, which is not installed. {INSTALL}")
    command = [
        executable, "lint", *files,
        "--dialect", dialect,
        "--config", config,
        "--ignore-local-config",
        "--format", "json",
        "--nofail",
    ]  # fmt: skip
    try:
        done = subprocess.run(  # noqa: S603 - fixed executable, file names of the project
            command,
            cwd=context.root,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise InfrastructureError(f"sqlfluff could not run: {error}") from error
    if done.returncode not in (0, 1):
        raise InfrastructureError(f"sqlfluff failed ({done.returncode}): {done.stderr.strip()}")
    yield from _hits(done.stdout)


def _hits(output: str) -> Iterator[Hit]:
    try:
        reports: Any = json.loads(output)
    except json.JSONDecodeError as error:
        raise InfrastructureError(f"sqlfluff printed no JSON: {output[:200]}") from error
    for report in reports if isinstance(reports, list) else []:
        path = str(report.get("filepath", "")).replace("\\", "/").removeprefix("./")
        for violation in report.get("violations") or []:
            line = violation.get("start_line_no")
            location = f"{path}:{line}" if isinstance(line, int) and line > 0 else path
            values = {"code": violation.get("code"), "description": violation.get("description")}
            yield Hit(location, values, severity="warning" if violation.get("warning") else None)
