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
) -> list[str]:
    """The findings of a migration whose legacy object reads some tables."""
    loader = loader or {"reads": ["BssDB.dbo.Recharge"], "writes": ["BssDB.dbo.Daily"]}
    files = {
        f"{FOLDER}/migration.yaml": {
            "id": "TEL-009",
            "legacy": {"bundle": "legacy/bundle.yaml", "upstream": upstream or []},
            "ingestion": [f"ingestion/bssdb/{table}.ingest.yaml" for table in ingested],
            "transforms": ["transforms/intermediate/telco/int_daily.transform.yaml"] * listed,
        },
        f"{FOLDER}/legacy/bundle.yaml": {"lineage": {"reads": reads}},
        "inventory/inventory.yaml": {"objects": [{"object": LOADER, **loader}]},
        "transforms/intermediate/telco/int_daily.transform.yaml": {
            "id": TRANSFORM,
            "inputs": {f"i{at}": name for at, name in enumerate(inputs)},
        },
    }
    for table in ingested:
        files[f"ingestion/bssdb/{table}.ingest.yaml"] = {
            "source": {"object": {"schema": "dbo", "table": table}}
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


def test_a_procedure_that_reads_its_own_table_ends() -> None:
    loader = {"reads": ["BssDB.dbo.Daily"], "writes": ["BssDB.dbo.Daily"]}
    assert messages(["BssDB.dbo.Daily"], upstream=procedure(), loader=loader) == []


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
