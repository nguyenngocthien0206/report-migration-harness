"""Reads an Evidence project as a reader sees it: the components of its pages and their queries."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

from harness.bindings.report.evidence.sql import COLUMN_TOTAL, ROW_TOTAL, SOURCE
from harness.core.connect import open_database
from harness.core.report.compute import MAX_ROWS, place, row_place
from harness.core.report.models import LANGUAGES, Cells
from harness.interfaces import ReportOutput, ShownBlock

QUERY = re.compile(r"^```sql ([a-z][a-z0-9_]*)\n(.*?)\n```$", re.DOTALL | re.MULTILINE)
BLOCK = re.compile(r"^<!-- block ([a-z0-9_]+)/([a-z0-9_]+) ([a-z]+) -->$", re.MULTILINE)
INPUT = re.compile(r"^<(?:TextInput|Dropdown) .*?/>$", re.MULTILINE)
CHAINED = re.compile(r"\$\{([a-z][a-z0-9_]*)\}")
VALUE = re.compile(r"\$\{inputs\.([a-z][a-z0-9_]*)(?:\.value)?\}")
PORT = re.compile(rf"\b{SOURCE}\.([a-z][a-z0-9_]*)")
TITLE = re.compile(r"^_(.*)_$", re.MULTILINE)
FIELD = re.compile(r"\{field: '([^']*)'")
LABEL = re.compile(r"\{field: '([^']*)', label: '((?:[^'\\]|\\.)*)'")
ESCAPED = re.compile(r"\\(u[0-9a-f]{4}|.)")
TAGS = {
    "kpi": "BigValue",
    "table": "DataTable",
    "pivot": "Pivot",
    "chart": "(?:BarChart|LineChart|AreaChart|ScatterPlot|Pie)",
}

# The page file, the SQL of a query, and the names of the queries on the page with that SQL.
type Runner = Callable[[Path, tuple[str, ...], str], list[dict[str, Any]]]


def read_pages(
    out: Path, database: str | None = None, parameters: Mapping[str, Any] | None = None
) -> list[ReportOutput]:
    """Read every page. Without a database only the names are checked, and no number is read."""
    if database is None:
        return read_all(out, {}, lambda page, names, sql: [])
    engine = open_database("report", f"duckdb:///{database}", "duckdb")

    def run(page: Path, names: tuple[str, ...], sql: str) -> list[dict[str, Any]]:
        found = engine.query(sql, max_rows=MAX_ROWS)
        return [dict(zip(found.columns, row, strict=True)) for row in found.rows]

    try:
        return read_all(out, parameters or {}, run)
    finally:
        engine.close()


def read_all(out: Path, parameters: Mapping[str, Any], run: Runner) -> list[ReportOutput]:
    """Read the pages of each language; `run` gives the rows of a query."""
    folder = out / "sources" / SOURCE
    sources = {path.stem: path.read_text("utf-8") for path in sorted(folder.glob("*.sql"))}
    index = (out / "pages" / "index.md").read_text("utf-8")
    return [_language(out, name, index, sources, parameters, run) for name in LANGUAGES]


def _language(
    out: Path,
    language: str,
    index: str,
    sources: Mapping[str, str],
    parameters: Mapping[str, Any],
    run: Runner,
) -> ReportOutput:
    title = ""
    shown: dict[str, Any] = {}
    blocks: list[ShownBlock] = []
    names = re.findall(rf"\(/{language}/([a-z0-9_]+)\)", index)  # in the order of the pages
    for name in names:
        page = out / "pages" / language / f"{name}.md"
        text = page.read_text("utf-8")
        found = TITLE.search(text)
        title = title or (html.unescape(found[1]) if found else "")
        shown |= {
            _attribute(tag, "name"): _attribute(tag, "defaultValue") for tag in INPUT.findall(text)
        }
        written = dict(QUERY.findall(text))
        inputs = shown | {key: value for key, value in parameters.items() if key in shown}
        queries = {key: _whole(key, written, sources, inputs) for key in written}
        blocks += _blocks(page, text, queries, run)
    return ReportOutput(language, title, shown, tuple(names), tuple(blocks))


def _attribute(tag: str, name: str, *, needed: bool = True) -> str:
    found = re.search(rf'\s{name}=(?:"([^"]*)"|\{{(\w+)\}}|(\w+))', tag)
    if found is None:
        if needed:
            raise ValueError(f"`{tag[:60]}` has no `{name}`.")
        return ""
    return html.unescape(next(group for group in found.groups() if group is not None))


def _whole(
    name: str,
    queries: Mapping[str, str],
    sources: Mapping[str, str],
    inputs: Mapping[str, Any],
    depth: int = 0,
) -> str:
    """Return a query that stands on its own: the queries, inputs and sources it names put in."""
    if name not in queries:
        raise ValueError(f"A page reads the query `{name}`, which it lacks.")
    if depth > len(queries):
        raise ValueError(f"The query `{name}` reads itself.")

    def value(found: re.Match[str]) -> str:
        if found[1] not in inputs:
            raise ValueError(f"`{name}` reads the input `{found[1]}`, which the page lacks.")
        return str(inputs[found[1]]).replace("'", "''")

    def port(found: re.Match[str]) -> str:
        if found[1] not in sources:
            raise ValueError(f"`{name}` reads the source `{found[1]}`, which is missing.")
        return f"(\n{sources[found[1]]})"

    text = CHAINED.sub(
        lambda found: f"({_whole(found[1], queries, sources, inputs, depth + 1)})", queries[name]
    )
    return VALUE.sub(value, PORT.sub(port, text) if depth == 0 else text)


def _blocks(page: Path, text: str, queries: Mapping[str, str], run: Runner) -> Iterator[ShownBlock]:
    marks = list(BLOCK.finditer(text))
    for number, mark in enumerate(marks):
        end = marks[number + 1].start() if number + 1 < len(marks) else len(text)
        body = text[mark.end() : end]
        page_name, name, kind = mark.groups()
        if kind == "text":
            yield ShownBlock(page_name, name, kind, text=html.unescape(body.strip()))
            continue
        closing = "</DataTable>" if kind == "table" else "/>"
        tag = re.search(rf"^<{TAGS[kind]} .*?{re.escape(closing)}$", body, re.DOTALL | re.MULTILINE)
        if tag is None:
            raise ValueError(f"`{page_name}/{name}` has no component of a {kind}.")
        query = _attribute(tag[0], "data")
        if query not in queries:
            raise ValueError(f"`{page_name}/{name}` shows the query `{query}`, which is missing.")
        sql = queries[query]
        same = (query, *(name for name, text in queries.items() if text == sql and name != query))
        rows = run(page, same, sql)
        yield ShownBlock(
            page_name, name, kind, _cells(kind, tag[0], rows), labels=_labels(kind, tag[0])
        )


def _labels(kind: str, tag: str) -> dict[str, str]:
    """Return the titles that the component gives to the fields."""
    if kind == "kpi":
        return {_attribute(tag, "value"): _attribute(tag, "title")}
    if kind == "table":
        lines = [line for line in tag.splitlines() if line.startswith("  <Column ")]
        return {_attribute(line, "id"): _attribute(line, "title") for line in lines}
    if kind == "pivot":
        return {name: ESCAPED.sub(_character, text) for name, text in LABEL.findall(tag)}
    found = {_attribute(tag, "y"): _attribute(tag, "title")}
    if axis := _attribute(tag, "xAxisTitle", needed=False):
        found[_attribute(tag, "x")] = axis
    return found


def _character(found: re.Match[str]) -> str:
    return chr(int(found[1][1:], 16)) if len(found[1]) > 1 else found[1]


def _cells(kind: str, tag: str, rows: list[dict[str, Any]]) -> Cells:
    if kind == "kpi":
        name = _attribute(tag, "value")
        return {((), name): rows[0][name]} if rows else {}
    if kind == "table":
        names = re.findall(r"<Column id=(\w+)", tag)
        return {
            (row_place(at), name): row[name] for at, row in enumerate(rows, 1) for name in names
        }
    if kind == "chart":
        series = _attribute(tag, "series", needed=False)
        keys, y = [_attribute(tag, "x"), *([series] if series else [])], _attribute(tag, "y")
        return {(place(keys, [row[key] for key in keys]), y): row[y] for row in rows}
    down, across, values = (_fields(tag, name) for name in ("rows", "columns", "values"))
    cells: Cells = {}
    for row in rows:
        keys = [] if int(row[COLUMN_TOTAL]) else list(down)
        keys += [] if int(row[ROW_TOTAL]) else across
        for name in values:
            cells[(place(keys, [row[key] for key in keys]), name)] = row[name]
    return cells


def _fields(tag: str, name: str) -> list[str]:
    line = next(line for line in tag.splitlines() if line.startswith(f"  {name}={{["))
    return FIELD.findall(line)
