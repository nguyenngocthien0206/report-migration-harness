"""What a spec must say for each SPEC 32 pattern, and what is refused before any SQL is read.

The rules of one spec are those of the artifact model, so `harness lint` finds them (TRF-001). Rules
that need the output contract are checked when the transform is compiled, whatever the binding.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from harness.core.artifacts.transform import TransformSpec
from harness.core.config import load_config
from harness.core.project import Project
from harness.core.transform.job import compile_job
from harness.errors import ConfigError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance" / "transform"))

from pattern_fixtures import (
    ACCUMULATING,
    BRIDGE,
    CALENDAR,
    PATTERN_TRANSFORMS,
    SCD0,
    SCD1,
    SCD2,
    SNAPSHOT_CHECK,
    SNAPSHOT_TIME,
    STATEFUL,
    every_pattern_file,
)

ROOT = Path(__file__).resolve().parents[2]
type Change = Callable[[Any], None]

FILES = every_pattern_file()
# One transform per pattern of this problem.
BY_PATTERN = {
    "dimension_scd0": SCD0,
    "dimension_scd1": SCD1,
    "dimension_scd2": SCD2,
    "snapshot": SNAPSHOT_CHECK,
    "fact_accumulating_snapshot": ACCUMULATING,
    "bridge": BRIDGE,
    "calendar": CALENDAR,
}
INCREMENTAL = {
    "strategy": "merge",
    "unique_key": ["item_id"],
    "cursor": {"column": "changed_at", "lookback": {"value": 1, "unit": "day"}},
}


def spec_of(name: str) -> dict[str, Any]:
    short = name.rsplit(".", 1)[1]
    text = FILES[f"transforms/intermediate/sales/{short}.transform.yaml"]
    data: dict[str, Any] = YAML(typ="safe", pure=True).load(text)
    return data


def refused(data: dict[str, Any], *words: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TransformSpec.model_validate(data)
    for word in words:
        assert word in str(caught.value), f"{word!r} is not in: {caught.value}"


# --- the spec alone -------------------------------------------------------------------------------


@pytest.mark.parametrize("name", PATTERN_TRANSFORMS)
def test_the_specs_of_the_suite_are_valid(name: str) -> None:
    assert TransformSpec.model_validate(spec_of(name)).id == name


@pytest.mark.parametrize("pattern", BY_PATTERN)
def test_a_pattern_is_a_table_without_an_incremental_block(pattern: str) -> None:
    data = spec_of(BY_PATTERN[pattern])
    assert data["materialization"] == "table"
    refused(data | {"materialization": "incremental", "incremental": INCREMENTAL}, pattern)
    refused(data | {"incremental": INCREMENTAL}, "incremental")


@pytest.mark.parametrize("pattern", BY_PATTERN)
def test_only_a_bridge_and_a_calendar_may_be_a_view(pattern: str) -> None:
    data = spec_of(BY_PATTERN[pattern]) | {"materialization": "view"}
    if pattern in ("bridge", "calendar"):
        assert TransformSpec.model_validate(data).materialization == "view"
    else:
        refused(data, pattern, "table")


REQUIRED = {
    SCD0: ("natural_key", "sql", "inputs"),
    SCD1: ("natural_key",),
    SCD2: (
        "natural_key",
        "tracked_columns",
        "valid_from",
        "valid_to",
        "is_current",
        "hard_deletes",
    ),
    SNAPSHOT_CHECK: ("unique_key", "strategy", "check_columns"),
    SNAPSHOT_TIME: ("updated_at",),
    ACCUMULATING: ("milestones",),
    BRIDGE: ("keys", "weight"),
    CALENDAR: ("start", "end", "fiscal_year_start_month", "week_start", "holidays_ref"),
}


@pytest.mark.parametrize(
    ("name", "field"), [(name, field) for name, fields in REQUIRED.items() for field in fields]
)
def test_a_pattern_needs_every_field_of_spec_32(name: str, field: str) -> None:
    data = spec_of(name)
    data.pop(field)
    refused(data, field)


@pytest.mark.parametrize(
    ("name", "extra"),
    [
        (SCD0, {"tracked_columns": ["region"]}),
        (SCD1, {"hard_deletes": "close"}),
        (SCD2, {"strategy": "check"}),
        (SNAPSHOT_CHECK, {"is_current": "is_current"}),
        (ACCUMULATING, {"natural_key": ["item_id"]}),
        (BRIDGE, {"milestones": ["shipped_at"]}),
        (CALENDAR, {"weight": "share"}),
        (CALENDAR, {"sql": "calendar_full.sql"}),
        (CALENDAR, {"inputs": {"holidays": "ref.sales.pattern_holiday"}}),
        (SCD2, {"mode": "streaming"}),
    ],
)
def test_a_field_that_the_pattern_would_ignore_is_refused(name: str, extra: dict[str, Any]) -> None:
    refused(spec_of(name) | extra, next(iter(extra)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("hard_deletes", "delete"),
        ("week_start", "saturday"),
        ("strategy", "hash"),
        ("fiscal_year_start_month", 0),
        ("fiscal_year_start_month", 13),
        ("start", "2026-02-30"),
    ],
)
def test_a_value_outside_spec_32_is_refused(field: str, value: object) -> None:
    owners = {"hard_deletes": SCD2, "strategy": SNAPSHOT_CHECK}
    refused(spec_of(owners.get(field, CALENDAR)) | {field: value}, field)


def test_a_calendar_may_last_one_day_but_not_end_before_it_starts() -> None:
    data = spec_of(CALENDAR)
    day = TransformSpec.model_validate(data | {"start": "2026-01-01", "end": "2026-01-01"})
    assert day.start == day.end
    refused(data | {"start": "2026-01-02", "end": "2026-01-01"}, "2026-01-02")


# --- the spec against its contract ----------------------------------------------------------------


@pytest.fixture(scope="module")
def pattern_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The specs and contracts of the suite, without data. Read only."""
    root = tmp_path_factory.mktemp("pattern-spec") / "project"
    for name in ("catalog", "governance", "packs", "platforms", "standards", "transforms"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copy(ROOT / "harness.yaml", root / "harness.yaml")
    for name, text in FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def change_yaml(path: Path, change: Change) -> None:
    yaml = YAML()
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def compile_changed(
    root: Path, target: Path, name: str, spec: Change | None, contract: Change | None
) -> None:
    project = Path(shutil.copytree(root, target / "project"))
    short = name.rsplit(".", 1)[1]
    if spec is not None:
        change_yaml(project / f"transforms/intermediate/sales/{short}.transform.yaml", spec)
    if contract is not None:
        change_yaml(project / f"catalog/contracts/input/in.sales.{short}.odcs.yaml", contract)
    compile_job(Project.load(project), load_config(project, {}), name)


def put(**fields: Any) -> Change:
    return lambda data: data.update(fields)


def in_contract(column: str, **fields: Any) -> Change:
    def change(data: Any) -> None:
        (found,) = [p for p in data["schema"][0]["properties"] if p["name"] == column]
        found.update(fields)

    return change


def not_in_contract(column: str) -> Change:
    def change(data: Any) -> None:
        found = data["schema"][0]["properties"]
        found[:] = [p for p in found if p["name"] != column]

    return change


@pytest.mark.parametrize("name", PATTERN_TRANSFORMS)
def test_the_transforms_of_the_suite_compile(pattern_root: Path, name: str) -> None:
    job = compile_job(Project.load(pattern_root), load_config(pattern_root, {}), name)
    assert bool(job.state_key) is (name in STATEFUL)


WRONG: dict[str, tuple[str, Change | None, Change | None, str]] = {
    "scd0_grain_is_not_the_natural_key": (SCD0, put(grain=["item_id", "region"]), None, "grain"),
    "scd1_natural_key_may_be_null": (
        SCD1, None, in_contract("item_id", required=False), "item_id",
    ),
    "scd2_grain_has_no_valid_from": (SCD2, put(grain=["item_id"]), None, "grain"),
    "scd2_contract_has_no_valid_to": (SCD2, None, not_in_contract("valid_to"), "valid_to"),
    "scd2_contract_has_no_flag": (SCD2, None, not_in_contract("is_current"), "is_current"),
    "scd2_valid_to_is_required": (SCD2, None, in_contract("valid_to", required=True), "valid_to"),
    "scd2_valid_from_is_a_date": (
        SCD2, None, in_contract("valid_from", logicalType="date"), "valid_from",
    ),
    "scd2_flag_is_text": (
        SCD2, None, in_contract("is_current", logicalType="string"), "is_current",
    ),
    "scd2_tracks_an_unknown_column": (SCD2, put(tracked_columns=["colour"]), None, "colour"),
    "scd2_tracks_its_key": (SCD2, put(tracked_columns=["item_id"]), None, "item_id"),
    "scd2_tracks_a_validity_column": (SCD2, put(tracked_columns=["valid_to"]), None, "valid_to"),
    "snapshot_checks_an_unknown_column": (
        SNAPSHOT_CHECK, put(check_columns=["colour"]), None, "colour",
    ),
    "snapshot_grain_has_no_valid_from": (SNAPSHOT_CHECK, put(grain=["item_id"]), None, "grain"),
    "snapshot_updated_at_is_no_timestamp": (
        SNAPSHOT_TIME, put(updated_at="region"), None, "updated_at",
    ),
    "milestone_is_no_time": (ACCUMULATING, put(milestones=["region"]), None, "region"),
    "milestone_is_unknown": (ACCUMULATING, put(milestones=["packed_at"]), None, "packed_at"),
    "bridge_has_one_key": (BRIDGE, put(keys=["account_id"], grain=["account_id"]), None, "keys"),
    "bridge_grain_is_not_its_keys": (BRIDGE, put(grain=["account_id"]), None, "grain"),
    "bridge_weight_is_unknown": (BRIDGE, put(weight="portion"), None, "portion"),
    "bridge_weight_is_text": (
        BRIDGE, None, in_contract("share", logicalType="string"), "share",
    ),
    "bridge_weight_may_be_null": (BRIDGE, None, in_contract("share", required=False), "share"),
    "calendar_grain_is_another_date": (
        CALENDAR, put(grain=["month_start_date"]), None, "calendar_date",
    ),
    "calendar_column_is_unknown": (
        CALENDAR, None, in_contract("day_of_week", name="weekday_name"), "weekday_name",
    ),
}  # fmt: skip


@pytest.mark.parametrize("case", WRONG)
def test_a_spec_that_does_not_fit_its_contract_is_refused(
    pattern_root: Path, tmp_path: Path, case: str
) -> None:
    name, spec, contract, word = WRONG[case]
    with pytest.raises(ConfigError) as caught:
        compile_changed(pattern_root, tmp_path, name, spec, contract)
    assert caught.value.exit_code == 2
    assert name in str(caught.value) and word in str(caught.value), caught.value
