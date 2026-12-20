"""Every file format and CSV option of SPEC 30 gives the same landing rows."""

from __future__ import annotations

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
from estate_project import Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SPEND,
    Load,
    Row,
    drops,
    full_bindings,
    ingest,
    make_optional,
    ordered,
    set_policy,
    set_source,
    sha256,
    spend_row,
)

from estate.sources import DROPS

BINDINGS = full_bindings("file")
NAMES = list(COLUMNS[SPEND])
# Amounts that a binary float cannot hold, and texts that need quotes or another encoding.
LINES = [
    ("2026-07-01", "CP003", "88.55", "8855", "253"),
    ("2026-07-01", "Hè, rực\nrỡ", "0.10", "0", "0"),
    ("2026-07-01", 'say "hi"', "1234567890123456.78", "9007199254740993", "1"),
    ("2026-07-01", " CP 5 ", "23.1", "4466", "154"),
]
RECORDS = [dict(zip(NAMES, line, strict=True)) for line in LINES]


def csv_lines(separator: str = ",", header: bool = True) -> str:
    def field(text: str) -> str:
        quoted = any(mark in text for mark in (separator, "\n", '"'))
        return '"' + text.replace('"', '""') + '"' if quoted else text

    rows = [NAMES, *LINES] if header else LINES
    return "".join(separator.join(map(field, row)) + "\n" for row in rows)


def json_texts() -> list[str]:
    """Records with real JSON numbers, written as text so that no float is involved."""
    return [
        "{"
        + ", ".join(
            f'"{name}": {value if name in NAMES[2:] else json.dumps(value)}'
            for name, value in record.items()
        )
        + "}"
        for record in RECORDS
    ]


def write_csv(path: Path) -> None:
    # `\r\n` ends a line; the line feed inside a text stays as it is.
    text = csv_lines()
    for end in (NAMES[-1], *(line[-1] for line in LINES)):
        text = text.replace(f"{end}\n", f"{end}\r\n")
    path.write_bytes(text.encode("utf-8"))


def write_semicolons(path: Path) -> None:
    path.write_bytes(csv_lines(";").encode("utf-16"))


def write_headless(path: Path) -> None:
    path.write_bytes(csv_lines(header=False).encode("utf-8"))


def write_json(path: Path) -> None:
    path.write_text(f"[{', '.join(json_texts())}]", encoding="utf-8")


def write_jsonl(path: Path) -> None:
    path.write_text("\n".join(json_texts()) + "\n", encoding="utf-8")


def write_parquet(path: Path) -> None:
    kinds = [kind for kind, _ in COLUMNS[SPEND].values()]
    columns = ", ".join(f"{name} {kind}" for name, kind in zip(NAMES, kinds, strict=True))
    with duckdb.connect() as connection:
        connection.execute(f"create table t ({columns})")
        connection.executemany("insert into t values (?, ?, ?, ?, ?)", LINES)
        connection.execute(f"copy t to '{path}' (format parquet)")


FORMATS: dict[str, tuple[str, dict[str, object], Callable[[Path], None]]] = {
    "csv": ("csv", {}, write_csv),
    "csv with options": ("csv", {"delimiter": ";", "encoding": "utf-16"}, write_semicolons),
    "csv without header": ("csv", {"header": False}, write_headless),
    "json": ("json", {}, write_json),
    "jsonl": ("jsonl", {}, write_jsonl),
    "parquet": ("parquet", {}, write_parquet),
}


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    project = create(tmp_path_factory.mktemp("formats") / "pristine")
    for path in drops(project).values():
        path.unlink()
    return project


def one_file(pristine: Project, name: str, kind: str, options: dict[str, object]) -> Project:
    project = pristine.copy(pristine.root.with_name(name))
    set_source(project, SPEND, format=kind, options=options, pattern=f"adspend_*.{kind}")
    # Parquet declares types, and one value here needs a wider one than the contract knows.
    set_policy(project, SPEND, type_change="allow")
    return project


@pytest.fixture(scope="module")
def loads(pristine: Project) -> Results[tuple[str, str], tuple[Project, Load]]:
    def run(name: str, binding: str) -> tuple[Project, Load]:
        kind, options, write = FORMATS[name]
        project = one_file(pristine, f"{name.replace(' ', '-')}-{binding}", kind, options)
        write(project.root / DROPS / f"adspend_x.{kind}")
        return project, ingest(project, SPEND, binding)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in FORMATS for b in BINDINGS})


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize("name", list(FORMATS))
def test_full_load_is_the_same_for_every_format(
    loads: Results[tuple[str, str], tuple[Project, Load]], binding: str, name: str
) -> None:
    project, load = loads[name, binding]
    assert load.rows == len(LINES)
    assert load.table.only(NAMES) == ordered(map(spend_row, RECORDS))
    assert {row: load.table.columns[row] for row in NAMES} == COLUMNS[SPEND]
    ((file, path),) = drops(project).items()
    assert load.done.data["files"] == [file]
    assert {row["_source_checksum"] for row in load.table.rows} == {sha256(path)}


@pytest.mark.parametrize("binding", BINDINGS)
def test_an_empty_field_is_null(pristine: Project, binding: str) -> None:
    project = one_file(pristine, f"empty-{binding}", "csv", {})
    make_optional(project, SPEND, "clicks", "clicks")
    make_optional(project, SPEND, "spend_usd", "spend_usd")
    path = project.root / DROPS / "adspend_x.csv"
    path.write_text(f"{','.join(NAMES)}\n2026-07-01,CP003,,5,\n2026-07-01,CP004,0,5,0\n")
    rows: list[Row] = ingest(project, SPEND, binding).table.only(NAMES[1:])
    assert rows == [
        {"campaign_code": "CP003", "spend_usd": None, "impressions": 5, "clicks": None},
        {"campaign_code": "CP004", "spend_usd": Decimal(0), "impressions": 5, "clicks": 0},
    ]


@pytest.mark.parametrize("binding", BINDINGS)
def test_columns_are_found_by_the_name_in_the_header(pristine: Project, binding: str) -> None:
    """A platform that moves two columns must not swap impressions and clicks."""
    project = one_file(pristine, f"moved-{binding}", "csv", {})
    path = project.root / DROPS / "adspend_x.csv"
    path.write_text(
        "spend_date,campaign_code,spend_usd,clicks,impressions\n2026-07-01,CP003,1.5,7,900\n"
    )
    (row,) = ingest(project, SPEND, binding).table.only(NAMES)
    assert (row["impressions"], row["clicks"]) == (900, 7)
