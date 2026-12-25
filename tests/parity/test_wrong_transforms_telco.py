"""Every quirk of TEL-001 to TEL-003 has a wrong transform that fails where it should.

Solved when (`telco-pack`): "Every quirk of TEL-001 to TEL-003 has a wrong transform that fails at
its intended step with its intended hint". `EXPECT` is the plan of the problem, by hand: `first: V8`
where the mart no longer computes its metric, so the pack fixtures see the mistake before parity.
`test_wrong_transforms.py` checks the form of the files, `test_quirk_coverage.py` the quirks.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from estate_project import Project
from root_migrations import ROOT, TELCO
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

GOLDENS = files_of("TEL")
MARTS = {
    "TEL-001": "transforms/mart/telco/mart_arpu_monthly.sql",
    "TEL-002": "transforms/mart/telco/mart_churn_monthly.sql",
    "TEL-003": "transforms/mart/telco/mart_recharge_hourly.sql",
}
EXPECT: dict[str, dict[str, str]] = {
    # Everybody seen in the month instead of the average of the days.
    "TEL-001/monthly_users.yaml": {"step": "V9", "hint": "filters", "first": "V8"},
    # The column in thousand VND holds VND. No metric is wrong, so V8 stays green.
    "TEL-001/plain_vnd.yaml": {"step": "V9", "hint": "units_currency"},
    "TEL-001/test_sims_included.yaml": {"step": "V9", "hint": "filters", "first": "V8"},
    "TEL-002/sixty_days.yaml": {"step": "V9", "hint": "filters"},
    "TEL-002/active_at_end.yaml": {"step": "V9", "hint": "filters", "first": "V8"},
    "TEL-002/port_outs_ignored.yaml": {"step": "V9", "hint": "filters"},
    "TEL-003/raw_channel.yaml": {"step": "V9", "hint": "reference_data"},
    "TEL-003/utc_day.yaml": {"step": "V9", "hint": "time"},
}
# The item of the workbook that holds the rule (LGC-003), for the quirks that live in Excel.
STEPS = "workbook:nap_tien_theo_kenh/power_query/NapTien/steps"
COVERS = {
    "TEL-001/plain_vnd.yaml": {"workbook:arpu/formulas[0]"},
    "TEL-001/test_sims_included.yaml": {"workbook:arpu/pivots/pvtArpu/filters[0]"},
    "TEL-003/utc_day.yaml": {f"{STEPS}[3]"},  # the 7 hours that are added
}


def test_the_files_are_the_planned_ones() -> None:
    assert set(GOLDENS) == set(EXPECT)


@pytest.mark.parametrize("name", EXPECT)
def test_a_golden_expects_what_the_plan_says(name: str) -> None:
    assert name in GOLDENS, f"tests/golden/wrong_transforms/{name} is missing"
    data = raw(GOLDENS[name])
    assert data["expect"] == EXPECT[name]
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
    yield from workspace(tmp_path_factory, "wrong-transforms-telco")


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


@pytest.mark.parametrize("migration", TELCO)
def test_the_reference_sql_fails_nothing(outcomes: Outcomes, migration: str) -> None:
    """The control: without it, a migration that is red anyway would make every golden pass."""
    outcome = outcomes[migration].result()
    assert outcome.first_failed_step is None, describe(outcome)
