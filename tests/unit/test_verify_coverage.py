"""V4: which tables behind a legacy object count as covered (SPEC 11, Q-120).

The project is a few files in memory: a legacy object that reads one table, the inventory, and what
the migration says about it. A way to cover a table must never hide a table behind it.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.project import Project
from harness.core.verify.coverage import coverage

FOLDER = "migrations/TEL-009-coverage"
LOADER = "BssDB.dbo.usp_LoadDaily"
TRANSFORM = "tr.intermediate.telco.int_daily"
LOOKUP = "ref.telco.channel_map"
FILES = "ing.adspend_drop.ad_spend"  # the same rows as the table, dropped as files


def dump(data: Any) -> str:
    out = io.StringIO()
    YAML(typ="safe").dump(data, out)
    return out.getvalue()


def messages(
    reads: list[str],
    *,
    ingested: tuple[str, ...] = (),
    upstream: list[dict[str, str]] | None = None,
    inputs: tuple[str, ...] = (),
    listed: bool = True,
    loader: dict[str, list[str]] | None = None,
    status: str = "complete",
    second: str | None = None,
    known: tuple[str, ...] = (),
    specs: tuple[str, ...] = (),
    from_table: str | None = None,
) -> list[str]:
    """The findings of a migration whose legacy object reads some tables.

    `known` are ingestion specs from files or an API, by id; `specs` are those it lists. With
    `from_table` they read that table of a database instead.
    """
    loader = loader or {"reads": ["BssDB.dbo.Recharge"], "writes": ["BssDB.dbo.Daily"]}
    objects = [
        {"object": name, "parse_status": status, **loader} for name in (LOADER, second) if name
    ]
    files = {
        f"{FOLDER}/migration.yaml": {
            "id": "TEL-009",
            "legacy": {"bundle": "legacy/bundle.yaml", "upstream": upstream or []},
            "ingestion": [
                *(f"ingestion/bssdb/{table}.ingest.yaml" for table in ingested),
                *(f"ingestion/drops/{name}.ingest.yaml" for name in specs),
            ],
            "transforms": ["transforms/intermediate/telco/int_daily.transform.yaml"] * listed,
        },
        f"{FOLDER}/legacy/bundle.yaml": {"lineage": {"reads": reads}},
        "inventory/inventory.yaml": {"objects": objects},
        "transforms/intermediate/telco/int_daily.transform.yaml": {
            "id": TRANSFORM,
            "inputs": {f"i{at}": name for at, name in enumerate(inputs)},
        },
    }
    for table in ingested:
        files[f"ingestion/bssdb/{table}.ingest.yaml"] = {
            "source": {"object": {"schema": "dbo", "table": table}}
        }
    for name in known:
        files[f"ingestion/drops/{name}.ingest.yaml"] = {
            "id": name,
            "source": {"object": {"table": from_table} if from_table else {"path": "drops/*.csv"}},
        }
    project = Project.build(Path("/nowhere"), files, lambda path: dump(files[path]))
    found = coverage(project, project.artifacts[f"{FOLDER}/migration.yaml"])
    assert {finding.rule for finding in found} <= {"V4/coverage"}
    return [finding.message for finding in found]


def procedure(**changes: str) -> list[dict[str, str]]:
    entry = {"object": LOADER, "decision": "transform", "target_ref": TRANSFORM}
    return [entry | changes]


def lookup(**changes: str) -> list[dict[str, str]]:
    entry = {"object": "BssDB.dbo.Channel", "decision": "drop", "target_ref": LOOKUP}
    return [entry | changes]


def test_an_ingested_table_is_covered_in_any_case() -> None:
    assert messages(["BSSDB.DBO.RECHARGE"], ingested=("Recharge",)) == []


def test_a_table_that_nothing_loads_is_named() -> None:
    (message,) = messages(["BssDB.dbo.Recharge"])
    assert message.startswith("The legacy object reads BssDB.dbo.Recharge")


def test_a_transform_covers_the_table_of_the_procedure_it_replaces() -> None:
    found = messages(["BssDB.dbo.Daily"], ingested=("Recharge",), upstream=procedure())
    assert found == []


def test_what_the_procedure_reads_has_to_be_covered_too() -> None:
    (message,) = messages(["BssDB.dbo.Daily"], upstream=procedure())
    assert message.startswith(f"`{LOADER}` reads BssDB.dbo.Recharge")


@pytest.mark.parametrize("reads", [["BssDB.dbo.Daily"], []])
def test_a_procedure_without_a_source_is_named(reads: list[str]) -> None:
    """Nobody knows where the rows come from, so nothing says that they are loaded."""
    loader = {"reads": reads, "writes": ["BssDB.dbo.Daily"]}
    (message,) = messages(["BssDB.dbo.Daily"], upstream=procedure(), loader=loader)
    assert f"where `{LOADER}` gets its rows from" in message


def test_a_procedure_that_the_scan_read_in_part_is_named() -> None:
    """A source that the parser missed would be invisible."""
    (message,) = messages(
        ["BssDB.dbo.Daily"], ingested=("Recharge",), upstream=procedure(), status="partial"
    )
    assert "`partial`" in message


def test_a_procedure_may_read_its_own_table_next_to_a_source() -> None:
    loader = {"reads": ["BssDB.dbo.Daily", "BssDB.dbo.Recharge"], "writes": ["BssDB.dbo.Daily"]}
    options: dict[str, Any] = {"upstream": procedure(), "loader": loader}
    assert messages(["BssDB.dbo.Daily"], ingested=("Recharge",), **options) == []
    assert len(messages(["BssDB.dbo.Daily"], **options)) == 1


@pytest.mark.parametrize("decision", [None, "drop"])
def test_a_second_procedure_that_fills_the_table_has_to_be_replaced_too(
    decision: str | None,
) -> None:
    second = "BssDB.dbo.usp_FixDaily"
    entry = {"object": second, "decision": str(decision), "target_ref": TRANSFORM}
    found = messages(
        ["BssDB.dbo.Daily"],
        ingested=("Recharge",),
        upstream=[*procedure(), *([entry] if decision else [])],
        second=second,
    )
    assert len(found) == 1


@pytest.mark.parametrize("decision", ["ingest_output", "drop"])
def test_only_the_decision_transform_replaces_a_procedure(decision: str) -> None:
    found = messages(
        ["BssDB.dbo.Daily"], ingested=("Recharge",), upstream=procedure(decision=decision)
    )
    assert len(found) == 1


def test_the_transform_has_to_be_one_of_the_migration() -> None:
    options: dict[str, Any] = {"ingested": ("Recharge",), "upstream": procedure()}
    assert len(messages(["BssDB.dbo.Daily"], listed=False, **options)) == 1


def test_a_procedure_that_writes_another_table_covers_nothing() -> None:
    loader = {"reads": ["BssDB.dbo.Recharge"], "writes": ["BssDB.dbo.Other"]}
    found = messages(
        ["BssDB.dbo.Daily"], ingested=("Recharge",), upstream=procedure(), loader=loader
    )
    assert len(found) == 1


def test_reference_data_covers_the_lookup_table_it_replaces() -> None:
    assert messages(["BssDB.dbo.Channel"], upstream=lookup(), inputs=(LOOKUP,)) == []


def test_reference_data_that_no_transform_reads_covers_nothing() -> None:
    assert len(messages(["BssDB.dbo.Channel"], upstream=lookup())) == 1


def test_only_reference_data_replaces_a_table() -> None:
    """Another contract is not signed by a steward, so it proves nothing about the table."""
    other = "in.telco.channels"
    found = messages(["BssDB.dbo.Channel"], upstream=lookup(target_ref=other), inputs=(other,))
    assert len(found) == 1


# --- tables whose data arrives as files or through an API (Q-124) --------------------------------


def dropped(**changes: str) -> list[dict[str, str]]:
    entry = {"object": "MktDB.dbo.AdSpendDaily", "decision": "ingest_output", "target_ref": FILES}
    return [entry | changes]


def test_an_ingestion_spec_of_files_covers_the_table_that_the_manifest_names() -> None:
    options: dict[str, Any] = {"upstream": dropped(), "known": (FILES,), "specs": (FILES,)}
    assert messages(["MktDB.dbo.AdSpendDaily"], **options) == []
    assert messages(["MKTDB.DBO.ADSPENDDAILY"], **options) == []


def test_the_manifest_has_to_say_which_table_the_files_replace() -> None:
    """The spec names a path, no table, so nobody else can know it."""
    (message,) = messages(["MktDB.dbo.AdSpendDaily"], known=(FILES,), specs=(FILES,))
    assert "MktDB.dbo.AdSpendDaily" in message


def test_only_the_named_table_is_covered() -> None:
    (message,) = messages(
        ["MktDB.dbo.AdSpendDaily", "MktDB.dbo.Touchpoint"],
        upstream=dropped(),
        known=(FILES,),
        specs=(FILES,),
    )
    assert "MktDB.dbo.Touchpoint" in message


@pytest.mark.parametrize("known", [(FILES,), ()], ids=["not listed", "unknown"])
def test_a_spec_that_the_migration_does_not_list_covers_nothing(known: tuple[str, ...]) -> None:
    found = messages(["MktDB.dbo.AdSpendDaily"], upstream=dropped(), known=known)
    assert len(found) == 1


def test_a_spec_that_reads_a_database_replaces_no_other_table() -> None:
    """It names its own table, so the manifest cannot make it a load of files (Q-124)."""
    options: dict[str, Any] = {"upstream": dropped(), "known": (FILES,), "specs": (FILES,)}
    assert len(messages(["MktDB.dbo.AdSpendDaily"], from_table="Campaign", **options)) == 1


def test_one_spec_does_not_replace_two_tables() -> None:
    tables = ["MktDB.dbo.AdSpendDaily", "MktDB.dbo.Touchpoint"]
    upstream = [entry for table in tables for entry in dropped(object=table)]
    assert len(messages(tables, upstream=upstream, known=(FILES,), specs=(FILES,))) == 2


def test_a_reference_to_another_spec_covers_nothing() -> None:
    other = "ing.adspend_drop.clicks"
    found = messages(
        ["MktDB.dbo.AdSpendDaily"],
        upstream=dropped(target_ref=other),
        known=(FILES,),
        specs=(FILES,),
    )
    assert len(found) == 1


@pytest.mark.parametrize("decision", ["transform", "drop"])
def test_only_the_decision_ingest_output_lets_files_replace_a_table(decision: str) -> None:
    found = messages(
        ["MktDB.dbo.AdSpendDaily"],
        upstream=dropped(decision=decision),
        known=(FILES,),
        specs=(FILES,),
    )
    assert len(found) == 1


def test_a_transform_is_no_ingestion_spec() -> None:
    found = messages(["MktDB.dbo.AdSpendDaily"], upstream=dropped(target_ref=TRANSFORM))
    assert len(found) == 1
