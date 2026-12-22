"""`harness workbook`: read a workbook into a bundle, and recompute its pivots (SPEC 5.4.1, 6.4)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.inventory.workbooks import WorkbookFacts, entries
from harness.core.loading import DocumentError, load_document
from harness.core.oracle import find_migration
from harness.core.project import Project, find_root
from harness.core.registry import load
from harness.core.sql.tsql import ModuleFacts
from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import ExtractorContext

workbook_app = typer.Typer(no_args_is_help=True, help="Read Excel workbooks. Macros never run.")
SUFFIXES = (".xlsx", ".xlsm", ".xls", ".xlsb")
DEFAULT_OUT = "build/workbooks"


def reader(root: Path) -> Any:
    """Return the workbook extractor of the project."""
    return load("extractors", "excel_workbook")(ExtractorContext(root))


def scan_folder(
    root: Path, folder: Path, objects: Mapping[str, ModuleFacts]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Read every workbook of a folder and link it. Unreadable files become warnings."""
    place = folder if folder.is_absolute() else root / folder
    if not place.is_dir():
        raise ConfigError(f"The workbook folder {folder} does not exist.")
    extractor = reader(root)
    found: list[WorkbookFacts] = []
    warnings = []
    for path in sorted(place.iterdir()):
        if not path.is_file() or path.suffix.lower() not in SUFFIXES or path.name.startswith("~$"):
            continue
        try:
            found.append(extractor.facts(str(path)))
        except InfrastructureError as error:
            warnings.append(f"{path.name} is listed but not read: {error}")
            found.append(extractor.unread_facts(str(path)))
        except (ConfigError, CheckFailedError) as error:
            warnings.append(f"{path.name} is skipped: {error}")
    return entries(found, objects), warnings


@workbook_app.command("extract")
@handles_errors
def extract(
    file: Annotated[
        Path, typer.Argument(help="The workbook, such as a .xlsx, .xlsm or .xls file.")
    ],
    out: Annotated[
        Path | None, typer.Option(help=f"Folder of the bundle. Default: {DEFAULT_OUT}.")
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Write the workbook bundle of one file: sources, formulas, pivots, queries, VBA, charts."""
    folder = find_root(root or Path.cwd())
    extractor = reader(folder)
    path = file if file.is_absolute() else Path.cwd() / file
    if not path.is_file():
        path = folder / file
    if not path.is_file():
        raise ConfigError(f"{file} does not exist.")
    target = out if out is not None else folder / DEFAULT_OUT
    workbook = extractor.read(str(path))
    extractor.extract(str(path), target)
    bundle = target / f"{workbook.slug}.workbook.yaml"
    summary = {
        "file": workbook.path,
        "bundle": _shown(bundle, folder),
        "format": workbook.bundle["file"]["format"],
        "vba_detected": workbook.bundle["vba"]["detected"],
        "items": workbook.items,
        "review": workbook.review,
    }
    if json_output:
        print_json(summary)
        return
    typer.echo(f"Wrote {summary['bundle']}: {len(workbook.items)} presentation items.")
    for reason in workbook.review:
        typer.echo(f"Needs a human review: {reason}")


def _shown(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _files_of(project: Project, migration: str) -> list[str]:
    """Return the workbook files that the bundles of a migration name."""
    manifest = find_migration(project, migration)
    legacy = manifest.data.get("legacy") or {}
    files = []
    for bundle in legacy.get("workbooks") or []:
        path = project.root / manifest.folder / str(bundle)
        try:
            data = load_document(path).data
        except DocumentError as error:
            raise CheckFailedError(f"{path.relative_to(project.root)}: {error}") from error
        files.append(str(data["file"]["path"]))
    if not files:
        raise CheckFailedError(
            f"{migration} has no workbook bundle in `legacy.workbooks`. Run `harness extract` "
            "after `harness inventory scan --workbooks`."
        )
    return files


@workbook_app.command("recompute")
@handles_errors
def recompute(
    target: Annotated[str, typer.Argument(help="Migration id, or a workbook file.")],
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Recompute the pivots from the data in the workbook and compare with the saved values."""
    folder = find_root(root or Path.cwd())
    extractor = reader(folder)
    given = Path(target)
    if given.suffix.lower() in SUFFIXES:
        path = given if given.is_absolute() else folder / given
        if not path.is_file():
            path = Path.cwd() / given
        files = [str(path)]
    else:
        files = _files_of(Project.load(folder), target)
    report: list[dict[str, Any]] = []
    for file in files:
        results = extractor.recompute(file)
        report.append({"file": _shown(Path(file), folder), "pivots": [asdict(r) for r in results]})
    # A pivot that was skipped or compared nothing is not a pass (SPEC 6.4, as Q-061 for verify).
    ok = all(
        not pivot["mismatches"] and not pivot["skipped"] and pivot["compared"] > 0
        for item in report
        for pivot in item["pivots"]
    )
    if json_output:
        print_json({"ok": ok, "workbooks": report})
    else:
        for item in report:
            for pivot in item["pivots"]:
                state = (
                    f"not recomputed: {pivot['skipped']}"
                    if pivot["skipped"]
                    else f"{len(pivot['mismatches'])} differ"
                    if pivot["mismatches"]
                    else "nothing compared"
                    if not pivot["compared"]
                    else "equal"
                )
                typer.echo(f"{item['file']} {pivot['name']}: {pivot['compared']} cells, {state}")
                for mismatch in pivot["mismatches"][:20]:
                    typer.echo(
                        f"  {mismatch['cell']}: saved {mismatch['cached']}, "
                        f"recomputed {mismatch['recomputed']}"
                    )
    if not ok:
        raise typer.Exit(1)
