"""Copies the records of a REST API."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from harness.bindings.ingestion.builtin import BuiltinBinding, watermark
from harness.core.ingestion.models import Job
from harness.core.ingestion.sources import api_rows, since_text
from harness.interfaces import ExecContext, WritableConnector


class HttpCopy(BuiltinBinding):
    """The built-in binding for APIs."""

    name = "http_copy"
    source_type = "api"

    def read(
        self, job: Job, out: Path, ctx: ExecContext, target: WritableConnector
    ) -> tuple[list[str], Iterable[Mapping[str, Any]]]:
        """Read all records, or those since the last cursor value."""
        since = None
        if job.mode == "incremental":
            start = watermark(job, target)
            since = since_text(job, job.initial if start is None else start)

        def rows() -> Iterator[Mapping[str, Any]]:
            yield from api_rows(job, ctx.secrets, since)

        return [], rows()
