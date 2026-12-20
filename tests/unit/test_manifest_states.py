"""A manifest field is required from the state that creates it (SPEC 5.3, 6.1, 9, D-050)."""

from __future__ import annotations

import copy
import datetime as dt
import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from git_repo import MANIFEST, append_history, put_at_state
from harness.core.artifacts.migration import STATES
from harness.core.lifecycle import set_state
from harness.core.lint import lint
from harness.core.loading import parse_yaml
from harness.errors import CheckFailedError

# Field, the state before, the state that needs it. Written by hand from SPEC 5.3.
NEEDS = [
    ("legacy.bundle", "inventoried", "extracted"),
    ("legacy.contract", "extracted", "analyzed"),
    ("legacy.oracle", "extracted", "analyzed"),
    ("presentation", "extracted", "analyzed"),
    ("distribution", "extracted", "analyzed"),
    ("ingestion", "analyzed", "ingestion_ready"),
    ("transforms", "analyzed", "ingestion_ready"),
    ("target.inputs", "analyzed", "ingestion_ready"),
    ("target.product", "ingestion_ready", "specified"),
    ("target.contract", "ingestion_ready", "specified"),
    ("target.platforms", "ingestion_ready", "specified"),
    ("parity", "ingestion_ready", "specified"),
    ("reconciliations", "ingestion_ready", "specified"),
    ("accepted_differences", "ingestion_ready", "specified"),
    ("target.transform", "specified", "implemented"),
    ("uat.cases", "verified", "uat"),
]
LISTS = ("presentation", "ingestion", "transforms", "target.inputs", "target.platforms",
         "reconciliations", "uat.cases")  # fmt: skip
NEW = "migrations/RET-002-top-products/migration.yaml"
SCAFFOLD = """\
id: RET-002
title: Top products
pack: retail-ecommerce
owner: retail-owner@example.com
reviewers: [platform-owner@example.com]
priority: high
regulatory: false
status: inventoried
history:
  - {from: null, to: inventoried, at: "2026-12-20T02:00:00Z", by: harness}
legacy:
  system: salesdb
  tool: sqlserver_object
  object: SalesDB.dbo.usp_ExportTopProducts
  dataset: 0
"""


def change(root: Path, field: str, value: Any = None) -> None:
    """Remove a field of the manifest, or give it a value."""
    path = root / MANIFEST
    data = copy.deepcopy(parse_yaml(path.read_text(encoding="utf-8")).data)
    if field == "legacy.oracle":  # a UAT case that names the workbook snapshot needs it earlier
        data["uat"] = {}
    *parents, name = field.split(".")
    block = data
    for parent in parents:
        block = block[parent]
    if value is None:
        del block[name]
    else:
        block[name] = value
    path.write_text(json.dumps(data, default=str), encoding="utf-8")


def schema_errors(root: Path) -> list[str]:
    return [f.message for f in lint(root, [root / MANIFEST]).findings if f.rule == "V2/schema"]


def scaffold(root: Path, extra: str = "") -> Path:
    path = root / NEW
    path.parent.mkdir()
    path.write_text(SCAFFOLD + extra, encoding="utf-8")
    return path


@pytest.mark.parametrize(("field", "before", "state"), NEEDS)
def test_a_field_is_required_from_its_state_and_not_earlier(
    project: Path, field: str, before: str, state: str
) -> None:
    put_at_state(project, before)
    change(project, field)
    assert schema_errors(project) == []


@pytest.mark.parametrize(("field", "before", "state"), NEEDS)
def test_lint_names_the_missing_field_and_its_state(
    project: Path, field: str, before: str, state: str
) -> None:
    put_at_state(project, state)
    change(project, field)
    (message,) = schema_errors(project)
    assert f"`{field}" in message
    assert f"from state `{state}`" in message


@pytest.mark.parametrize("field", ["legacy.bundle", "legacy.contract", "ingestion", "parity"])
def test_later_states_still_need_the_field(project: Path, field: str) -> None:
    change(project, field)  # the example is `approved`
    assert any(field in message for message in schema_errors(project))


@pytest.mark.parametrize("field", LISTS)
def test_a_required_list_has_at_least_one_entry(project: Path, field: str) -> None:
    change(project, field, [])
    assert any(field in message for message in schema_errors(project))


@pytest.mark.parametrize("field", ["distribution", "accepted_differences"])
def test_two_lists_may_be_empty(project: Path, field: str) -> None:
    change(project, field, [])
    assert schema_errors(project) == []


@pytest.mark.parametrize(("field", "before", "state"), NEEDS)
def test_a_state_is_refused_while_a_field_is_missing(
    project: Path, field: str, before: str, state: str
) -> None:
    put_at_state(project, before)
    change(project, field)
    content = (project / MANIFEST).read_bytes()
    with pytest.raises(CheckFailedError, match=f"`{field}.*from state `{state}`"):
        set_state(
            project, "RET-001", state, by="retail-owner@example.com", note=None,
            now=dt.datetime(2026, 12, 24, tzinfo=dt.UTC), gates=lambda *_: None,
        )  # fmt: skip
    assert (project / MANIFEST).read_bytes() == content


def test_a_new_migration_passes_lint(project: Path) -> None:
    scaffold(project)
    assert lint(project).passed


def test_lint_names_every_missing_field(project: Path) -> None:
    path = scaffold(project)
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("status: inventoried", "status: specified").replace(
            "legacy:\n",
            "".join(
                f'  - {{from: {a}, to: {b}, at: "2026-12-2{day}T02:00:00Z", by: harness}}\n'
                for day, (a, b) in enumerate(itertools.pairwise(STATES[:5]), 1)
            )
            + "legacy:\n",
        ),
        encoding="utf-8",
    )
    messages = [found.message for found in lint(project, [path]).findings]
    for field, _, state in NEEDS[:14]:
        named = "legacy.oracle.mode" if field == "legacy.oracle" else field
        assert f"`{named}` is required from state `{state}`." in messages


@pytest.mark.parametrize(
    ("extra", "text"),
    [
        ("  bundle: legacy/bundle.yaml\n", "legacy/bundle.yaml"),
        ("  oracle: {mode: guessed}\n", "guessed"),
        ("target: {contract: mart.retail.nothing}\n", "mart.retail.nothing"),
        ("parity: {profile: retail-ecommerce/retail_sales}\n", "keys"),
    ],
)
def test_a_field_that_is_filled_in_early_is_checked(project: Path, extra: str, text: str) -> None:
    path = scaffold(project, extra)
    assert any(text in found.message for found in lint(project, [path]).findings)


@pytest.mark.parametrize("extra_state", ["blocked", "retire_without_migration"])
def test_extra_states_need_what_the_state_before_them_needs(
    project: Path, extra_state: str
) -> None:
    put_at_state(project, "analyzed")
    append_history(project, extra_state)
    assert schema_errors(project) == []
    change(project, "parity")  # not needed before `specified`
    assert schema_errors(project) == []
    change(project, "presentation")
    (message,) = schema_errors(project)
    assert "`presentation` is required from state `analyzed`" in message
