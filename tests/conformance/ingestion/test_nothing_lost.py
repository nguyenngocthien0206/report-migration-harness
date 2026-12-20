"""Nothing may get lost while the run says that all is well.

Each test is a way in which a run once could drop or invent values with a green L0.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import duckdb
import pytest
from estate_project import Project, create, demo_api
from ingestion_support import (
    COLUMNS,
    SALES,
    SPEND,
    TARGET,
    TOUCH,
    edit_column,
    error_text,
    failed_checks,
    full_bindings,
    ingest,
    relation,
    sales_rows,
    set_load,
    set_policy,
    set_source,
    spec_file,
    spend_rows,
    touch_rows,
    unchanged,
)

from estate.sources import DROPS
from harness.core.config import load_config
from harness.core.ingestion.run import run_ingestion
from harness.core.project import Project as HarnessProject
from harness.core.registry import load as load_binding
from harness.interfaces import ExecResult

DATABASES, FILES, APIS = (full_bindings(kind) for kind in ("database", "file", "api"))
KINDS = {"database": SALES, "file": SPEND, "api": TOUCH}
EVERY = [(kind, binding) for kind in KINDS for binding in full_bindings(kind)]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("nothing_lost") / "pristine")


# --- landing is the only memory -------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "binding"), EVERY)
def test_a_dropped_landing_table_loads_again(pristine: Project, kind: str, binding: str) -> None:
    """Messages of the harness say "drop the table and load it again", so that has to work."""
    spec = KINDS[kind]
    project = pristine.copy(pristine.root.with_name(f"drop-{kind}-{binding}"))
    expected = {SALES: sales_rows, SPEND: spend_rows, TOUCH: touch_rows}[spec](project)
    with demo_api(project):
        first = ingest(project, spec, binding)
        with duckdb.connect(str(project.root / TARGET)) as connection:
            connection.execute(f"drop table {relation(project, spec, binding, kind)}")
        again = ingest(project, spec, binding)
        third = ingest(project, spec, binding)
    assert (first.rows, again.rows, third.rows) == (len(expected), len(expected), 0)
    assert again.table.only(COLUMNS[spec]) == expected
    assert again.done.data["reconciliation"]["checks"]


@pytest.mark.parametrize(("first", "second"), [DATABASES[:2], DATABASES[1::-1]])
def test_another_preferred_binding_says_what_to_do(
    pristine: Project, first: str, second: str
) -> None:
    project = pristine.copy(pristine.root.with_name(f"switch-{first}"))

    def prefer(*names: str) -> None:
        def change(config: Any) -> None:
            config["bindings"]["ingestion"]["database"]["default"] = list(names)

        project.edit("harness.yaml", change)

    prefer(first, second)
    project.json("ingest", "run", SALES).ok()
    prefer(second, first)
    done = project.json("ingest", "run", SALES)
    assert done.code == 1, done.text
    for word in (f"`{second}`", "Drop the table"):
        assert word in done.data["error"]["message"]


# --- L0 knows what the source had before the load -------------------------------------------------


@pytest.mark.parametrize("binding", DATABASES)
def test_l0_is_red_when_a_binding_loads_nothing(
    pristine: Project, binding: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All new rows are above the last cursor value, so landing alone cannot show the gap."""
    project = pristine.copy(pristine.root.with_name(f"idle-{binding}"))
    ingest(project, SALES, binding).done.ok()
    project.sql(
        "insert into dbo.SalesOrder by name select * replace (OrderID + 500000 as OrderID,"
        " timestamp '2026-12-01 08:00:00' as ModifiedAt) from dbo.SalesOrder where OrderID <= 10"
    )
    factory: Any = load_binding("ingestion", binding)
    monkeypatch.setattr(factory, "execute", lambda *_: ExecResult(success=True, rows=0))
    report = run_ingestion(
        HarnessProject.load(project.root),
        load_config(project.root, {}),
        {},
        SALES,
        binding=binding,
    )
    assert not report.reconciled
    checks = {item.check: (item.source, item.landing) for item in report.checks if not item.scope}
    assert checks["row_count"] == (2350, 2340)
    (cursor,) = [item for item in report.checks if item.check == "max_cursor"]
    assert cursor.source == dt.datetime(2026, 12, 1, 8)
    assert cursor.landing < cursor.source


# --- times, versions and gained columns -----------------------------------------------------------


@pytest.mark.parametrize("policy", ["allow", "ignore"])
@pytest.mark.parametrize("binding", DATABASES)
def test_an_offset_never_comes_or_goes_in_silence(
    pristine: Project, binding: str, policy: str
) -> None:
    """10:00 with an offset is stored as 03:00 UTC, and without one as 10:00."""
    project = pristine.copy(pristine.root.with_name(f"zone-{binding}-{policy}"))
    before = ingest(project, SALES, binding)
    set_policy(project, SALES, type_change=policy)
    project.sql(
        "alter table dbo.SalesOrder alter OrderDate type timestamptz",
        "update dbo.SalesOrder set ModifiedAt = timestamp '2026-12-01 08:00:00' where OrderID = 1",
    )
    load = ingest(project, SALES, binding)
    error_text(load, "OrderDate", "offset")
    unchanged(before, load)


@pytest.mark.parametrize("binding", FILES)
def test_a_corrected_file_with_the_same_keys_is_red(pristine: Project, binding: str) -> None:
    """`file_key: [name, checksum]` keeps both versions. The keys show that the sums are double."""
    project = pristine.copy(pristine.root.with_name(f"versions-{binding}"))
    for path in sorted((project.root / DROPS).glob("*"))[3:]:
        path.unlink()
    set_source(project, SPEND, file_key=["name", "checksum"])
    ingest(project, SPEND, binding).done.ok()
    path = sorted((project.root / DROPS).glob("*"))[-1]
    path.write_text(
        f"{path.read_text(encoding='utf-8').rstrip()}\n2026-07-10,CPX,1.00,1,1\n", encoding="utf-8"
    )
    load = ingest(project, SPEND, binding)
    assert load.done.code == 1, load.done.text
    quality = {item["check"]: item["passed"] for item in load.done.data["quality"]}
    assert quality["pk_unique"] is False
    assert any("older versions" in warning for warning in load.done.data["warnings"])


@pytest.mark.parametrize("binding", DATABASES)
def test_append_does_not_repeat_rows_when_the_source_gains_a_column(
    pristine: Project, binding: str
) -> None:
    """The last rows come again and have a value now. Appending them would count them twice."""
    project = pristine.copy(pristine.root.with_name(f"append-{binding}"))
    set_load(project, SALES, strategy="append", primary_key=None)
    project.edit(
        spec_file(SALES), lambda data: data.update(quality_on_land=["row_count_vs_source"])
    )
    set_policy(project, SALES, add_columns="allow")
    ingest(project, SALES, binding).done.ok()
    project.sql("alter table dbo.SalesOrder add column SalesChannel varchar default 'WEB'")
    for count in (0, 0, 1, 0):
        if count:
            project.sql(
                "insert into dbo.SalesOrder by name select * replace (900001 as OrderID,"
                " timestamp '2026-12-01 08:00:00' as ModifiedAt) from dbo.SalesOrder"
                " where OrderID = 1"
            )
        load = ingest(project, SALES, binding)
        assert load.done.data["rows"]["loaded"] == count
        assert load.landing is not None
        assert load.landing.only(COLUMNS[SALES]) == sales_rows(project)
        # The old rows have no value in landing. L0 says so instead of hiding it.
        assert load.done.code == 1, load.done.text
        assert failed_checks(load) == [("checksum", "sales_channel")]
    assert load.landing is not None
    filled = [row["order_id"] for row in load.landing.rows if row["sales_channel"]]
    assert filled == [900_001]


@pytest.mark.parametrize("binding", DATABASES)
def test_a_cursor_finer_than_landing_keeps_l0_green(pristine: Project, binding: str) -> None:
    """`datetime2(7)` has 100 ns, and landing microseconds."""
    project = pristine.copy(pristine.root.with_name(f"fine-{binding}"))
    edit_column(
        project,
        "sys.sales.sales_order",
        "ModifiedAt",
        lambda column: column.update(physicalType="timestamp_ns"),
    )
    project.sql(
        "alter table dbo.SalesOrder alter ModifiedAt type timestamp_ns",
        "update dbo.SalesOrder set ModifiedAt = '2026-12-01 08:00:00.1234567'::timestamp_ns"
        " where OrderID = 1",
    )
    assert ingest(project, SALES, binding).rows == 2340
    assert ingest(project, SALES, binding).rows == 0


@pytest.mark.parametrize("binding", DATABASES)
def test_an_override_rounds_a_float_and_says_so(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"float-{binding}"))
    project.sql(
        "alter table dbo.SalesOrder alter AmountVND type double",
        "update dbo.SalesOrder set AmountVND = OrderID / 3.0",
    )
    edit_column(
        project,
        "sys.sales.sales_order",
        "AmountVND",
        lambda column: column.update(physicalType="double"),
    )
    error_text(ingest(project, SALES, binding), "amount_vnd", "decimals")
    set_load(project, SALES, type_overrides={"AmountVND": "decimal(38,12)"})
    load = ingest(project, SALES, binding)
    amounts = {row["order_id"]: str(row["amount_vnd"]) for row in load.table.rows}
    assert amounts[1] == "0.333333333333"
    assert any("12 decimals" in warning for warning in load.done.data["warnings"])
