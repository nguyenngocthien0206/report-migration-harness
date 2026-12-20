"""The offline source: scripted definitions, a usage export and an export of the jobs."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator
from pathlib import Path

from harness.core.inventory.estate import Estate, Job, Usage
from harness.core.loading import DocumentError, read_text
from harness.core.sql.tsql import Definition, SchemaCatalog
from harness.errors import ConfigError

SCRIPTS = "inventory/sources/sqlserver"
USAGE = "inventory/usage/object_usage.csv"
JOBS = "inventory/usage/agent_jobs.csv"
USAGE_COLUMNS = (
    "database", "schema", "object", "executions_180d", "last_executed_on", "last_executed_by",
)  # fmt: skip
JOB_COLUMNS = ("job", "step_name", "database", "command", "schedule", "enabled")


def definition(database: str, text: str) -> Definition:
    """Return a definition whose hash does not depend on the source.

    A server keeps the line endings and the empty lines around the statement as they were sent.
    """
    return Definition(database, text.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n")


def read_estate(root: Path, usage: Path | None = None) -> Estate:
    """Read `<database>/**/*.sql`, and the two CSV files where they exist."""
    folder = root / SCRIPTS
    files = sorted(folder.glob("*/**/*.sql"), key=lambda file: file.relative_to(folder).as_posix())
    if not files:
        raise ConfigError(
            f"{SCRIPTS}/ holds no scripts. Put one file per object in `<database>/`, or scan a "
            "server with --connection."
        )
    definitions = []
    for file in files:
        try:
            definitions.append(definition(file.relative_to(folder).parts[0], read_text(file)))
        except DocumentError as error:
            raise ConfigError(f"{file.relative_to(root).as_posix()}: {error}") from error
    names = {id(item): file for item, file in zip(definitions, files, strict=True)}
    catalog = SchemaCatalog(definitions)
    warnings = [
        f"{names[id(item)].relative_to(root).as_posix()}: no CREATE VIEW, PROCEDURE, FUNCTION or "
        "TABLE found."
        for item in catalog.unread
    ]
    warnings += [f"`{name}` is defined more than once." for name in sorted(set(catalog.repeated))]
    warnings += not_read(catalog.skipped)
    found, more = read_usage(root, usage, catalog)
    return Estate(
        kind="sqlserver",
        mode="files",
        connection=None,
        definitions=tuple(definitions),
        usage=found,
        jobs=tuple(_jobs(root)),
        warnings=(*warnings, *more),
    )


def not_read(objects: Iterable[str]) -> list[str]:
    """Warn about objects that can hide logic, because the harness does not read them."""
    return [
        f"The {item} is not read. "
        + (
            "It may change other tables when rows change."
            if item.startswith("trigger")
            else "Objects that use it name another table than the one behind it."
        )
        for item in sorted(objects)
    ]


def read_usage(
    root: Path, usage: Path | None, catalog: SchemaCatalog
) -> tuple[dict[str, Usage], list[str]]:
    """Return the usage by full name in lower case, and warnings."""
    if usage is not None and not usage.is_file():
        raise ConfigError(f"The usage file {usage} does not exist.")
    if usage is None and not (root / USAGE).is_file():
        return {}, [f"{USAGE} does not exist, so nobody knows which objects are used."]
    found: dict[str, Usage] = {}
    warnings = []
    for number, row in _rows(root, usage or root / USAGE, USAGE_COLUMNS):
        name = f"{row['database']}.{row['schema']}.{row['object']}"
        if catalog.find(name) is None:
            warnings.append(f"The usage file names `{name}`, which has no definition.")
        count = row["executions_180d"].strip()
        if count and not count.isdecimal():
            raise ConfigError(
                f"{usage or USAGE}, line {number}: `executions_180d` is `{count}`, not a number."
            )
        more = Usage(
            int(count) if count else None,
            row["last_executed_on"].strip()[:10] or None,
            row["last_executed_by"].strip() or None,
        )
        found[name.lower()] = _sum(found.get(name.lower()), more)
    return found, warnings


def _sum(one: Usage | None, two: Usage) -> Usage:
    """Add two rows about one object, for example of two users. Unknown and 0 is unknown."""
    if one is None:
        return two
    runs = (one.executions or 0) + (two.executions or 0)
    unknown = not runs and None in (one.executions, two.executions)
    last = max(one, two, key=lambda item: item.last_on or "")
    return Usage(None if unknown else runs, last.last_on, last.last_by)


def _jobs(root: Path) -> Iterator[Job]:
    if (root / JOBS).is_file():
        for _, row in _rows(root, root / JOBS, JOB_COLUMNS):
            yield Job(
                name=row["job"],
                step=row["step_name"],
                database=row["database"],
                command=row["command"],
                schedule=row["schedule"] or None,
                enabled=row["enabled"] == "1",
            )


def _rows(root: Path, path: Path, columns: tuple[str, ...]) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield line number and values of a CSV file that has the columns."""
    shown = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
    try:
        # Excel writes a byte order mark.
        text = read_text(path).removeprefix("\ufeff")
    except DocumentError as error:
        raise ConfigError(f"{shown}: {error}") from error
    reader = csv.DictReader(io.StringIO(text))
    missing = [name for name in columns if name not in (reader.fieldnames or ())]
    if missing:
        raise ConfigError(f"{shown}: the column {', '.join(missing)} is missing.")
    for row in reader:
        if None in row or None in row.values():
            raise ConfigError(f"{shown}, line {reader.line_num}: wrong number of values.")
        yield reader.line_num, row
