"""L0: the source against landing per partition, with the cause of lost rows (SPEC 25.1)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.operations import ReconSpec
from harness.core.ingestion.job import compile_job, read_spec
from harness.core.ingestion.l0 import Summary, empty
from harness.core.ingestion.models import Job
from harness.core.ingestion.run import resolve_secrets
from harness.core.ingestion.sides import Sides, partition_of, read_sides
from harness.core.ingestion.sources import describe_table, open_source
from harness.core.parity.report import masked_columns
from harness.core.project import Project
from harness.core.recon.model import Line, Result, compared
from harness.core.transform.lookup import contract_of
from harness.errors import ConfigError

GAP = "ingestion_gap"


def run_l0(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    spec: ReconSpec,
    env: str,
    prefix: str | None = None,
) -> Result:
    """Read the source and landing again and compare them. Newer rows wait for the next load."""
    job = compile_job(project, config, spec.left.ref, env, prefix=prefix)
    secrets = resolve_secrets(config, job, environ)
    job = _without_lost(job, project.root, secrets)
    column = spec.grain[0] if spec.grain else None
    partition = partition_of(project, job, column) if column else None
    sides = read_sides(job, project.root, secrets, partition, later=True)
    return l0_result(project, spec, sides)


def _without_lost(job: Job, root: Path, secrets: Mapping[str, str]) -> Job:
    """Mark the columns that the table of the source does not have any more."""
    if job.source.type != "database":
        return job
    connector = open_source(job, root, secrets)
    try:
        here = {column.name for column in describe_table(job, connector)}
    finally:
        connector.close()
    columns = [
        column if column.source in here else column.model_copy(update={"lost": True})
        for column in job.columns
    ]
    return job.model_copy(update={"columns": columns})


def l0_result(project: Project, spec: ReconSpec, sides: Sides) -> Result:
    """Turn both sides into lines, one per partition and measure."""
    if len(spec.grain) > 1 or spec.bridge or spec.left.filter or spec.right.filter:
        raise ConfigError(
            f"{spec.id}: L0 reads both sides through the ingestion spec, so it takes one grain "
            "column, tolerances and checksums, but no filter and no bridge."
        )
    totals = {column.name for column in sides.job.columns if column.control_total}
    if unknown := sorted({item.name for item in spec.measures} - totals):
        raise ConfigError(f"{spec.id}: `{unknown[0]}` is no control total of {spec.left.ref}.")
    contract = contract_of(project, read_spec(project, spec.left.ref).landing.contract)
    masked = masked_columns(project, contract)
    result = Result(spec.id, spec.level, spec.severity, spec.owner, warnings=[*sides.warnings])
    result.lines = [*_whole(sides, masked), *_partitions(spec, sides, masked)]
    if not sides.source and not sides.landing:
        result.lines.append(Line((), "row_count", 0, 0, passed=True))
        result.warnings.append("Neither the source nor landing has a row to compare.")
    return result


def _whole(sides: Sides, masked: set[str]) -> Iterator[Line]:
    """Compare the load position, which belongs to the table and not to a partition."""
    for check in sides.checks:
        if check.check == "max_cursor":
            yield Line(
                (),
                "max_cursor",
                check.source,
                check.landing,
                check.passed,
                detail=f"Highest `{check.scope}`.",
                masked=check.scope in masked,
            )


def _partitions(spec: ReconSpec, sides: Sides, masked: set[str]) -> Iterator[Line]:
    job, by = sides.job, sides.partition
    rules = {item.name: item for item in spec.measures}
    nothing = empty(job)
    hidden = frozenset({by.name} if by and by.column in masked else ())
    for name in sorted({*sides.source, *sides.landing}, key=lambda item: (item is not None, item)):
        place = ((by.name, name),) if by else ()
        left, right = sides.source.get(name) or nothing, sides.landing.get(name) or nothing
        expected = sides.explained.get(name)
        lost = sides.missing.get(name, 0)

        def line(
            measure: str,
            values: tuple[object, object],
            without: object,
            rule: str | None = None,
            *,
            place: tuple[tuple[str, str | None], ...] = place,
            lost: int = lost,
        ) -> Line:
            item = rules.get(rule or "")
            found = compared(
                Line(
                    place,
                    measure,
                    *values,
                    passed=True,
                    tolerance=Decimal(str(item.abs_tolerance)) if item else Decimal(0),
                    masked=rule in masked,
                    masked_keys=hidden,
                ),
                Decimal(str(item.rel_tolerance)) if item else Decimal(0),
            )
            return found if found.passed or not lost else _diagnosed(found, without, lost)

        yield line("row_count", (left.count, right.count), expected and expected.count)
        for total in [item.name for item in spec.measures if item.name in left.totals]:
            left_over = expected.totals[total] if expected else None
            yield line(total, (left.totals[total], right.totals[total]), left_over, total)
        if job.soft_delete:
            without = expected.deleted if expected else None
            yield line("deleted_rows", (left.deleted, right.deleted), without)
        if spec.checksums and left.count == right.count:
            yield from _checksums(spec, place, left, right, hidden)
        if by and name is not None and name in sides.file_checksums:
            here, there = sides.file_checksums[name]
            yield Line(place, "file_checksum", here, ", ".join(there) or None, [here] == there)


def _diagnosed(line: Line, without: object, lost: int) -> Line:
    """Name the cause when the lost rows are the whole difference of this measure."""
    if without != line.right:
        detail = f"{lost} rows of the source never came, and there are other differences."
        return _with(line, None, detail)
    detail = f"{lost} rows of the source never came, and an incremental load will not see them."
    return _with(line, GAP, detail)


def _with(line: Line, cause: str | None, detail: str) -> Line:
    return replace(line, root_cause=cause, detail=detail)


def _checksums(
    spec: ReconSpec,
    place: tuple[tuple[str, str | None], ...],
    left: Summary,
    right: Summary,
    hidden: frozenset[str],
) -> Iterator[Line]:
    """Compare the columns. With other row counts they always differ, so that says nothing new."""
    for column in spec.checksums.columns if spec.checksums else ():
        if column in left.checksums:
            here, there = (f"{side.checksums[column]:016x}" for side in (left, right))
            detail = "" if here == there else f"Values of `{column}` differ."
            yield Line(
                place,
                f"checksum.{column}",
                here,
                there,
                here == there,
                detail=detail,
                masked_keys=hidden,
            )
