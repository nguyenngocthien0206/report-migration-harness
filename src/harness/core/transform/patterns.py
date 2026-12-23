"""What each modeling pattern of SPEC 32 means for a job, settled before any binding sees it.

The patterns that keep rows between runs come down to two shapes, `Upsert` and `History`, so a
binding renders shapes and never decides what a pattern means.
"""

from __future__ import annotations

from harness.core.artifacts.transform import TransformSpec
from harness.core.transform.models import CalendarRange, History, TransformJob, Upsert
from harness.errors import ConfigError

# A `snapshot` names no such columns in SPEC 32, so they are fixed here (Q-092).
SNAPSHOT_FROM, SNAPSHOT_TO = "valid_from", "valid_to"


def upsert_of(spec: TransformSpec) -> Upsert | None:
    """Return how a run changes a relation with one row per key, if the pattern has one."""
    if spec.pattern in ("dimension_scd0", "dimension_scd1"):
        return Upsert(key=tuple(spec.natural_key or ()), update=spec.pattern == "dimension_scd1")
    if spec.pattern == "fact_accumulating_snapshot":
        return Upsert(key=tuple(spec.grain), update=True, keep=tuple(spec.milestones or ()))
    return None


def history_of(spec: TransformSpec) -> History | None:
    """Return how a run changes a relation that keeps versions, if the pattern has them."""
    if spec.pattern == "dimension_scd2":
        return History(
            key=tuple(spec.natural_key or ()),
            strategy="check",
            compare=tuple(spec.tracked_columns or ()),
            valid_from=str(spec.valid_from),
            valid_to=str(spec.valid_to),
            is_current=spec.is_current,
            close_missing=spec.hard_deletes == "close",
        )
    if spec.pattern == "snapshot":
        return History(
            key=tuple(spec.unique_key or ()),
            strategy=spec.strategy or "check",
            compare=tuple(spec.check_columns or ()),
            updated_at=spec.updated_at,
            valid_from=SNAPSHOT_FROM,
            valid_to=SNAPSHOT_TO,
        )
    return None


def calendar_of(spec: TransformSpec) -> CalendarRange | None:
    """Return the days of a calendar."""
    if spec.pattern != "calendar":
        return None
    return CalendarRange(start=str(spec.start), end=str(spec.end))


def check_pattern(job: TransformJob) -> None:
    """Refuse a job whose declared fields do not fit its pattern (SPEC 32)."""
    if job.pattern == "fact_transaction":
        for key in job.keys:
            # TRF-007: a missing member gets the unknown member key, so a key is never null.
            _required(job, "keys", key)
    if job.upsert is not None:
        _check_upsert(job, job.upsert)
    if job.history is not None:
        _check_history(job, job.history)
    if job.pattern == "bridge":
        _check_bridge(job)


def _check_upsert(job: TransformJob, state: Upsert) -> None:
    label = "grain" if job.pattern == "fact_accumulating_snapshot" else "natural_key"
    for name in state.key:
        _required(job, label, name)
    if set(job.grain) != set(state.key):
        raise ConfigError(f"{job.id}: the grain of `{job.pattern}` is its `{label}`.")
    for name in state.keep:
        if _kind(job, "milestones", name) not in ("date", "timestamp"):
            raise ConfigError(f"{job.id}: the milestone `{name}` must be a date or a timestamp.")
        if name in state.key:
            raise ConfigError(f"{job.id}: the milestone `{name}` is part of the grain.")


def _check_history(job: TransformJob, state: History) -> None:
    label = "natural_key" if job.pattern == "dimension_scd2" else "unique_key"
    for name in state.managed:
        wanted = "boolean" if name == state.is_current else "timestamp"
        if _kind(job, f"`{job.pattern}`", name) != wanted:
            raise ConfigError(f"{job.id}: `{name}` must be a {wanted} in the contract.")
    if len(set(state.managed)) != len(state.managed):
        raise ConfigError(f"{job.id}: the validity columns must have different names.")
    if not next(column.nullable for column in job.columns if column.name == state.valid_to):
        raise ConfigError(f"{job.id}: `{state.valid_to}` is null in open versions: not required.")
    for name in (*state.key, *([state.updated_at] if state.updated_at else [])):
        _required(job, label if name in state.key else "updated_at", name)
    if state.updated_at and _kind(job, "updated_at", state.updated_at) != "timestamp":
        raise ConfigError(f"{job.id}: `updated_at` must name a timestamp.")
    for name in state.compare:
        _kind(job, "tracked_columns" if state.is_current else "check_columns", name)
    if both := set(state.managed) & {*state.key, *state.compare, str(state.updated_at)}:
        raise ConfigError(f"{job.id}: the pattern writes `{sorted(both)[0]}`; the SQL cannot.")
    if both := set(state.key) & set(state.compare):
        raise ConfigError(f"{job.id}: the key column `{sorted(both)[0]}` never changes.")
    if set(job.grain) != {*state.key, state.valid_from}:
        names = ", ".join((*state.key, state.valid_from))
        raise ConfigError(f"{job.id}: the grain of `{job.pattern}` is {names}.")


def _check_bridge(job: TransformJob) -> None:
    if len(job.keys) < 2:
        raise ConfigError(f"{job.id}: a bridge joins two keys or more; `keys` names one.")
    for name in job.keys:
        _required(job, "keys", name)
    if set(job.grain) != set(job.keys):
        raise ConfigError(f"{job.id}: the grain of a bridge is its `keys`.")
    _required(job, "weight", str(job.weight))
    if _kind(job, "weight", str(job.weight)) != "number":
        raise ConfigError(f"{job.id}: the weight `{job.weight}` must be a number.")


def _kind(job: TransformJob, label: str, name: str) -> str:
    """Return the kind of an output column, or say which field names no such column."""
    for column in job.columns:
        if column.name == name:
            return column.kind
    raise ConfigError(f"{job.id}: `{label.strip('`')}` names `{name}`, which is no output column.")


def _required(job: TransformJob, label: str, name: str) -> None:
    _kind(job, label, name)
    if name not in job.required:
        raise ConfigError(f"{job.id}: `{label}` names `{name}`, no required output column.")
