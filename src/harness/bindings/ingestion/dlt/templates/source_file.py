"""Reads the new files of a folder with `dlt.sources.filesystem`."""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import dlt
from dlt.sources.filesystem import filesystem

from harness.core.ingestion.readers import FileProblem, file_checksum, read_records


def read(job: dict[str, Any], landed: Iterable[tuple[str, str]] | None) -> Any:
    """Return the resource that yields the records of every file that was not loaded yet."""
    source = job["source"]
    location = os.environ.get(source["location_ref"] or "") or source["location"]
    files = filesystem(bucket_url=str(Path(location).resolve()), file_glob=source["pattern"])
    return files | dlt.transformer(file_records, name="file_records")(job, landed or ())


def file_records(
    items: Any, job: dict[str, Any], landed: Iterable[tuple[str, str]]
) -> Iterator[Any]:
    """Yield the records of the new files. `landed` has name and checksum of those in landing."""
    source = job["source"]
    parts = ("name", "checksum")
    # With the name alone as key, a changed file loads again; one that did not change never does.
    key = [part for part in parts if part in source["key"] or part == "checksum"]
    loaded = [{"name": name, "checksum": checksum} for name, checksum in landed]
    for item in sorted(items, key=lambda item: item["relative_path"]):
        content = item.read_bytes()
        file = {"name": item["relative_path"], "checksum": file_checksum(content)}
        same = any(all(file[part] == other[part] for part in key) for other in loaded)
        if same and job["mode"] != "full":
            continue
        records = list(numbered(job, file["name"], item, content))
        if records:
            loaded.append(file)
            mark = {"_source_file": file["name"], "_source_checksum": file["checksum"]}
            yield [record | mark for record in records]


def numbered(job: dict[str, Any], name: str, item: Any, content: bytes) -> Iterator[Any]:
    """Yield the records of one file, each with its place for messages."""
    source = job["source"]
    if source["format"] == "parquet":
        import duckdb

        with duckdb.connect() as connection:
            cursor = connection.execute(
                "select * from read_parquet($1)", [item["file_url"].removeprefix("file://")]
            )
            names = [column[0] for column in cursor.description or ()]
            for number, row in enumerate(cursor.fetchall(), 1):
                yield dict(zip(names, row, strict=True)) | {"_place": f"{name}, record {number}"}
        return
    names = [column["source"] for column in job["columns"]]
    what = "line" if source["format"] in ("csv", "jsonl") else "record"
    try:
        _, records = read_records(
            content,
            source["format"],
            delimiter=source["delimiter"],
            encoding=source["encoding"],
            header=None if source["header"] else names,
        )
        for number, record in records:
            yield record | {"_place": f"{name}, {what} {number}"}
    except FileProblem as error:
        raise FileProblem(f"{name}: {error}") from None
