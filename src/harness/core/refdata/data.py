"""Reads the CSV of a reference table and checks it against its contract (RDM-001, SPEC 33).

Every value is checked and written in one way here, before any binding sees it, so two bindings
cannot read the same cell differently.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.reporting import RefdataSpec
from harness.core.ingestion.types import parse_type
from harness.core.loading import DocumentError, read_text
from harness.core.project import Artifact, Project, files_of, find
from harness.errors import ConfigError

BOM = "\ufeff"
# Bytes a CSV cell may hold beside printable text; anything else is a broken export.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
INTEGER = re.compile(r"-?\d{1,30}", re.ASCII)
NUMBER = re.compile(r"-?\d{1,60}(\.\d{1,60})?", re.ASCII)
DAY = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
MOMENT = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z?", re.ASCII)
CLOCK = re.compile(r"\d{2}:\d{2}:\d{2}(\.\d{1,6})?", re.ASCII)
BIGINT = 2**63

type Cell = str | None


@dataclass(frozen=True, slots=True)
class Field:
    """A column of the contract, as far as a cell must fit it."""

    name: str
    kind: str
    nullable: bool = True
    precision: int = 38
    scale: int = 6


@dataclass(slots=True)
class RefTable:
    """A reference table: its rows in the order of the file, and everything that is wrong."""

    spec: RefdataSpec
    path: str
    fields: tuple[Field, ...] = ()
    rows: list[tuple[Cell, ...]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def grain(self) -> tuple[str, ...]:
        """The columns that tell the rows apart: the key, and the start of the validity."""
        dating = self.spec.effective_dating
        extra = [dating.from_column] if dating and dating.from_column not in self.spec.key else []
        return (*self.spec.key, *extra)

    @property
    def data_path(self) -> str:
        """The CSV, relative to the project."""
        return f"{self.path.rpartition('/')[0]}/{self.spec.data_file}"


def refdata_named(project: Project, name: str) -> Artifact | None:
    """Return the spec with this id."""
    return project.by_id("refdata").get(name)


def refdata_for(project: Project, contract: str) -> str | None:
    """Return the id of the reference table that a contract describes, if any."""
    for name, artifact in sorted(project.by_id("refdata").items()):
        if artifact.data.get("contract") == contract:
            return name
    return None


def refdata_files(project: Project, name: str) -> list[str]:
    """Return the files that make up a reference table: its spec, its CSV and its contract."""
    found = refdata_named(project, name)
    if found is None:
        return []
    contract = project.by_id("contract").get(str(found.data.get("contract")))
    files = [found.path, *files_of(found.data, "data_file", found.folder)]
    return [*files, contract.path] if contract is not None else files


def linked_files(project: Project, name: str) -> list[str]:
    """Return the files of a table that are symbolic links: Git holds only where those point."""
    return [path for path in refdata_files(project, name) if (project.root / path).is_symlink()]


def read_spec(project: Project, name: str) -> tuple[RefdataSpec, Artifact]:
    """Return a spec by id, or explain why it cannot be used."""
    found = refdata_named(project, name)
    if found is None:
        known = ", ".join(sorted(project.ids("refdata"))) or "none"
        raise ConfigError(f"Unknown reference data `{name}`. Known: {known}.")
    try:
        return RefdataSpec.model_validate(found.data), found
    except ValidationError as error:
        raise ConfigError(f"{found.path} is not valid. Run: harness lint") from error


def read_table(project: Project, name: str) -> RefTable:
    """Read a reference table. What is wrong with the data is in `problems`, never raised."""
    spec, artifact = read_spec(project, name)
    table = RefTable(spec, artifact.path)
    contract = project.by_id("contract").get(spec.contract)
    if contract is None:
        raise ConfigError(f"{artifact.path}: the contract `{spec.contract}` does not exist.")
    table.fields = tuple(_fields(contract.data))
    table.problems += _columns_missing(table)
    table.problems += [f"{path} is a link, not a file" for path in linked_files(project, name)]
    if table.problems:
        return table
    try:
        text = read_text(project.root / table.data_path)
    except (OSError, DocumentError) as error:
        table.problems.append(f"{spec.data_file} cannot be read: {error}")
        return table
    lines = _read(table, text)
    if not table.problems:
        table.problems += _repeated(table, lines)
        table.problems += _overlaps(table, lines)
    return table


def _fields(contract: Mapping[str, Any]) -> Iterator[Field]:
    tables = contract.get("schema") or [{}]
    for _, item in find(tables[0], "properties.*"):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        declared = parse_type(str(item.get("physicalType") or ""))
        sized = declared is not None and declared.kind == "number" and declared.precision
        yield Field(
            name=item["name"],
            kind=str(item.get("logicalType") or "string"),
            nullable=not item.get("required", False),
            precision=declared.precision or 38 if sized and declared else 38,
            scale=declared.scale or 0 if sized and declared else 6,
        )


def _columns_missing(table: RefTable) -> Iterator[str]:
    """The key and the validity columns are columns of the contract, and dates or times."""
    kinds = {item.name: item.kind for item in table.fields}
    for name in table.spec.key:
        if name not in kinds:
            yield f"the key names `{name}`, which is no column of {table.spec.contract}"
    dating = table.spec.effective_dating
    for name in (dating.from_column, dating.to_column) if dating else ():
        if name not in kinds:
            yield f"`effective_dating` names `{name}`, no column of {table.spec.contract}"
        elif kinds[name] not in ("date", "timestamp"):
            yield f"`{name}` of `effective_dating` is no date or timestamp"
    if dating and kinds.get(dating.from_column) != kinds.get(dating.to_column):
        yield "both columns of `effective_dating` must have the same type"


def _read(table: RefTable, text: str) -> list[int]:
    """Fill `rows` with checked cells; return the line of the file each row ends at."""
    file = table.spec.data_file
    lines: list[int] = []
    if text.startswith(BOM):
        table.problems.append(f"{file} starts with a byte order mark; save it as plain UTF-8")
        return lines
    reader = csv.reader(io.StringIO(text.replace("\r\n", "\n"), newline=""), strict=True)
    names = [item.name for item in table.fields]
    must = set(table.grain)
    try:
        header = next(reader, [])
        if header != names:
            table.problems.append(
                f"{file} has the columns {', '.join(header) or 'none'}; the contract has "
                f"{', '.join(names)}, in that order"
            )
            return lines
        for row in reader:
            line = reader.line_num
            if len(row) != len(names):
                table.problems.append(f"{file}:{line} has {len(row)} cells, not {len(names)}")
                continue
            cells: list[Cell] = []
            for item, cell in zip(table.fields, row, strict=True):
                value, problem = _cell(item, cell, required=item.name in must or not item.nullable)
                if problem:
                    table.problems.append(f"{file}:{line} `{item.name}` {problem}")
                cells.append(value)
            table.rows.append(tuple(cells))
            lines.append(line)
    except csv.Error as error:
        table.problems.append(f"{file}:{reader.line_num} is no CSV: {error}")
    return lines


def _cell(item: Field, text: str, *, required: bool) -> tuple[Cell, str]:
    """Return a cell written in the one way every binding gets, or what is wrong with it."""
    if text == "":
        return None, "is empty, but it is required" if required else ""
    if text.lower() == "null":
        # Q-100: dbt's seed loader reads the word as NULL. An empty cell is the only null.
        return None, f"holds the word `{text}`; leave the cell empty for no value"
    if CONTROL.search(text):
        return None, "holds a control character"
    match item.kind:
        case "string":
            return text, ""
        case "integer":
            if INTEGER.fullmatch(text) and -BIGINT <= int(text) < BIGINT:
                return str(int(text)), ""
        case "number":
            return _number(item, text)
        case "boolean":
            if text in ("true", "false"):
                return text, ""
        case "date":
            if DAY.fullmatch(text) and _parses(date.fromisoformat, text):
                return text, ""
        case "timestamp":
            plain = text.removesuffix("Z")
            if MOMENT.fullmatch(text) and _parses(datetime.fromisoformat, plain):
                return datetime.fromisoformat(plain).isoformat(sep=" "), ""
        case "time":
            if CLOCK.fullmatch(text) and _parses(datetime.fromisoformat, f"2000-01-01T{text}"):
                return text, ""
        case _:
            return None, f"is of type {item.kind}, which reference data cannot hold"
    return None, f"holds `{text}`, which is no {item.kind}{_shape(item.kind)}"


def _shape(kind: str) -> str:
    shapes = {
        "boolean": " (true or false)",
        "date": " (YYYY-MM-DD)",
        "timestamp": " (YYYY-MM-DDTHH:MM:SS, UTC)",
        "time": " (HH:MM:SS)",
    }
    return shapes.get(kind, "")


def _number(item: Field, text: str) -> tuple[Cell, str]:
    if not NUMBER.fullmatch(text):
        return None, f"holds `{text}`, which is no number (plain digits, a point for decimals)"
    whole, _, decimals = text.lstrip("-").partition(".")
    if len(whole.lstrip("0")) > item.precision - item.scale or len(decimals) > item.scale:
        return None, f"holds `{text}`, which does not fit decimal({item.precision},{item.scale})"
    with localcontext(prec=100):  # 1.0 and 1.00 come out the same, so they are one key
        value = Decimal(text).quantize(Decimal(1).scaleb(-item.scale))
    return format(abs(value) if value == 0 else value, "f"), ""


def _parses(read: Any, text: str) -> bool:
    try:
        read(text)
    except ValueError:
        return False
    return True


def _values(table: RefTable, names: Sequence[str]) -> list[tuple[Cell, ...]]:
    order = [item.name for item in table.fields]
    places = [order.index(name) for name in names]
    return [tuple(row[place] for place in places) for row in table.rows]


def _shown(names: Sequence[str], values: Sequence[Cell]) -> str:
    return ", ".join(f"{name} {value}" for name, value in zip(names, values, strict=True))


def _repeated(table: RefTable, lines: Sequence[int]) -> Iterator[str]:
    seen: dict[tuple[Cell, ...], int] = {}
    file = table.spec.data_file
    for values, line in zip(_values(table, table.grain), lines, strict=True):
        first = seen.setdefault(values, line)
        if first != line:
            yield f"{file}:{line} repeats the key of line {first} ({_shown(table.grain, values)})"


def _overlaps(table: RefTable, lines: Sequence[int]) -> Iterator[str]:
    """Ranges hold both of their ends, and an empty end means still valid (Q-101)."""
    dating = table.spec.effective_dating
    if dating is None:
        return
    file, names = table.spec.data_file, (dating.from_column, dating.to_column)
    ranges: dict[tuple[Cell, ...], list[tuple[str, str | None, int]]] = {}
    rows = zip(_values(table, table.spec.key), _values(table, names), lines, strict=True)
    for key, (start, end), line in rows:
        if start is None:
            continue  # reported as an empty cell
        if end is not None and end < start:
            yield f"{file}:{line} ends on {end}, before it starts on {start}"
            continue
        ranges.setdefault(key, []).append((start, end, line))
    for key, found in ranges.items():
        found.sort(key=lambda item: (item[0], item[2]))
        latest = found[0]
        for current in found[1:]:
            if current[0] != latest[0] and (latest[1] is None or latest[1] >= current[0]):
                yield (
                    f"{file}:{current[2]} overlaps line {latest[2]}: both apply on {current[0]} "
                    f"({_shown(table.spec.key, key)})"
                )
            if latest[1] is not None and (current[1] is None or current[1] > latest[1]):
                latest = current
