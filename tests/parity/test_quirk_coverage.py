"""Every quirk of the solved migrations has a wrong transform (SPEC 15.5; bullet 3 of
`industry-packs` for RET-001 to RET-003, of `telco-pack` for TEL-001 to TEL-003, and
`marketing-pack` for MKT-001 and MKT-002).

The map is written by hand, quirk ids of the demo catalog against golden files, so that a quirk that
nobody broke, or a golden that breaks nothing known, shows up. The modules
`test_wrong_transforms*.py` run the files and check that each fails at its intended step with its
intended hint.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from estate.catalog import EXCEL_PLACES, REPORTS
from harness.core.parity.hints import CATEGORIES
from harness.core.workbook.items import items_of

ROOT = Path(__file__).resolve().parents[2]
WRONG = ROOT / "tests" / "golden" / "wrong_transforms"

QUIRKS: dict[str, dict[str, str]] = {
    "RET-001": {
        "vat": "no_vat",
        "pending": "pending_excluded",
        "cancelled": "cancelled_included",
        "deleted": "deleted_included",
        "region_trim": "untrimmed_region",
        "round_after_sum": "round_per_row",
    },
    "RET-002": {
        "return_date": "return_date",  # returns by the date of the order, not of the return
        "tie_by_code": "tie_by_id",  # equal revenue ranked by the id, not by the code
        "gift_excluded": "gift_included",  # what a pivot filter of the workbook hides
    },
    "RET-003": {
        "average_of_ends": "all_month_ends",  # every month end instead of the two quarter ends
        "closed_stores": "closed_included",  # what a macro of the workbook deletes
    },
    "TEL-001": {
        "daily_actives": "monthly_users",  # everybody of the month, not the average of its days
        "thousand_vnd": "plain_vnd",  # a formula of the workbook
        "test_sims": "test_sims_included",  # what a pivot filter of the workbook hides
    },
    "TEL-002": {
        "no_recharge_90_days": "sixty_days",
        "active_at_start": "active_at_end",  # the base of the rate
        "port_outs": "port_outs_ignored",  # what only the ETL procedure knows
    },
    "TEL-003": {
        "other_channel": "raw_channel",
        "local_day": "utc_day",  # a Power Query step of the workbook
    },
    "MKT-001": {
        "last_touch_7_days": "touch_30_days",
        "paused": "paused_left_out",
        "first_day_fx": "previous_month_rate",  # a lookup in the sheet `Ty gia`
    },
    "MKT-002": {
        "direct_only_if_sole": "direct_can_win",
        "lookback_30_days": "any_age",
        "duplicates": "duplicates_kept",  # what a macro of the workbook removes
    },
}
# Wrong in another way than a listed quirk: the month in business time (`parity`).
EXTRA = {
    "RET-001": {"utc_month"},
    "MKT-001": {"missing_rate_is_zero"},  # all months of the demo have a rate (Q-121)
}
# The category that a person would name first (SPEC Appendix D), None where nothing but the golden
# decides. `test_wrong_transforms.py` holds the whole expectation of RET-001.
HINTS = {
    ("RET-002", "gift_included"): "filters",
    ("RET-003", "closed_included"): "filters",
    ("TEL-001", "monthly_users"): "filters",
    ("TEL-001", "plain_vnd"): "units_currency",
    ("TEL-001", "test_sims_included"): "filters",
    ("TEL-002", "sixty_days"): "filters",
    ("TEL-002", "active_at_end"): "filters",
    ("TEL-002", "port_outs_ignored"): "filters",
    ("TEL-003", "raw_channel"): "reference_data",
    ("TEL-003", "utc_day"): "time",
    ("MKT-001", "touch_30_days"): "filters",
    ("MKT-001", "paused_left_out"): "filters",
    ("MKT-001", "previous_month_rate"): "units_currency",
    ("MKT-002", "direct_can_win"): "filters",
    ("MKT-002", "any_age"): "filters",
    ("MKT-002", "duplicates_kept"): "grain",
}
PAIRS = [(migration, quirk) for migration, quirks in QUIRKS.items() for quirk in quirks]


def load(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def golden(migration: str, name: str) -> dict[str, Any]:
    path = WRONG / migration / f"{name}.yaml"
    assert path.is_file(), f"{path.relative_to(ROOT)} is missing"
    found: dict[str, Any] = load(path)
    return found


def workbook_items(migration: str) -> set[str]:
    """Every item of the workbook bundles of a migration, as `covers` and `presentation` name it."""
    (folder,) = (ROOT / "migrations").glob(f"{migration}-*")
    found: set[str] = set()
    for path in sorted((folder / "legacy" / "workbooks").glob("*.workbook.yaml")):
        found |= set(items_of(path.name.removesuffix(".workbook.yaml"), load(path)))
    return found


@pytest.mark.parametrize("migration", sorted(QUIRKS))
def test_the_map_has_every_quirk_of_the_demo_catalog(migration: str) -> None:
    assert set(QUIRKS[migration]) == {quirk.id for quirk in REPORTS[migration].quirks}


@pytest.mark.parametrize("migration", sorted(QUIRKS))
def test_every_golden_of_a_migration_is_in_the_map(migration: str) -> None:
    present = {path.stem for path in (WRONG / migration).glob("*.yaml")}
    assert present == set(QUIRKS[migration].values()) | EXTRA.get(migration, set())


@pytest.mark.parametrize(("migration", "quirk"), PAIRS)
def test_every_quirk_has_a_wrong_transform_with_an_expected_hint(
    migration: str, quirk: str
) -> None:
    name = QUIRKS[migration][quirk]
    data = golden(migration, name)
    assert data["migration"] == migration
    expect = data["expect"]
    if (hint := HINTS.get((migration, name))) is not None:
        assert (expect["step"], expect.get("hint")) == ("V9", hint)
    if expect["step"] == "V9":
        assert expect["hint"] in CATEGORIES


@pytest.mark.parametrize(
    ("migration", "quirk"),
    [
        (migration, quirk.id)
        for migration in QUIRKS
        for quirk in REPORTS[migration].quirks
        if quirk.place in EXCEL_PLACES
    ],
)
def test_a_quirk_of_the_workbook_names_the_item_it_covers(migration: str, quirk: str) -> None:
    """LGC-003: logic that people kept in the workbook needs a negative test that says so."""
    covers = golden(migration, QUIRKS[migration][quirk]).get("covers") or []
    assert covers, f"{QUIRKS[migration][quirk]} lists no workbook item in `covers`"
    assert set(covers) <= workbook_items(migration), sorted(workbook_items(migration))


def test_logic_from_a_workbook_that_the_mart_took_over_is_covered() -> None:
    """The other way round, from `presentation`: what LGC-003 checks from `analyzed` on."""
    for migration in QUIRKS:
        (path,) = (ROOT / "migrations").glob(f"{migration}-*/migration.yaml")
        covered = {
            str(ref)
            for file in (WRONG / migration).glob("*.yaml")
            for ref in load(file).get("covers") or []
        }
        items = load(path).get("presentation") or []
        assert items, f"{migration} has no disposition for the items of its workbook"
        kept = {item["ref"] for item in items if item["disposition"] in ("mart", "refdata")}
        assert {ref for ref in kept if ref.startswith("workbook:")} <= covered, migration
