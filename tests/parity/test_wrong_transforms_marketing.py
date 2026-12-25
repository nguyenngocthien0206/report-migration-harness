"""Every quirk of MKT-001 and MKT-002 has a wrong transform that fails where it should.

Solved when (`marketing-pack`): "Every quirk of MKT-001 and MKT-002 has a wrong transform that fails
at its intended step with its intended hint". `EXPECT` is the plan of the problem, by hand. Whether
another step sees the mistake before parity is for the file to say in `first`, and for the run to
prove; `FIRST_MAY` says which ones make sense. `test_wrong_transforms.py` checks the form of the
files, `test_quirk_coverage.py` the quirks.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from estate_project import Project
from root_migrations import MARKETING, ROOT
from ruamel.yaml import YAML
from verify_support import workspace
from wrong_support import (
    Outcomes,
    assert_as_expected,
    built_by,
    describe,
    files_of,
    raw,
    run_all,
)

GOLDENS = files_of("MKT")
MARTS = {
    "MKT-001": "transforms/mart/marketing/mart_campaign_roas_monthly.sql",
    "MKT-002": "transforms/mart/marketing/mart_order_channels.sql",
}
EXPECT: dict[str, dict[str, str]] = {
    "MKT-001/touch_30_days.yaml": {"step": "V9", "hint": "filters"},
    "MKT-001/paused_left_out.yaml": {"step": "V9", "hint": "filters"},
    "MKT-001/previous_month_rate.yaml": {"step": "V9", "hint": "units_currency"},
    # Every month of the demo has a rate, so only a fixture of the pack shows it.
    "MKT-001/missing_rate_is_zero.yaml": {"step": "V8", "rule": "V8/fixture"},
    "MKT-002/direct_can_win.yaml": {"step": "V9", "hint": "filters"},
    "MKT-002/any_age.yaml": {"step": "V9", "hint": "filters"},
    "MKT-002/duplicates_kept.yaml": {"step": "V9", "hint": "grain"},
}
# The metric is wrong too (V8), or an order that is there twice breaks the primary key (V5b).
FIRST_MAY = {
    "MKT-001/touch_30_days.yaml": "V8",
    "MKT-001/previous_month_rate.yaml": "V8",
    "MKT-002/duplicates_kept.yaml": "V5b",
}
# The item of the workbook that holds the rule (LGC-003), for the quirks that live in Excel.
COVERS = {
    "MKT-001/previous_month_rate.yaml": {"workbook:roas/formulas[0]"},  # the lookup in `Ty gia`
    "MKT-002/duplicates_kept.yaml": {
        "workbook:chuyen_doi_theo_kenh/vba/modules/Module1/operations[2]"  # RemoveDuplicates
    },
}


def test_the_files_are_the_planned_ones() -> None:
    assert set(GOLDENS) == set(EXPECT)


@pytest.mark.parametrize("name", EXPECT)
def test_a_golden_expects_what_the_plan_says(name: str) -> None:
    assert name in GOLDENS, f"tests/golden/wrong_transforms/{name} is missing"
    data = raw(GOLDENS[name])
    expect = dict(data["expect"])
    assert expect.pop("first", FIRST_MAY.get(name)) == FIRST_MAY.get(name)
    assert expect == EXPECT[name]
    assert set(data.get("covers") or []) >= COVERS.get(name, set())


@pytest.mark.parametrize("name", EXPECT)
def test_a_golden_changes_a_transform_that_its_migration_builds(name: str) -> None:
    """Another file would change nothing in the verify of the migration."""
    assert name in GOLDENS, f"tests/golden/wrong_transforms/{name} is missing"
    data = raw(GOLDENS[name])
    assert set(data["replaces"]) <= built_by(data["migration"])


# --- running them ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "wrong-transforms-marketing", api=True)


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Outcomes:
    """One outcome per golden, and one per migration for its own SQL without a mistake."""
    jobs = dict(GOLDENS)
    for migration, mart in MARTS.items():
        assert (ROOT / mart).is_file(), f"{mart} is missing"
        path = pristine.root.with_name("extra") / f"{migration}.yaml"
        path.parent.mkdir(exist_ok=True)
        correct = (ROOT / mart).read_text(encoding="utf-8")
        control = {
            "migration": migration,
            "description": "The reference SQL itself.",
            "replaces": {mart: f"{correct}-- unchanged\n"},
            "expect": {"step": "V9", "hint": "filters"},
        }
        with path.open("w", encoding="utf-8") as stream:
            YAML().dump(control, stream)
        jobs[migration] = path
    return run_all(pristine, jobs)


@pytest.mark.parametrize("name", EXPECT)
def test_wrong_transform_fails_at_its_intended_step_with_its_intended_hint(
    outcomes: Outcomes, name: str
) -> None:
    assert name in GOLDENS, f"tests/golden/wrong_transforms/{name} is missing"
    assert_as_expected(outcomes[name].result(), GOLDENS[name])


@pytest.mark.parametrize("migration", MARKETING)
def test_the_reference_sql_fails_nothing(outcomes: Outcomes, migration: str) -> None:
    """The control: without it, a migration that is red anyway would make every golden pass."""
    outcome = outcomes[migration].result()
    assert outcome.first_failed_step is None, describe(outcome)
