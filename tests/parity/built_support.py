"""What `harness verify` built for a migration, read straight from the sandbox.

Parity compares some months and some columns. The tests of the telco migrations compare the whole
relation with the demo estate, for both transform bindings, and look for full phone numbers.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

import duckdb
from root_migrations import Root
from root_support import Fresh, manifest_of
from verify_support import TARGET

type Row = dict[str, Any]

# A full number of the demo estate: a prefix of `data_telco.py` and five digits (84001000001).
FULL_NUMBER = r"(^|[^0-9])840(010|011|020|098|099)[0-9]{5}([^0-9]|$)"


def table_of(root: Root, contract: str) -> str:
    """The relation name of the transform of the manifest that writes a contract."""
    project, manifest = manifest_of(root)
    specs = [project.artifacts[path].data for path in manifest.data.get("transforms") or []]
    names = [str(s["output"]["name"]) for s in specs if s["output"]["contract"] == contract]
    assert len(names) == 1, f"{root.id} has {len(names)} transforms that write {contract}"
    return names[0]


def open_target(fresh: Fresh) -> duckdb.DuckDBPyConnection:
    """The database that the fresh verify wrote."""
    assert fresh.done.code in (0, 1), fresh.done.text[:3000]
    return duckdb.connect(str(fresh.project.root / TARGET), read_only=True)


def built_rows(
    fresh: Fresh, root: Root, binding: str, contract: str, columns: Sequence[str]
) -> list[Row]:
    """Every row that one transform binding built for a contract, sorted."""
    table = table_of(root, contract)
    prefix = f"sbx_{root.id.lower().replace('-', '_')}_{binding}_"
    with open_target(fresh) as connection:
        schemas = connection.execute(
            "select table_schema from information_schema.tables"
            " where starts_with(table_schema, ?) and table_name = ?",
            [prefix, table],
        ).fetchall()
        assert len(schemas) == 1, f"{table} is in {len(schemas)} schemas of {prefix}"
        picked = ", ".join(f'"{column}"' for column in columns)
        found = connection.execute(
            f'select {picked} from "{schemas[0][0]}"."{table}" order by all'  # noqa: S608
        ).fetchall()
    return [dict(zip(columns, map(plain, row), strict=True)) for row in found]


def plain(value: Any) -> Any:
    """A value without what a type adds: scale, zone and the noise of a float."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return round(Decimal(str(value)), 6).normalize()
    if isinstance(value, Decimal):
        return value.normalize()
    if isinstance(value, dt.datetime) and value.tzinfo is not None:
        return value.astimezone(dt.UTC).replace(tzinfo=None)
    return value


def assert_same_rows(
    found: Iterable[Mapping[str, Any]],
    wanted: Iterable[Mapping[str, Any]],
    columns: Sequence[str],
) -> None:
    """The same rows, each once. The message shows the first differences, not 50 000 rows."""
    mine, theirs = (
        [tuple(plain(row[column]) for column in columns) for row in rows]
        for rows in (found, wanted)
    )
    assert theirs, "nothing to compare with"
    assert len(set(mine)) == len(mine), "a row is there twice"
    extra, missing = set(mine) - set(theirs), set(theirs) - set(mine)
    first = [sorted(rows, key=repr)[:5] for rows in (extra, missing)]
    assert not extra and not missing, (
        f"{columns}: {len(extra)} rows too many, as {first[0]}; {len(missing)} missing, {first[1]}"
    )
    assert len(mine) == len(theirs)


def relations_with_full_numbers(fresh: Fresh, root: Root) -> set[str]:
    """`schema.table` of every relation of the sandbox that holds a full phone number."""
    prefix = f"sbx_{root.id.lower().replace('-', '_')}_"
    found = set()
    with open_target(fresh) as connection:
        columns = connection.execute(
            "select table_schema, table_name, list(column_name) from information_schema.columns"
            " where starts_with(table_schema, ?) group by all order by all",
            [prefix],
        ).fetchall()
        assert columns, f"no relation in {prefix}*"
        for schema, table, names in columns:
            test = " or ".join(
                f"""regexp_matches(cast("{name}" as varchar), '{FULL_NUMBER}')""" for name in names
            )
            row = connection.execute(
                f'select count(*) from "{schema}"."{table}" where {test}'  # noqa: S608
            ).fetchone()
            if row and row[0]:
                found.add(f"{schema}.{table}")
    return found


def assert_no_full_number_after_landing(fresh: Fresh, root: Root) -> None:
    """Only landing holds the full number, and it does: otherwise the pattern found nothing."""
    found = relations_with_full_numbers(fresh, root)
    landing = {name for name in found if "landing" in name.partition(".")[0]}
    assert landing, "the pattern of a phone number no longer fits the demo estate"
    assert found - landing == set()
