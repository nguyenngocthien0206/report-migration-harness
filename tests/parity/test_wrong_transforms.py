"""Wrong transforms fail at their intended step with their intended hint (SPEC 15.5, 24 crit. 4).

Solved when: "Each wrong transform fails at its intended step with the right hint category" and
"SPEC 24 criterion 4 passes for the migrations that exist".

Every `tests/golden/wrong_transforms/<ID>/<name>.yaml` is a plausible wrong version of a reference
transform: `replaces` maps transform files to full replacement canonical SQL, and `expect` names
the step that must fail, with its Appendix D hint (V9) or its quality rule (V7). It is the first
step that fails, unless `first: V8` says that the metric of the mart is wrong as well (since
`industry-packs` the marts name pack metrics, and V8 runs before V9), or `first: V5b` that a row is
there twice. The runner
`harness.core.parity.wrong` copies a verify workspace, applies the replacement and runs verify.
`test_quirk_coverage.py` maps the quirks to the files.

The checks of the files and of the loader here are for every migration. The verify runs here are
those of the retail ones; the modules of `RUN_IN` have the others.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from estate_project import Project
from parity_support import CATEGORIES
from root_migrations import ROOT
from ruamel.yaml import YAML
from verify_support import MART_SQL, workspace
from wrong_support import (
    FILES,
    FIRST,
    WRONG,
    Outcomes,
    assert_as_expected,
    describe,
    files_of,
    raw,
    run_all,
)

from estate.catalog import REPORTS
from harness.core.parity.wrong import load_wrong
from harness.errors import ConfigError

IDS = [str(path.relative_to(WRONG)) for path in FILES]
STEPS = ("V9", "V8", "V7")
RETAIL = files_of("RET")
# Every golden has to run in one module, and each module is a part of its own in CI.
RUN_IN = {
    "RET": "test_wrong_transforms.py",
    "TEL": "test_wrong_transforms_telco.py",
    "MKT": "test_wrong_transforms_marketing.py",
}

# SPEC 15.5, RET-001 "Hidden quirks", by the quirk ids of the demo catalog -> the files that
# break each of them. Written by hand; the test below checks the catalog has no other quirk.
RET_001_QUIRKS: dict[str, tuple[str, ...]] = {
    "vat": ("no_vat",),  # VAT /1.1 [SQL]
    "pending": ("pending_excluded",),  # pending included [SQL]
    "cancelled": ("cancelled_included",),  # cancelled excluded [SQL]
    "deleted": ("deleted_included",),  # soft-deleted excluded [SQL]
    "round_after_sum": ("round_per_row",),  # rounding after sum [Excel formula]
    "region_trim": ("untrimmed_region",),  # region trimmed [SQL]
}
# Not a quirk of SPEC 15.5, but a rule of the reference transform (month in business time).
RET_001_EXTRA = ("utc_month",)
# The plan of the problem: what each RET-001 file must give.
RET_001_EXPECT: dict[str, dict[str, str]] = {
    "round_per_row": {"step": "V9", "hint": "rounding"},
    "no_vat": {"step": "V9", "hint": "units_currency"},
    "cancelled_included": {"step": "V9", "hint": "filters"},
    "pending_excluded": {"step": "V9", "hint": "filters"},
    "deleted_included": {"step": "V9", "hint": "filters"},
    "utc_month": {"step": "V9", "hint": "time"},
    "untrimmed_region": {"step": "V7", "rule": "mart_rev_region_valid"},
}
# Only quirks located in Excel have a workbook item to cover (LGC-003, Q-065).
RET_001_COVERS = {"round_per_row": ["workbook:doanh_thu_theo_thang/formulas[0]"]}
RET_001_TRANSFORMS = {
    "transforms/mart/retail/mart_monthly_net_revenue.sql",
    "transforms/staging/sales/stg_salesdb__sales_order.sql",
}


def code_lines(text: str) -> list[str]:
    """Lines of SQL without blank lines and whole-line comments."""
    lines = [line.rstrip() for line in text.splitlines()]
    return [line for line in lines if line.strip() and not line.strip().startswith("--")]


# --- the golden files themselves (no verify run) -------------------------------------------------


def test_there_are_wrong_transforms() -> None:
    assert FILES, f"no wrong transform under {WRONG}"


def test_every_ret001_quirk_of_spec_15_5_has_a_wrong_transform() -> None:
    catalog = {quirk.id for quirk in REPORTS["RET-001"].quirks}
    assert set(RET_001_QUIRKS) == catalog, "the demo catalog and SPEC 15.5 list other quirks"
    present = {path.stem for path in (WRONG / "RET-001").glob("*.yaml")}
    for quirk, names in RET_001_QUIRKS.items():
        assert set(names) & present, f"quirk `{quirk}` has no wrong transform among {names}"


def test_the_ret001_files_are_the_planned_ones() -> None:
    present = {path.stem for path in (WRONG / "RET-001").glob("*.yaml")}
    planned = {name for names in RET_001_QUIRKS.values() for name in names} | set(RET_001_EXTRA)
    assert present == planned
    assert set(RET_001_EXPECT) == planned


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_golden_is_well_formed(path: Path) -> None:
    data = raw(path)
    assert set(data) <= {"migration", "description", "covers", "replaces", "expect"}, sorted(data)
    assert data["migration"] == path.parent.name, "a file counts only in its migration's folder"
    assert str(data.get("description") or "").strip()
    assert isinstance(data.get("covers", []), list)
    assert data["replaces"], "a wrong transform changes at least one transform file"
    expect = data["expect"]
    assert expect["step"] in STEPS
    if expect["step"] == "V9":
        assert set(expect) - {"first"} == {"step", "hint"}, expect
        assert expect["hint"] in CATEGORIES, expect
        assert expect.get("first", "V8") in FIRST, expect
    else:
        assert set(expect) == {"step", "rule"} and expect["rule"], expect
    load_wrong(path)  # the runner accepts it


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_golden_is_the_correct_sql_with_one_change(path: Path) -> None:
    """Each replacement is a full file of the project that differs in a line or two."""
    for file, sql in raw(path)["replaces"].items():
        current = ROOT / file
        assert current.is_file(), f"{file} is no file of the project"
        assert file.endswith(".sql") and file.startswith("transforms/"), file
        before, after = code_lines(current.read_text(encoding="utf-8")), code_lines(sql)
        changed = [
            line
            for line in difflib.unified_diff(before, after, lineterm="", n=0)
            if line[:1] in "+-" and not line.startswith(("+++", "---"))
        ]
        assert changed, f"{path.name}: {file} is not changed"
        assert len(changed) <= 4, f"{path.name}: more than one change in {file}: {changed}"


@pytest.mark.parametrize("name", sorted(RET_001_EXPECT))
def test_ret001_goldens_expect_what_the_plan_says(name: str) -> None:
    data = raw(WRONG / "RET-001" / f"{name}.yaml")
    # `first` is not in the plan: whether the fixtures of the metric see the mistake as well is
    # theirs to say, and the run below proves it.
    expect = {key: value for key, value in data["expect"].items() if key != "first"}
    assert expect == RET_001_EXPECT[name]
    assert list(data.get("covers") or []) == RET_001_COVERS.get(name, [])
    assert set(data["replaces"]) <= RET_001_TRANSFORMS


# --- the loader refuses bad files ---------------------------------------------------------------

GOOD = WRONG / "RET-001" / "no_vat.yaml"


def bad(data: dict[str, Any], change: Mapping[str, Any]) -> dict[str, Any]:
    out = {**data, **change}
    return {key: value for key, value in out.items() if value is not None}


@pytest.mark.parametrize(
    "change",
    [
        {"expect": None},
        {"replaces": None},
        {"replaces": {}},
        {"migration": None},
        {"expect": {"step": "V9"}},
        {"expect": {"step": "V9", "hint": "legacy_bug"}},  # never a category
        {"expect": {"step": "V9", "hint": "weather"}},
        {"expect": {"step": "V7"}},
        {"expect": {"step": "V42", "hint": "filters"}},
        {"expect": {"step": "V9", "hint": "filters", "colour": "red"}},
        {"surprise": True},
        {"replaces": {"transforms/mart/retail/mart_monthly_net_revenue.sql": 42}},
    ],
    ids=lambda change: ",".join(f"{k}={v}" for k, v in change.items()),
)
def test_load_wrong_refuses_a_bad_file(tmp_path: Path, change: dict[str, Any]) -> None:
    data = bad(raw(GOOD), change)
    path = tmp_path / "RET-001" / "bad.yaml"
    path.parent.mkdir()
    with path.open("w", encoding="utf-8") as stream:
        YAML().dump(data, stream)
    with pytest.raises(ConfigError):
        load_wrong(path)


def test_load_wrong_refuses_a_file_that_is_no_yaml(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("migration: [RET-001\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_wrong(path)


# --- running them -------------------------------------------------------------------------------

CONTROL = "control"  # the correct SQL as a "wrong" transform: nothing fails
MISLABELLED = "mislabelled"  # no VAT, but expecting rounding


def extra_files(folder: Path) -> dict[str, Path]:
    """Two files that the runner must judge as not as expected."""
    folder.mkdir(parents=True, exist_ok=True)
    correct = (ROOT / MART_SQL).read_text(encoding="utf-8")
    control = {
        "migration": "RET-001",
        "description": "The reference SQL itself.",
        "covers": [],
        "replaces": {MART_SQL: correct + "-- unchanged\n"},
        "expect": {"step": "V9", "hint": "filters"},
    }
    mislabelled = {**raw(WRONG / "RET-001" / "no_vat.yaml")}
    mislabelled["expect"] = {"step": "V9", "hint": "rounding", "first": "V8"}
    found = {}
    for name, data in ((CONTROL, control), (MISLABELLED, mislabelled)):
        path = folder / "RET-001" / f"{name}.yaml"
        path.parent.mkdir(exist_ok=True)
        with path.open("w", encoding="utf-8") as stream:
            YAML().dump(data, stream)
        found[name] = path
    return found


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "wrong-transforms")


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Outcomes:
    """One outcome per retail golden (by its id) and per extra file (by its name)."""
    return run_all(pristine, RETAIL | extra_files(pristine.root.with_name("extra")))


def test_every_golden_runs_in_one_module() -> None:
    assert {path.parent.name.partition("-")[0] for path in FILES} <= set(RUN_IN)
    for prefix, module in RUN_IN.items():
        text = Path(__file__).with_name(module).read_text(encoding="utf-8")
        assert f'files_of("{prefix}")' in text, module


@pytest.mark.parametrize("name", RETAIL)
def test_wrong_transform_fails_at_its_intended_step_with_its_intended_hint(
    outcomes: Outcomes, name: str
) -> None:
    assert_as_expected(outcomes[name].result(), RETAIL[name])


def test_the_reference_sql_fails_nothing_and_is_not_as_expected(outcomes: Outcomes) -> None:
    """Also proves that V9 is green on the workspace: a wrong transform must make it fail."""
    outcome = outcomes[CONTROL].result()
    assert outcome.first_failed_step is None, describe(outcome)
    assert outcome.as_expected is False


def test_a_wrong_expectation_is_not_as_expected(outcomes: Outcomes) -> None:
    outcome = outcomes[MISLABELLED].result()
    # The mart without `/ 1.1` is not `net_revenue` either, so V8 fails before V9. The rules are
    # those of V9 all the same.
    assert outcome.first_failed_step == "V8", describe(outcome)
    assert "V9/units_currency" in outcome.rules, describe(outcome)
    assert outcome.as_expected is False


def test_the_runner_leaves_the_workspace_alone(outcomes: Outcomes, pristine: Project) -> None:
    for future in outcomes.values():
        future.exception()
    assert (pristine.root / MART_SQL).read_text(encoding="utf-8") == (ROOT / MART_SQL).read_text(
        encoding="utf-8"
    )
