"""`harness oracle run`: what does the legacy return for each case? (SPEC 6.6, 11.1)"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.config import load_config
from harness.core.connect import check_connection, database_address, open_database, open_server
from harness.core.legacy_oracle import OracleResult, csv_text, run_oracle
from harness.core.legacy_oracle.context import MODES, load_context
from harness.core.project import Project, find_root
from harness.core.protection import (
    AGENT_READ_ONLY,
    APPROVED_ON_BASE,
    HARNESS_ONLY,
    ORACLE_FOLDERS,
    OWNER_ONLY,
    matching,
)
from harness.core.writing import write_text
from harness.errors import ConfigError
from harness.interfaces import Connector

oracle_app = typer.Typer(no_args_is_help=True, help="Run the legacy oracle of a migration.")
DEFAULT_OUT = "build/oracle"
SNAPSHOT_FILE = "workbook_snapshot"


@oracle_app.command("run")
@handles_errors
def run(
    migration: Annotated[str, typer.Argument(help="The migration id, such as RET-001.")],
    case: Annotated[
        str | None, typer.Option(help="One case of `parity.cases`. Default: every case.")
    ] = None,
    mode: Annotated[
        str | None,
        typer.Option(help=f"One of {', '.join(MODES)}. Default: `legacy.oracle.mode`."),
    ] = None,
    connection: Annotated[
        str | None,
        typer.Option(help="A database connection of harness.yaml. Default: `legacy.system`."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option(help=f"Folder of the answers. Default: {DEFAULT_OUT}/<ID>.")
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Write `<case>.csv` with the legacy answer of every case. Nothing else changes."""
    folder = find_root(root or Path.cwd())
    project = Project.load(folder)
    context = load_context(project, migration, os.environ)
    chosen = mode or (context.oracle.mode if context.oracle else None)
    if chosen is not None and chosen not in MODES:
        raise ConfigError(f"`{chosen}` is no oracle mode. Known: {', '.join(MODES)}.")
    if case is not None:
        names: list[str | None] = [case]
    elif chosen == "workbook_snapshot":
        names = [None]
    else:
        names = [item.name for item in context.cases]
        if not names:
            raise ConfigError(f"{context.label} has no `parity.cases`.")
    target = out if out is not None else Path(DEFAULT_OUT) / context.label
    place = target if target.is_absolute() else folder / target
    _check_out(place, folder)
    connector = _connector(folder, connection, chosen) if connection else None
    written = []
    try:
        for name in names:
            result = run_oracle(project, context.label, name, mode=mode, connector=connector)
            written.append(_write(result, place, folder))
    finally:
        if connector is not None:
            connector.close()
    used = written[0]["mode"] if written else chosen
    cases = [{key: value for key, value in item.items() if key != "mode"} for item in written]
    if json_output:
        print_json(
            {"id": context.label, "mode": used, "out": _shown(place, folder), "cases": cases}
        )
        return
    for item in cases:
        typer.echo(f"{item['file']}: {item['rows']} rows ({used}).")


def _check_out(place: Path, root: Path) -> None:
    """Refuse a folder of protected files: an answer must not pass for an oracle or evidence."""
    try:
        inside = place.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return  # outside the project
    if inside == "build" or inside.startswith("build/"):
        return
    rules = {**APPROVED_ON_BASE, **OWNER_ONLY, **AGENT_READ_ONLY, **HARNESS_ONLY, **ORACLE_FOLDERS}
    why = matching(f"{inside}/answer.csv", rules)
    if why is not None:
        raise ConfigError(f"`--out {inside}` is a protected folder: {why} Use a folder in build/.")


def _connector(root: Path, name: str, mode: str | None) -> Connector:
    """Open a named connection: the server in mode `live`, its demo copy in mode `emulated`."""
    config = load_config(root, os.environ)
    if mode == "live":
        return open_server(config, name, os.environ)
    if mode == "emulated":
        found = check_connection(config, name)
        url = database_address(root, found.url_secret_ref, found.default_url, {})
        engine: Connector = open_database(name, url, found.dialect)
        return engine
    raise ConfigError("`--connection` is for the modes `live` and `emulated`.")


def _write(result: OracleResult, place: Path, root: Path) -> dict[str, Any]:
    text = csv_text(result)
    path = place / f"{result.case or SNAPSHOT_FILE}.csv"
    write_text(path, text)
    return {
        "name": result.case or SNAPSHOT_FILE,
        "mode": result.mode,
        "file": _shown(path, root),
        "rows": len(result.rows),
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "as_of": result.as_of.isoformat() if result.as_of else None,
        "gating": result.gating,
    }


def _shown(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)
