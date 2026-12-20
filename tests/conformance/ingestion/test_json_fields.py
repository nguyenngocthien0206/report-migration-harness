"""JSON leaves out what is empty, so a missing field is null. A new field can be anywhere."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from estate_project import TOKEN, Project, create
from ingestion_support import (
    COLUMNS,
    SPEND,
    TOUCH,
    Row,
    edit_column,
    error_text,
    failed_checks,
    full_bindings,
    ingest,
    set_policy,
    set_source,
    unchanged,
)
from paged_api import SIZE, PagedApi, landed, paged_project, records, serving

from estate.sources import DROPS

FILES, APIS = (full_bindings(kind) for kind in ("file", "api"))


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("json_fields") / "pristine")


def without_campaign(record: Row) -> Row:
    return {name: value for name, value in record.items() if name != "campaign_id"}


@pytest.mark.parametrize("policy", ["allow", "fail"])
@pytest.mark.parametrize("binding", APIS)
def test_a_field_that_is_missing_on_the_first_page_only(
    pristine: Project, binding: str, policy: str
) -> None:
    rows = records(pristine, 2 * SIZE)
    rows = [without_campaign(row) for row in rows[:SIZE]] + [
        row | {"campaign_id": 3} for row in rows[SIZE:]
    ]
    api = PagedApi("cursor", rows, TOKEN)
    with serving(api):
        project = paged_project(pristine, f"first-page-{binding}-{policy}", api, incremental=False)
        set_policy(project, TOUCH, drop_columns=policy)
        load = ingest(project, TOUCH, binding)
    campaigns = [row["campaign_id"] for row in load.table.rows]
    assert (campaigns.count(3), campaigns.count(None)) == (SIZE, SIZE)
    assert load.done.data["schema_changes"] == []
    assert load.done.data["warnings"] == []


@pytest.mark.parametrize("binding", APIS)
def test_one_new_record_without_an_optional_field(pristine: Project, binding: str) -> None:
    """With the policies of the committed spec, where a lost column stops the run."""
    rows = sorted(records(pristine, 5), key=lambda row: str(row["touched_at"]))
    # The last one comes again with the next run, so it lacks the field too.
    api = PagedApi("cursor", [*rows[:-1], without_campaign(rows[-1])], TOKEN)
    with serving(api):
        project = paged_project(pristine, f"sparse-{binding}", api, incremental=True)
        ingest(project, TOUCH, binding).done.ok()
        record = without_campaign(api.rows[-1]) | {
            "touchpoint_id": 900_001,
            "touched_at": "2026-12-01T08:00:00+07:00",
        }
        api.rows = [*api.rows, record]
        load = ingest(project, TOUCH, binding)
    assert load.rows == 1
    (new,) = [row for row in load.table.rows if row["touchpoint_id"] == 900_001]
    assert new["campaign_id"] is None
    assert any("campaign_id" in warning for warning in load.done.data["warnings"])


@pytest.mark.parametrize("binding", APIS)
def test_l0_is_red_when_the_api_drops_a_field(pristine: Project, binding: str) -> None:
    """Landing still has the values, so this is no field that is empty now and then."""
    api = PagedApi("cursor", records(pristine, 5), TOKEN)
    api.rows = [row | {"campaign_id": 3} for row in api.rows]
    with serving(api):
        project = paged_project(pristine, f"gone-{binding}", api, incremental=True)
        ingest(project, TOUCH, binding).done.ok()
        newer = api.rows[-1] | {
            "touchpoint_id": 900_001,
            "touched_at": "2026-12-01T08:00:00+07:00",
        }
        api.rows = [without_campaign(row) for row in [*api.rows, newer]]
        load = ingest(project, TOUCH, binding)
    assert load.done.code == 1, load.done.text
    assert failed_checks(load) == [("checksum", "campaign_id")]


@pytest.mark.parametrize("binding", APIS)
def test_a_new_field_on_a_later_page_is_loaded(pristine: Project, binding: str) -> None:
    rows = records(pristine, 2 * SIZE)
    rows[-1] = rows[-1] | {"device_type": "PHONE"}
    api = PagedApi("cursor", rows, TOKEN)
    with serving(api):
        project = paged_project(pristine, f"later-{binding}", api, incremental=True)
        set_policy(project, TOUCH, add_columns="allow")
        load = ingest(project, TOUCH, binding)
        # The newest record has the field. One more without it must not disturb L0.
        api.rows = [
            *api.rows,
            rows[0] | {"touchpoint_id": 900_001, "touched_at": "2026-12-01T08:00:00+07:00"},
        ]
        ingest(project, TOUCH, binding).done.ok()
        last = ingest(project, TOUCH, binding)
    assert [row["device_type"] for row in load.table.rows if row["device_type"]] == ["PHONE"]
    assert last.rows == 0
    assert last.table.only(COLUMNS[TOUCH]) == landed(
        [{k: v for k, v in row.items() if k != "device_type"} for row in api.rows]
    )


@pytest.mark.parametrize(
    ("declared", "text"),
    [
        ("timestamp with time zone", "2026-12-01T08:00:00"),
        ("timestamp", "2026-12-01T08:00:00+07:00"),
    ],
)
@pytest.mark.parametrize("binding", APIS)
def test_a_record_whose_offset_is_against_the_contract(
    pristine: Project, binding: str, declared: str, text: str
) -> None:
    """One without an offset among others in UTC would be 7 hours wrong, and nobody would know."""
    rows = records(pristine, 5)
    local = [row | {"touched_at": row["touched_at"][:19]} for row in rows]
    first = rows if "zone" in declared else local
    api = PagedApi("cursor", first, TOKEN)
    with serving(api):
        name = f"offset-{binding}-{len(declared)}"
        project = paged_project(pristine, name, api, incremental=False)
        edit_column(
            project,
            "sys.marketing.touchpoint",
            "touched_at",
            lambda column: column.update(physicalType=declared),
        )
        before = ingest(project, TOUCH, binding)
        assert before.rows == 5
        api.rows = [*first, first[-1] | {"touchpoint_id": 900_001, "touched_at": text}]
        load = ingest(project, TOUCH, binding)
    error_text(load, "touched_at", "offset")
    unchanged(before, load)


def json_lines(project: Project, count: int) -> list[Row]:
    """Turn the ad spend spec to JSON lines, and return records for it."""
    set_source(project, SPEND, format="jsonl", pattern="*.jsonl", options={})
    set_policy(project, SPEND)
    start = dt.date(2020, 1, 1)
    return [
        {
            "spend_date": str(start + dt.timedelta(days=number // 100)),
            "campaign_code": f"C{number % 100}",
            "spend_usd": 1.5,
            "impressions": 1,
            "clicks": 1,
        }
        for number in range(count)
    ]


def write_lines(project: Project, name: str, rows: list[Row]) -> None:
    text = "".join(f"{json.dumps(row)}\n" for row in rows)
    (project.root / DROPS / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("binding", FILES)
def test_a_new_field_far_down_in_a_file(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"far-{binding}"))
    rows = json_lines(project, 10_050)
    rows[-1]["device_type"] = "PHONE"
    write_lines(project, "a.jsonl", rows)
    load = ingest(project, SPEND, binding)
    error_text(load, "device_type")
    assert not (load.landing and load.landing.rows)


@pytest.mark.parametrize("binding", FILES)
def test_a_json_file_without_an_optional_field(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"json-{binding}"))
    for contract in ("sys.marketing.ad_spend_file", "land.marketing.ad_spend"):
        edit_column(project, contract, "clicks", lambda column: column.update(required=False))
    rows = json_lines(project, 4)
    write_lines(project, "a.jsonl", rows[:2])
    write_lines(
        project, "b.jsonl", [{k: v for k, v in r.items() if k != "clicks"} for r in rows[2:]]
    )
    load = ingest(project, SPEND, binding)
    assert [
        row["clicks"] for row in load.table.only(["spend_date", "campaign_code", "clicks"])
    ] == [
        1,
        1,
        None,
        None,
    ]
    assert load.done.data["schema_changes"] == []
