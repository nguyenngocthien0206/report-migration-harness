"""The dbt models and snapshots of a job, as text (see `binding.py`)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from harness.bindings.transform.sql_text import in_window, quote, relation, typed_select
from harness.core.transform.models import History, TransformJob, Upsert

# Strategies of dbt-duckdb for those of the spec. `insert_overwrite` has none of its own (Q-040).
STRATEGIES = {"merge": "merge", "append": "append", "insert_overwrite": "delete+insert"}


# dbt joins a list of keys with `|`, so ("A|B", "C") and ("A", "B|C") would share an id.
KEY = "harness_key"


def source_name(job: TransformJob) -> str:
    """Name of the ephemeral model that a snapshot reads."""
    return f"{job.name}__source"


def history_name(job: TransformJob) -> str:
    """Name of the snapshot of a history."""
    return f"{job.name}__history"


def model_sql(job: TransformJob, models: dict[str, str]) -> str:
    """Return the model: its config, its inputs as `ref` or `source`, and the typed SELECT."""
    config: dict[str, Any] = {
        "materialized": job.materialization,
        "schema": job.schema_name,
        "alias": job.name,
    }
    window = job.incremental
    if window is not None:
        config["incremental_strategy"] = STRATEGIES[window.strategy]
        config["on_schema_change"] = "fail"
        if window.unique_key:
            config["unique_key"] = list(window.unique_key)
    if job.upsert is not None:
        config["materialized"] = "incremental"
        config["incremental_strategy"] = "merge" if job.upsert.update else "append"
        config["on_schema_change"] = "fail"
        if job.upsert.update:
            config["unique_key"] = list(job.upsert.key)
    tags = job.binding_hints.get("dbt", {}).get("tags") if job.binding_hints else None
    if isinstance(tags, list):
        config["tags"] = [str(tag) for tag in tags]
    settings = ", ".join(f"{key}={json.dumps(value)}" for key, value in config.items())
    lines = [f"{{{{ config({settings}) }}}}"]
    if job.history is not None:
        return "\n".join([*lines, _history_rows(job, job.history)]) + "\n"
    lines += _inputs(job, models)
    if job.upsert is not None:
        return "\n".join([*lines, *_upsert_rows(job, job.upsert)]) + "\n"
    lines.append(f"select * from (\n{typed_select(job, job.query)}\n) as harness_rows")
    if window is not None:
        lines.append("{% if is_incremental() %}")
        lines.append(f"where {in_window(window, '{{ this }}')}")
        lines.append("{% endif %}")
    return "\n".join(lines) + "\n"


def source_sql(job: TransformJob, models: dict[str, str]) -> str:
    """Return the ephemeral model that a snapshot reads: the typed SELECT."""
    key = f", {_joined_key(job)} as {KEY}" if len(job.state_key) > 1 else ""
    rows = f"select *{key} from (\n{typed_select(job, job.query)}\n) as harness_rows"
    return "\n".join(['{{ config(materialized="ephemeral") }}', *_inputs(job, models), rows]) + "\n"


def _joined_key(job: TransformJob) -> str:
    parts = ", ".join(f"cast({quote(name)} as varchar)" for name in job.state_key)
    return f"cast(to_json([{parts}]) as varchar)"


def restore_sql(job: TransformJob, state: History) -> str:
    """Return the script that makes the snapshot table again from the relation of the contract.

    That relation is the only record of the history. Another binding may have written it since, or
    a run may have stopped between the snapshot and the relation, so what the snapshot table holds
    is never trusted. Its columns, their order and the id are those of dbt (docs/REFERENCES.md).
    """
    many = len(state.key) > 1
    key = _joined_key(job) if many else f"cast({quote(state.key[0])} as varchar)"
    start, end = quote(state.valid_from), quote(state.valid_to)
    columns = [
        *(quote(column.name) for column in job.selected),
        *([f"{key} as {KEY}"] if many else []),
        f"md5({key} || '|' || cast({start} as varchar)) as dbt_scd_id",
        f"{start} as dbt_updated_at",
        start,
        end,
    ]
    return (
        f"create or replace table {relation(job.schema_name, history_name(job))} as\n"
        f"select\n    {', '.join(columns)}\nfrom {relation(job.schema_name, job.name)};\n"
    )


def snapshot_properties(job: TransformJob, state: History) -> dict[str, Any]:
    """Return the YAML that defines the snapshot."""
    config: dict[str, Any] = {
        "schema": job.schema_name,
        "alias": history_name(job),
        "unique_key": KEY if len(state.key) > 1 else state.key[0],
        "strategy": state.strategy,
        "hard_deletes": "invalidate" if state.close_missing else "ignore",
        "snapshot_meta_column_names": {
            "dbt_valid_from": state.valid_from,
            "dbt_valid_to": state.valid_to,
        },
    }
    if state.updated_at is not None:
        config["updated_at"] = state.updated_at
    else:
        config["check_cols"] = list(state.compare)
    entry = {
        "name": history_name(job),
        "relation": f"ref('{source_name(job)}')",
        "config": config,
    }
    return {"version": 2, "snapshots": [entry]}


def _history_rows(job: TransformJob, state: History) -> str:
    """Return the columns of the contract from the snapshot."""
    columns = ",\n    ".join(
        f"{quote(state.valid_to)} is null as {quote(column.name)}"
        if column.name == state.is_current
        else f"cast({quote(column.name)} as {column.type}) as {quote(column.name)}"
        for column in job.columns
    )
    return f"select\n    {columns}\nfrom {{{{ ref('{history_name(job)}') }}}}"


def _upsert_rows(job: TransformJob, state: Upsert) -> list[str]:
    """Return the typed SELECT, against the rows that are there when the model is incremental."""
    rows = f"(\n{typed_select(job, job.query)}\n) as harness_rows"
    same = " and ".join(
        f"harness_old.{quote(key)} = harness_rows.{quote(key)}" for key in state.key
    )
    if not state.update:
        return [
            f"select * from {rows}",
            "{% if is_incremental() %}",
            f"where not exists (select 1 from {{{{ this }}}} as harness_old where {same})",
            "{% endif %}",
        ]
    if not state.keep:
        return [f"select * from {rows}"]
    columns = ",\n    ".join(
        f"coalesce(harness_rows.{name}, harness_old.{name}) as {name}"
        if column.name in state.keep
        else f"harness_rows.{name}"
        for column in job.columns
        for name in (quote(column.name),)
    )
    return [
        "{% if is_incremental() %}",
        f"select\n    {columns}\nfrom {rows}",
        f"left join {{{{ this }}}} as harness_old on {same}",
        "{% else %}",
        f"select * from {rows}",
        "{% endif %}",
    ]


def _inputs(job: TransformJob, models: dict[str, str]) -> list[str]:
    """Return the CTEs that give every input its alias."""
    ctes = []
    for item in job.inputs:
        if item.transform in models:
            source = f"{{{{ ref('{models[item.transform]}') }}}}"
        else:
            source = f"{{{{ source('{item.schema_name}', '{item.name}') }}}}"
        ctes.append(f"{quote(item.alias)} as (select * from {source})")
    return ["with " + ",\n".join(ctes)] if ctes else []


def seed_csv(job: TransformJob) -> str:
    """Return the rows of a reference table as the CSV that dbt loads. An empty cell is a null.

    DuckDB guesses the quote and the comment character of the file from its content, so every value
    is in double quotes: a cell such as `#1` or `'A'` leaves nothing to guess (docs/REFERENCES.md).
    """
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n", quoting=csv.QUOTE_NOTNULL)
    writer.writerow([column.name for column in job.columns])
    writer.writerows(job.rows or ())
    return text.getvalue()


def seed_properties(job: TransformJob) -> dict[str, Any]:
    """Return the YAML of a seed: where it goes, and the type of every column."""
    config = {
        "schema": job.schema_name,
        "alias": job.name,
        "delimiter": ",",
        "quote_columns": True,
        # Without it dbt only empties the table, so a changed column would stay as it was.
        "full_refresh": True,
        "column_types": {column.name: column.type for column in job.columns},
    }
    columns: list[dict[str, Any]] = [
        {"name": column.name, **({} if column.nullable else {"data_tests": ["not_null"]})}
        for column in job.columns
    ]
    entry = {
        "name": job.name,
        "description": job.description,
        "config": config,
        "columns": columns,
    }
    return {"version": 2, "seeds": [entry]}
