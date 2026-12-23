"""Guards and checks of the patterns that keep rows between runs, and of bridges and calendars.

A run that goes wrong on such a relation cannot be repaired by running again, so everything that
can be known beforehand is checked before a binding writes. The SQL here is DuckDB, the only engine
that builds today, like the checks in `run.py`.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

from harness.core.transform.models import History, TransformJob
from harness.errors import CheckFailedError, ConfigError


def parse_run_at(text: str) -> datetime:
    """Read `--run-at` as a UTC timestamp without zone. A time without an offset is UTC."""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise ConfigError(
            f"`{text}` is no ISO 8601 time. Write one such as 2026-02-01T00:00:00Z."
        ) from error
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def now() -> datetime:
    """Return the time of a run that names none."""
    return datetime.now(UTC).replace(tzinfo=None)


def source_problem(job: TransformJob, database: Any) -> str | None:
    """Say why the rows of the SELECT cannot go into a relation that keeps its state.

    A key must be there and be unique, or one run would write two rows for it. A null in another
    required column would stay in the relation and fail every later run, whatever the source says.
    """
    if not job.state_key:
        return None
    rows = _written_rows(job)
    empty = " or ".join(f"{_q(name)} is null" for name in job.state_key)
    if _number(database, f"select count(*) from ({rows}) where {empty}"):  # noqa: S608
        return f"the SELECT gives rows with a null in the key ({', '.join(job.state_key)})"
    keys = ", ".join(_q(name) for name in job.state_key)
    same = f"select 1 from ({rows}) group by {keys} having count(*) > 1"  # noqa: S608
    if twice := _number(database, f"select count(*) from ({same})"):  # noqa: S608
        return f"the SELECT gives {twice} keys ({', '.join(job.state_key)}) more than once"
    needed = [c.name for c in job.selected if not c.nullable and c.name not in job.state_key]
    if needed:
        nulls = ", ".join(f"count(*) filter (where {_q(name)} is null)" for name in needed)
        row = database.query(f"select {nulls} from ({rows})", max_rows=1).rows[0]  # noqa: S608
        if missing := [name for name, count in zip(needed, row, strict=True) if count]:
            names = ", ".join(missing)
            return f"the SELECT gives nulls in columns the contract requires ({names})"
    return None


def _written_rows(job: TransformJob) -> str:
    """The rows of the SELECT with the types of the contract, as every binding writes them.

    Two keys may differ in the SELECT and be equal once they are rounded to the contract's scale.
    """
    columns = ", ".join(f"cast({_q(c.name)} as {c.type}) as {_q(c.name)}" for c in job.selected)
    return f"select {columns} from ({job.sql})"  # noqa: S608


def skip_reason(job: TransformJob, database: Any, run_at: datetime) -> str | None:
    """Check the relation as it is against this run; say why there is nothing to do, if so.

    A relation of another shape is refused: only `--full-refresh` may drop what it keeps.
    """
    if not job.state_key:
        return None
    described = database.describe(job.schema_name, job.name)
    if not described:
        return None
    have = [(item.name, _plain(item.physical_type)) for item in described]
    if have != [(column.name, _plain(column.type)) for column in job.columns]:
        raise CheckFailedError(
            f"{job.id}: {job.relation} has other columns than the contract, and it keeps rows that "
            "cannot be built again. Migrate it, or drop them with --full-refresh."
        )
    state = job.history
    if state is None or state.strategy != "check":
        return None
    latest = database.query(
        f"select max(greatest({_q(state.valid_from)}, coalesce({_q(state.valid_to)}, "  # noqa: S608
        f"{_q(state.valid_from)}))) from {_relation(job)}",
        max_rows=1,
    ).rows[0][0]
    if latest is None or run_at > latest:
        return None
    if run_at == latest:
        return f"left as it is: it already holds the run of {run_at.isoformat()}"
    raise ConfigError(
        f"{job.id}: the run time {run_at.isoformat()} is before {latest.isoformat()}, the latest "
        "one in its history. Runs go forward in time."
    )


def history_problem(job: TransformJob, state: History, database: Any) -> str:
    """Say what is wrong with the versions of a history, or nothing."""
    keys = ", ".join(_q(name) for name in state.key)
    start, end = _q(state.valid_from), _q(state.valid_to)
    relation = _relation(job)
    if n := _number(database, f"select count(*) from {relation} where {end} <= {start}"):  # noqa: S608
        return f"{n} versions end before they start"
    following = f"lead({start}) over (partition by {keys} order by {start})"
    overlap = f"select {end} as e, {following} as n from {relation}"  # noqa: S608
    if n := _number(
        database,
        f"select count(*) from ({overlap}) where n is not null and (e is null or e > n)",  # noqa: S608
    ):
        return f"{n} versions overlap the next one of their key"
    if state.is_current is not None:
        flag = f"{_q(state.is_current)} is distinct from ({end} is null)"
        if n := _number(database, f"select count(*) from {relation} where {flag}"):  # noqa: S608
            return f"{n} versions have a `{state.is_current}` that does not fit `{state.valid_to}`"
    return ""


def bridge_problem(job: TransformJob, database: Any) -> str:
    """Say which groups of a bridge do not share out exactly one, or nothing.

    The first of `keys` is the group (Q-094). Each weight may be off by its rounding.
    """
    column = next(column for column in job.columns if column.name == job.weight)
    found = re.search(r",\s*(\d+)\s*\)", column.type)
    half = f"0.5 * pow(10, -{found.group(1) if found else 6})"
    weight, group = _q(column.name), _q(job.keys[0])
    relation = _relation(job)
    if n := _number(database, f"select count(*) from {relation} where {weight} < 0"):  # noqa: S608
        return f"{n} weights are negative"
    wrong = (
        f"select 1 from {relation} group by {group} "  # noqa: S608
        f"having abs(sum({weight}) - 1) > count(*) * {half}"
    )
    n = _number(database, f"select count(*) from ({wrong})")  # noqa: S608
    return f"the weights of {n} values of `{job.keys[0]}` do not add up to 1" if n else ""


def calendar_problem(job: TransformJob, database: Any) -> str:
    """Say which days of the calendar are missing, or nothing. The grain check finds doubles."""
    if job.calendar is None:
        return ""
    days = (date.fromisoformat(job.calendar.end) - date.fromisoformat(job.calendar.start)).days + 1
    day = _q(job.grain[0])
    query = (
        f"select count(distinct {day}) from {_relation(job)} "  # noqa: S608
        f"where {day} between date '{job.calendar.start}' and date '{job.calendar.end}'"
    )
    have = _number(database, query)
    if have != days:
        return f"{have} of the {days} days"
    return ""


def _number(database: Any, sql: str) -> int:
    return int(database.query(sql, max_rows=1).rows[0][0])


def _plain(text: str) -> str:
    return "".join(text.upper().split())


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _relation(job: TransformJob) -> str:
    return f"{_q(job.schema_name)}.{_q(job.name)}"
