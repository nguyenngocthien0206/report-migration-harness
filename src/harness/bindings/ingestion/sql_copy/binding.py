"""Copies a table through connectors."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from harness.bindings.ingestion.builtin import HEADER, BuiltinBinding, watermark
from harness.core.ingestion.models import Job
from harness.core.ingestion.sources import (
    cursor_parameter,
    cursor_place,
    open_source,
    select_statement,
    table_rows,
)
from harness.interfaces import ExecContext, WritableConnector


class SqlCopy(BuiltinBinding):
    """The built-in binding for databases."""

    name = "sql_copy"
    source_type = "database"

    def extra_files(self, job: Job) -> dict[str, str]:
        """Add the query on the source."""
        return {"extract.sql": HEADER + extract_statement(job)}

    def read(
        self, job: Job, out: Path, ctx: ExecContext, target: WritableConnector
    ) -> tuple[list[str], Iterable[Mapping[str, Any]]]:
        """Read all rows, or those from the last cursor value on."""
        sql = (out / "extract.sql").read_text(encoding="utf-8").removeprefix(HEADER)
        params = None
        if job.mode == "incremental":
            start = watermark(job, target)
            start = job.initial if start is None else start
            if start is None:
                sql = select_statement(
                    job, "{cursor} is not null"
                )  # the first run of a spec without a start value
            else:
                params = {"start": cursor_parameter(job, start)}

        def rows() -> Iterator[Mapping[str, Any]]:
            source = open_source(job, ctx.root, ctx.secrets)
            try:
                yield from table_rows(job, source, sql, params)
            finally:
                source.close()

        return [], rows()


def extract_statement(job: Job) -> str:
    """Return the query on the source. `:start` is the last cursor value."""
    start = [f"{{cursor}} >= {cursor_place(job, 'start')}"] if job.mode == "incremental" else []
    return select_statement(job, *start)
