"""Loads one source object into landing with dlt. `job.json` says what, `source.py` reads it.

Run it from the project folder: python pipeline.py --target <duckdb file> --work <empty folder>
Addresses and tokens come from the environment variables that `job.json` names. Where to go on is
read from landing itself and not from a state of dlt, so the two can never disagree: drop the table
and everything loads again. The last line of the output is the result.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

# dlt reports usage to its maker unless told not to. This has to come before the import.
os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"
os.environ["RUNTIME__LOG_LEVEL"] = "CRITICAL"  # log lines can hold values and headers
# Else dlt starts an installed Airflow to look for settings.
os.environ["PROVIDERS__ENABLE_AIRFLOW_SECRETS"] = "false"  # pragma: allowlist secret
os.environ["SCHEMA__NAMING"] = "direct"  # the job has the final names
os.environ["DESTINATION__REPLACE_STRATEGY"] = "insert-from-staging"  # the others are not atomic

import dlt
from dlt.destinations.exceptions import DatabaseUndefinedRelation

from harness.bindings.ingestion.dlt.templates.source_database import read
from harness.core.ingestion.readers import FileProblem
from harness.core.ingestion.values import ValueProblem, convert, convert_record

TYPES: dict[str, dict[str, Any]] = {
    "string": {"data_type": "text"},
    "integer": {"data_type": "bigint"},
    "number": {"data_type": "decimal"},
    "boolean": {"data_type": "bool"},
    "date": {"data_type": "date"},
    "timestamp": {"data_type": "timestamp", "timezone": False},
    "time": {"data_type": "time"},
}
# Landing can have an old null in a column, and its times are in UTC without saying so.
LANDED = {"nullable": True, "zoned": None}
SOURCE_FILE, SOURCE_CHECKSUM = "_source_file", "_source_checksum"


def column_hints(job: dict[str, Any]) -> dict[str, Any]:
    """Return every landing column with its type, so that dlt infers nothing."""
    hints: dict[str, dict[str, Any]] = {}
    for column in job["columns"]:
        hints[column["name"]] = {"nullable": column["nullable"], **TYPES[column["kind"]]}
        if column["kind"] == "number":
            hints[column["name"]] |= {"precision": column["precision"], "scale": column["scale"]}
    if job["source"]["type"] == "file":
        for name in (SOURCE_FILE, SOURCE_CHECKSUM):
            hints[name] = {"nullable": False, "data_type": "text"}
        if job["strategy"] == "merge":
            hints[SOURCE_FILE]["dedup_sort"] = "desc"  # of two files with the same key, the last
    return hints


def table_hints(job: dict[str, Any]) -> dict[str, Any]:
    """Return how the rows are written."""
    merge = {"disposition": "merge", "strategy": "delete-insert"}
    hints: dict[str, Any] = {"write_disposition": job["strategy"]}
    if job["strategy"] == "merge":
        hints = {"write_disposition": merge, "primary_key": job["keys"]}
    by_name = job["source"]["type"] == "file" and "checksum" not in job["source"]["key"]
    if by_name and job["strategy"] != "replace":
        # A file that came again takes the place of its old version.
        hints |= {"write_disposition": merge, "merge_key": SOURCE_FILE}
    return hints


class LandingRows:
    """Turns source records into landing rows. Two rows with the same key stop the run."""

    def __init__(self, job: dict[str, Any], landed: Iterable[Sequence[Any]]) -> None:
        """Start with the rows of landing that the source gives again."""
        self.files: set[str] = set()
        self._job = job
        self._seen: set[tuple[Any, ...]] = set()
        # Tables and files were checked as a whole. An API can have new fields on any page.
        fields = [column["source"] for column in job["columns"]]
        self._known = [*fields, *job["ignored"]] if job["source"]["type"] == "api" else []
        self._compared = compared(job)
        self._landed = Counter(
            tuple(
                convert(value, column | LANDED)
                for value, column in zip(row, self._compared, strict=True)
            )
            for row in landed
        )

    def page(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return the rows of one page."""
        rows = [self._row(number, record) for number, record in enumerate(records, 1)]
        return [row for row in rows if not self._is_landed(row)]

    def _is_landed(self, row: dict[str, Any]) -> bool:
        same = tuple(row[column["name"]] for column in self._compared) if self._landed else ()
        if not self._landed[same]:
            return False
        self._landed[same] -= 1
        return True

    def _row(self, number: int, record: dict[str, Any]) -> dict[str, Any]:
        place = record.get("_place", f"record {number}")
        own = {name: record[name] for name in (SOURCE_FILE, SOURCE_CHECKSUM) if name in record}
        fields = {name: value for name, value in record.items() if name not in (*own, "_place")}
        try:
            row = convert_record(fields, self._job["columns"], self._known)
        except ValueProblem as error:
            raise ValueProblem(f"{place}: {error}") from None
        if keys := self._job["keys"]:
            key = (*(row[name] for name in keys), own.get(SOURCE_FILE, ""))
            if None in key:
                raise ValueProblem(f"{place}: the row has no key")
            if key in self._seen:
                raise ValueProblem(f"{place}: the key ({', '.join(keys)}) occurs more than once")
            self._seen.add(key)
        self.files.update(filter(None, [own.get(SOURCE_FILE)]))
        return row | own


def compared(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the columns that tell whether a row changed."""
    return [column for column in job["columns"] if column["compared"]]


def is_there(pipeline: Any, job: dict[str, Any]) -> bool:
    """Tell whether the landing table exists."""
    with pipeline.sql_client() as client:
        try:
            with client.execute_query(f"select 1 from {name_of(client, job)} where 1 = 0"):  # noqa: S608
                return True
        except DatabaseUndefinedRelation:
            return False


def name_of(client: Any, job: dict[str, Any]) -> str:
    """Return the quoted name of the landing table."""
    return str(client.make_qualified_table_name(job["target"]["table"]))


def position(pipeline: Any, job: dict[str, Any]) -> Any:
    """Return what landing has: the loaded files, or the highest cursor value."""
    with pipeline.sql_client() as client:
        table, quoted = name_of(client, job), client.capabilities.escape_identifier
        if job["source"]["type"] == "file":
            names = f"{quoted(SOURCE_FILE)}, {quoted(SOURCE_CHECKSUM)}"
            found = client.execute_sql(f"select distinct {names} from {table}")  # noqa: S608
            return {(name, checksum) for name, checksum in found}
        if job["mode"] != "incremental" or not job["cursor"]:
            return None
        ((highest,),) = client.execute_sql(f"select max({quoted(job['cursor'])}) from {table}")  # noqa: S608
    column = next(column for column in job["columns"] if column["name"] == job["cursor"])
    return convert(highest, column | LANDED)


def rows_at_boundary(pipeline: Any, job: dict[str, Any]) -> list[Sequence[Any]]:
    """Return the rows with the last cursor value: an incremental run reads them again."""
    if job["mode"] != "incremental" or not job["cursor"]:
        return []
    with pipeline.sql_client() as client:
        table = name_of(client, job)
        cursor = client.capabilities.escape_identifier(job["cursor"])
        sql = (
            f"select * from {table} where {cursor} is null"  # noqa: S608 - the names are quoted
            f" or {cursor} = (select max({cursor}) from {table})"
        )
        with client.execute_query(sql) as found:
            names = [item[0] for item in found.description]
            rows = [dict(zip(names, row, strict=True)) for row in found.fetchall()]
    # Landing lacks a column that the source has only now.
    return [[row.get(column["name"]) for column in compared(job)] for row in rows]


def run(job: dict[str, Any], target: str, work: str) -> dict[str, Any]:
    """Run the pipeline and return what it loaded."""
    table, schema = job["target"]["table"], job["target"]["schema_name"]
    pipeline = dlt.pipeline(
        pipeline_name=job["spec"].replace(".", "_").replace("-", "_"),
        destination=dlt.destinations.duckdb(target),
        dataset_name=schema,
        pipelines_dir=work,
    )
    there = is_there(pipeline, job)
    landing = LandingRows(job, rows_at_boundary(pipeline, job) if there else [])

    @dlt.transformer(name=table)
    def landing_rows(records: list[dict[str, Any]]) -> Iterator[Any]:
        yield landing.page(records)

    resource = read(job, position(pipeline, job) if there else None) | landing_rows
    resource.apply_hints(table_name=table, columns=column_hints(job), **table_hints(job))
    # dlt remembers the tables that it made. Without this it would not make a dropped one again.
    again: Any = None if there else "drop_sources"
    info = pipeline.run(resource, refresh=again)
    info.raise_on_failed_jobs()
    loads = ", ".join(f"'{name}'" for name in info.loads_ids)
    count = 0
    if loads:
        with pipeline.sql_client() as client:
            found = client.execute_sql(
                f'select count(*) from "{table}" where _dlt_load_id in ({loads})'  # noqa: S608
            )
            count = found[0][0] if found else 0
    return {"rows": count, "items": sorted(landing.files) if count else []}


def main() -> int:
    """Run the job next to this file. Errors go to the result, without any value."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--work", required=True)
    options = parser.parse_args()
    job = json.loads((Path(__file__).parent / "job.json").read_text(encoding="utf-8"))
    try:
        result = run(job, options.target, options.work)
    except Exception as error:
        print(json.dumps(problem(error)))  # noqa: T201
        return 1
    print(json.dumps(result))  # noqa: T201
    return 0


def problem(error: BaseException) -> dict[str, str]:
    """Return the cause that a person can act on."""
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, ValueProblem | FileProblem):
            return {"kind": "check", "message": str(cause)}
        if cause.__cause__ is None and cause.__context__ is None:
            break
        error = cause = cause.__cause__ or cause.__context__  # type: ignore[assignment]
    return {"kind": "infrastructure", "message": f"{type(error).__name__}: {error}"}


if __name__ == "__main__":
    sys.exit(main())
