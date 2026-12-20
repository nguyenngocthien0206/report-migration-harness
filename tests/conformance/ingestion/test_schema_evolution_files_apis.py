"""Schema evolution of files and APIs: a new field, under each policy and in every binding."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from estate_project import TOKEN, Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SPEND,
    TOUCH,
    Load,
    edit_column,
    error_text,
    full_bindings,
    ingest,
    make_optional,
    own_columns,
    set_policy,
    unchanged,
)
from paged_api import PagedApi, paged_project, records, serving

from estate.sources import DROPS

POLICIES = ["allow", "ignore", "fail"]
TYPES = {"file": SPEND, "api": TOUCH}
PAIRS = [(kind, binding) for kind in TYPES for binding in full_bindings(kind)]
FILE = "adspend_2026-07-10.csv"
NEW = "device_type"


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    project = create(tmp_path_factory.mktemp("new_fields") / "pristine")
    for path in sorted((project.root / DROPS).glob("*"))[3:]:
        path.unlink()
    return project


def file_case(pristine: Project, name: str, binding: str, text: str, policy: str) -> list[Load]:
    """Three old files, then one with another header."""
    project = pristine.copy(pristine.root.with_name(name))
    set_policy(project, SPEND, add_columns=policy, drop_columns=policy)
    make_optional(project, SPEND, "clicks", "clicks")
    before = ingest(project, SPEND, binding)
    (project.root / DROPS / FILE).write_text(text, encoding="utf-8")
    return [before, ingest(project, SPEND, binding)]


def api_case(
    pristine: Project, name: str, binding: str, change: Callable[[PagedApi], None], policy: str
) -> list[Load]:
    """Five old records, then one of another shape."""
    api = PagedApi("cursor", records(pristine, 5), TOKEN)
    with serving(api):
        project = paged_project(pristine, name, api, incremental=True)
        set_policy(project, TOUCH, add_columns=policy, drop_columns=policy)
        before = ingest(project, TOUCH, binding)
        change(api)
        return [before, ingest(project, TOUCH, binding)]


def new_record(api: PagedApi) -> None:
    record = api.rows[-1] | {"touchpoint_id": 900_001, NEW: "tablet"}
    api.rows = [*api.rows, json.loads(json.dumps(record))]


NEW_FIELD = (
    f"spend_date,campaign_code,{NEW},spend_usd,impressions,clicks\n"
    "2026-07-10,CP003,tablet,10.50,100,5\n"
)


NO_CLICKS = "spend_date,campaign_code,spend_usd,impressions\n2026-07-10,CP003,10.50,100\n"


def sparse_records(api: PagedApi) -> None:
    record = {k: v for k, v in api.rows[-1].items() if k != "campaign_id"}
    api.rows = [
        *api.rows,
        record | {"touchpoint_id": 900_001},
        record | {"touchpoint_id": 900_002, "campaign_id": 3},
    ]


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Results[tuple[str, str, str], list[Load]]:
    def run(kind: str, binding: str, policy: str) -> list[Load]:
        name = f"{kind}-{binding}-{policy}"
        if kind.startswith("file"):
            text = NEW_FIELD if kind == "file" else NO_CLICKS
            return file_case(pristine, name, binding, text, policy)
        change = new_record if kind == "api" else sparse_records
        return api_case(pristine, name, binding, change, policy)

    keys = [(kind, binding, policy) for kind, binding in PAIRS for policy in POLICIES]
    keys += [("file-drop", b, policy) for b in full_bindings("file") for policy in POLICIES]
    keys += [("api-sparse", b, "fail") for b in full_bindings("api")]
    return parallel({key: (lambda key=key: run(*key)) for key in keys})


@pytest.mark.parametrize(("kind", "binding"), PAIRS)
def test_allow_loads_a_new_field(
    outcomes: Results[tuple[str, str, str], list[Load]], kind: str, binding: str
) -> None:
    _, load = outcomes[kind, binding, "allow"]
    assert load.rows == 1
    assert load.table.columns[NEW] == ("VARCHAR", True)
    values = [row[NEW] for row in load.table.rows]
    assert sorted(filter(None, values)) == ["tablet"]
    (change,) = load.done.data["schema_changes"]
    assert (change["change"], change["column"]) == ("add_columns", NEW)


@pytest.mark.parametrize(("kind", "binding"), PAIRS)
def test_ignore_leaves_a_new_field_out(
    outcomes: Results[tuple[str, str, str], list[Load]], kind: str, binding: str
) -> None:
    _, load = outcomes[kind, binding, "ignore"]
    assert load.rows == 1
    names = load.table.columns.keys() - own_columns(binding)
    assert names == COLUMNS[TYPES[kind]].keys()
    assert any(NEW in warning for warning in load.done.data["warnings"])
    if kind == "file":
        (row,) = [row for row in load.table.rows if row["_source_file"] == FILE]
        # Found by name: the new field stands in the middle of the line.
        assert (str(row["spend_usd"]), row["impressions"], row["clicks"]) == ("10.50", 100, 5)


@pytest.mark.parametrize(("kind", "binding"), PAIRS)
def test_fail_stops_at_a_new_field(
    outcomes: Results[tuple[str, str, str], list[Load]], kind: str, binding: str
) -> None:
    before, load = outcomes[kind, binding, "fail"]
    assert before.rows
    error_text(load, NEW)
    unchanged(before, load)


@pytest.mark.parametrize("binding", full_bindings("file"))
@pytest.mark.parametrize("policy", POLICIES)
def test_a_file_without_an_optional_column(
    outcomes: Results[tuple[str, str, str], list[Load]], binding: str, policy: str
) -> None:
    before, load = outcomes["file-drop", binding, policy]
    if policy == "fail":
        error_text(load, "clicks")
        unchanged(before, load)
    else:
        (row,) = [row for row in load.table.rows if row["_source_file"] == FILE]
        assert (row["impressions"], row["clicks"]) == (100, None)


@pytest.mark.parametrize("binding", full_bindings("api"))
def test_a_record_without_an_optional_field_is_null(
    outcomes: Results[tuple[str, str, str], list[Load]], binding: str
) -> None:
    """JSON leaves out what is empty. One record without a field is no dropped column."""
    _, load = outcomes["api-sparse", binding, "fail"]
    campaigns = {row["touchpoint_id"]: row["campaign_id"] for row in load.table.rows}
    assert (campaigns[900_001], campaigns[900_002]) == (None, 3)


@pytest.mark.parametrize("binding", full_bindings("api"))
def test_a_first_load_with_a_field_that_the_contract_lacks(pristine: Project, binding: str) -> None:
    """The contract is the baseline, so a new field counts on the very first run too."""
    api = PagedApi("cursor", records(pristine, 5), TOKEN)
    with serving(api):
        project = paged_project(pristine, f"first-{binding}", api, incremental=True)
        set_policy(project, TOUCH)
        for contract in ("sys.marketing.touchpoint", "land.marketing.touchpoint"):
            edit_column(project, contract, "campaign_id", None)
        load = ingest(project, TOUCH, binding)
    error_text(load, "campaign_id")
    assert not (load.landing and load.landing.rows)
