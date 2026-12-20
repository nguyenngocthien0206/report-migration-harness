"""Options of a spec and sources that the other files do not use, again with every binding."""

from __future__ import annotations

import itertools
import json
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from estate_project import TOKEN, Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SALES,
    SPEND,
    TOUCH,
    Load,
    drops,
    edit_column,
    error_text,
    full_bindings,
    ingest,
    sales_rows,
    set_load,
    set_policy,
    set_source,
    spend_rows,
)
from paged_api import SIZE, PagedApi, landed, paged_project, records, serving

DATABASES, FILES, APIS = (full_bindings(kind) for kind in ("database", "file", "api"))


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("options") / "pristine")


# --- a database behind SQLAlchemy -----------------------------------------------------------------

# The demo stands in DuckDB files, which have readers of their own. Real servers go through
# SQLAlchemy, and SQLite is the one that needs no server.
TYPES = {
    "OrderID": "integer primary key",
    "OrderDate": "datetime not null",
    "RegionCode": "char(3) not null",
    "CustomerID": "integer not null",
    "AmountVND": "varchar(30) not null",  # SQLite has no exact decimals
    "Status": "char(1) not null",
    "ModifiedAt": "datetime not null",
    "IsDeleted": "integer not null",
}


def write_sqlite(path: Path, rows: list[dict[str, Any]]) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("drop table if exists SalesOrder")
        listed = ", ".join(f"{name} {kind}" for name, kind in TYPES.items())
        connection.execute(f"create table SalesOrder ({listed})")
        marks = ", ".join("?" * len(TYPES))
        connection.executemany(
            f"insert into SalesOrder values ({marks})",  # noqa: S608
            [[v if isinstance(v, int) else str(v) for v in row.values()] for row in rows],
        )
    connection.close()


@pytest.fixture(scope="module")
def through_sqlalchemy(pristine: Project) -> Results[str, tuple[Project, list[Load]]]:
    def run(binding: str) -> tuple[Project, list[Load]]:
        project = pristine.copy(pristine.root.with_name(f"sqlite-{binding}"))
        set_source(project, SALES, object={"schema": "main", "table": "SalesOrder"})
        # SQLite says `integer` for a flag and `varchar` for an amount. The values still fit.
        policy = {"add_columns": "fail", "type_change": "ignore", "drop_columns": "fail"}
        file = "ingestion/salesdb/sales_order.ingest.yaml"
        project.edit(file, lambda data: data.update(schema_evolution=policy))
        path = project.root / "source.sqlite"
        url = f"sqlite:///{path}"
        loads = []
        for mutate in (False, True, False):
            if mutate:
                project.mutate()
            write_sqlite(path, sales_rows(project))
            loads.append(ingest(project, SALES, binding, SALESDB_URL=url))
        return project, loads

    return parallel({binding: (lambda b=binding: run(b)) for binding in DATABASES})


@pytest.mark.parametrize("binding", DATABASES)
def test_a_server_behind_sqlalchemy(
    through_sqlalchemy: Results[str, tuple[Project, list[Load]]], binding: str
) -> None:
    project, loads = through_sqlalchemy[binding]
    assert [load.rows for load in loads] == [2340, 28, 0]
    assert all(load.done.data["reconciliation"]["passed"] for load in loads)
    assert loads[-1].table.only(COLUMNS[SALES]) == sales_rows(project)


# --- options --------------------------------------------------------------------------------------


@pytest.mark.parametrize("binding", DATABASES)
def test_type_overrides_give_the_landing_type(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"override-{binding}"))
    set_load(project, SALES, type_overrides={"AmountVND": "decimal(20,4)"})
    load = ingest(project, SALES, binding)
    assert load.table.columns["amount_vnd"] == ("DECIMAL(20,4)", False)
    assert load.table.only(COLUMNS[SALES]) == sales_rows(project)


@pytest.mark.parametrize("binding", FILES)
def test_name_and_checksum_keep_both_versions(pristine: Project, binding: str) -> None:
    """Here the keys differ. With the same keys the run is red: see `test_nothing_lost.py`."""
    project = pristine.copy(pristine.root.with_name(f"both-{binding}"))
    set_source(project, SPEND, file_key=["name", "checksum"])
    assert ingest(project, SPEND, binding).rows == 1325
    assert ingest(project, SPEND, binding).rows == 0
    path = list(drops(project).values())[-1]
    first = len(path.read_text(encoding="utf-8").splitlines()) - 1
    path.write_text(path.read_text(encoding="utf-8").replace("CP", "CQ"), encoding="utf-8")
    load = ingest(project, SPEND, binding)
    assert load.rows == first
    codes = {
        row["campaign_code"][:2] for row in load.table.rows if row["_source_file"] == path.name
    }
    assert codes == {"CP", "CQ"}
    assert len(load.table.rows) == len(spend_rows(project)) + first


@pytest.mark.parametrize("binding", APIS)
def test_a_rate_limit_is_kept(pristine: Project, binding: str) -> None:
    api = PagedApi("cursor", records(pristine, 3 * SIZE), TOKEN)
    with serving(api):
        project = paged_project(pristine, f"rate-{binding}", api, incremental=False)
        set_source(project, TOUCH, rate_limit={"requests": 2, "per_seconds": 1})
        assert ingest(project, TOUCH, binding).rows == 3 * SIZE
    times = [at for at, _, _ in api.seen]
    # The look before the load, the load and L0 each read all 3 pages and start anew. Within the
    # load: half a second.
    assert len(times) == 9
    gaps = [b - a for a, b in itertools.pairwise(times[3:6])]
    assert len(gaps) == 2
    assert min(gaps) >= 0.45


class ShortPages(PagedApi):
    """A server that never gives more than 7 records, whatever the client asks for."""

    def answer(self, path: str, authorization: str | None) -> Any:
        status, headers, body = super().answer(path, authorization)
        data = json.loads(body)
        if status == 200:
            data["result"]["items"] = data["result"]["items"][:7]
        return status, headers, json.dumps(data).encode()


@pytest.mark.parametrize("binding", APIS)
def test_offset_paging_counts_what_came_and_not_what_was_asked(
    pristine: Project, binding: str
) -> None:
    api = ShortPages("offset", records(pristine, 2 * SIZE), TOKEN)
    with serving(api):
        project = paged_project(pristine, f"short-{binding}", api, incremental=False)
        load = ingest(project, TOUCH, binding)
    assert load.rows == 2 * SIZE
    assert load.table.only(COLUMNS[TOUCH]) == landed(api.rows)


@pytest.mark.parametrize("binding", APIS)
def test_a_field_that_appears_on_a_later_page_stops_the_run_under_fail(
    pristine: Project, binding: str
) -> None:
    rows = records(pristine, 2 * SIZE)
    rows[-1] = rows[-1] | {"device_type": "PHONE"}
    api = PagedApi("cursor", rows, TOKEN)
    with serving(api):
        project = paged_project(pristine, f"later-{binding}", api, incremental=False)
        set_policy(project, TOUCH)
        load = ingest(project, TOUCH, binding)
    error_text(load, "device_type")
    assert load.landing is None or load.landing.rows == []


@pytest.mark.parametrize("binding", DATABASES)
def test_l0_shows_rows_without_a_cursor_value(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"null-{binding}"))
    for contract, name in (
        ("sys.sales.sales_order", "ModifiedAt"),
        ("land.sales.sales_order", "modified_at"),
    ):
        edit_column(project, contract, name, lambda column: column.update(required=False))
    project.sql(
        "alter table dbo.SalesOrder alter ModifiedAt drop not null",
        "update dbo.SalesOrder set ModifiedAt = null where OrderID in (1, 2)",
    )
    load = ingest(project, SALES, binding)
    assert load.done.code == 1, load.done.text
    (count,) = [
        item for item in load.done.data["reconciliation"]["checks"] if item["check"] == "row_count"
    ]
    assert (count["source"], count["landing"]) == (2340, 2338)
    assert load.landing is not None
    assert sum(row["amount_vnd"] for row in load.landing.rows) > Decimal(0)
