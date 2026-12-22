"""`harness packs list|lock` (SPEC 15.1)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer
from pydantic import ValidationError

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.artifacts.knowledge import PackProvides
from harness.core.packs.lock import LOCK, compute, locked, stale, up_to_date, write_lock
from harness.core.packs.resolve import pack_file
from harness.core.project import Project, find_root
from harness.errors import CheckFailedError

packs_app = typer.Typer(no_args_is_help=True, help="List and lock the packs of the project.")


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


@packs_app.command("lock")
@handles_errors
def lock_packs(
    check: Annotated[
        bool, typer.Option("--check", help="Write nothing; exit 1 when packs.lock is out of date.")
    ] = False,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Resolve the packs of harness.yaml and write packs.lock with their versions and hashes."""
    folder = _folder(root)
    lock = compute(folder, os.environ)
    data: dict[str, Any] = {"lock": LOCK, "packs": lock.entries()}
    if check:
        current = up_to_date(folder, lock)
        names = stale(folder, lock)
        missing = not (folder / LOCK).is_file()
        data.update(stale=names, missing=missing, changed=not current)
        if json_output:
            # One JSON document: `changed`, `stale` and `missing` already say what failed.
            print_json(data)
            if not current:
                raise typer.Exit(CheckFailedError.exit_code)
        elif current:
            typer.echo(f"{LOCK} is up to date.")
        if not current:
            what = "is missing" if missing else f"is out of date: {', '.join(names) or 'format'}"
            raise CheckFailedError(f"{LOCK} {what}. Run `harness packs lock`.")
        return
    data["changed"] = write_lock(folder, lock)
    if json_output:
        print_json(data)
        return
    for entry in lock.entries():
        typer.echo(f"{entry['name']} {entry['version']} {entry['sha256'][:12]}")
    typer.echo(f"{LOCK} {'written' if data['changed'] else 'unchanged'}.")


@packs_app.command("list")
@handles_errors
def list_packs(root: RootOption = None, json_output: JsonOption = False) -> None:
    """Show the packs the project uses, their status and whether packs.lock has them."""
    folder = _folder(root)
    lock = compute(folder, os.environ)
    project = Project.load(folder)
    marks = locked(folder, lock.packs, lock.digests)
    rows = []
    for pack in lock.packs:
        data = pack_file(project, pack.name).data
        try:
            provides = PackProvides.model_validate(data.get("provides") or {}).model_dump()
        except ValidationError:
            provides = {}
        counts = {
            key: value if isinstance(value, int) else len(value)
            for key, value in sorted(provides.items())
        }
        rows.append(
            {
                "name": pack.name,
                "version": pack.version,
                "status": pack.status,
                "pinned": pack.pinned,
                "required_by": list(pack.required_by),
                "locked": marks[pack.name],
                "provides": counts,
            }
        )
    if json_output:
        print_json({"packs": rows})
        return
    for pack in lock.packs:
        pin = pack.pinned or f"needed by {', '.join(pack.required_by)}"
        mark = "locked" if marks[pack.name] else "not locked"
        typer.echo(f"{pack.name} {pack.version} ({pack.status}), {pin}, {mark}")
