"""The parity spec of a migration, merged with its pack profile (SPEC 5.8, 11.1).

`parity.profile` names `packs/<pack>/parity-profiles/<name>.yaml`; the profile fills what the
manifest leaves out and the manifest wins. Keys, measures and attributes must be columns of the
oracle result set (the legacy bundle) and of the target contract; anything else is a usage error
(`ConfigError`, exit 2), which is checked through the CLI in `tests/conformance/verify`.

Each test works on a copy of this repository's artifacts (no estate, no database): the RET-001
manifest gets the golden bundle and a parity block written here, so the tests do not depend on
what the root manifest holds. Only the last test reads the root manifest itself.
"""

from __future__ import annotations

import copy
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from estate_project import Project as Folder
from estate_project import create

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))

from verify_support import FOLDER, MIGRATION, copy_the_rest  # noqa: E402

from harness.core.artifacts.migration import Parity  # noqa: E402
from harness.core.oracle import find_migration  # noqa: E402
from harness.core.parity.spec import resolve  # noqa: E402
from harness.core.project import Project  # noqa: E402
from harness.errors import ConfigError  # noqa: E402

BUNDLE = ROOT / "tests" / "golden" / "bundles" / "RET-001"
WORKBOOK = "workbooks/doanh_thu_theo_thang.workbook.yaml"
MANIFEST = f"{FOLDER}/migration.yaml"

PARITY: dict[str, Any] = {
    "profile": "core/financial_amounts",
    "keys": {"ReportMonth": "report_month", "Region": "region"},
    "measures": {
        "NetRevenueRaw": {"column": "net_revenue", "legacy_expr": "round(NetRevenueRaw, 0)"},
        "OrderCount": {"column": "order_count", "abs_tolerance": 0},
    },
    "cases": [
        {
            "name": "h1_2026",
            "legacy_params": {},
            "legacy_filter": "ReportMonth >= '2026-01' and ReportMonth < '2026-07'",
            "target_filter": "report_month >= '2026-01' and report_month < '2026-07'",
        },
        {
            "name": "feb_boundary",
            "legacy_params": {},
            "legacy_filter": "ReportMonth = '2026-02'",
            "target_filter": "report_month = '2026-02'",
        },
    ],
}

type Change = Callable[[dict[str, Any]], None]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The artifacts of this repository, RET-001 with its golden bundle."""
    root = tmp_path_factory.mktemp("parity-spec") / "project"
    create(root, estate=False)
    copy_the_rest(root)
    legacy = root / FOLDER / "legacy"
    legacy.mkdir(parents=True, exist_ok=True)
    shutil.copy(BUNDLE / "bundle.yaml", legacy / "bundle.yaml")
    shutil.copy(BUNDLE / "vw_ExportMonthlyRevenue.sql", legacy / "vw_ExportMonthlyRevenue.sql")
    (legacy / "workbooks").mkdir(exist_ok=True)
    shutil.copy(ROOT / FOLDER / "legacy" / WORKBOOK, legacy / WORKBOOK)
    return root


def resolved(pristine: Path, folder: Path, change: Change | None = None) -> Parity:
    """Resolve the parity spec of a copy whose parity block went through `change`."""
    root = folder / "project"
    shutil.copytree(pristine, root)

    def edit(manifest: Any) -> None:
        manifest["legacy"]["bundle"] = "legacy/bundle.yaml"
        block: dict[str, Any] = copy.deepcopy(PARITY)
        if change is not None:
            change(block)
        manifest["parity"] = block

    Folder(root).edit(MANIFEST, edit)
    project = Project.load(root)
    return resolve(project, find_migration(project, MIGRATION))


# --- merge --------------------------------------------------------------------------------------


def test_the_profile_fills_what_the_manifest_leaves_out(pristine: Path, tmp_path: Path) -> None:
    """core/financial_amounts: trim strings, tolerance 1 with a reason, fail on totals."""
    parity = resolved(pristine, tmp_path)
    assert isinstance(parity, Parity)
    assert parity.profile == "core/financial_amounts"
    assert parity.normalize.trim_strings is True
    assert parity.normalize.case_insensitive_keys is False
    assert parity.normalize.null_equals_empty is False
    assert parity.fail_on_total is True
    assert parity.max_key_mismatch == 0
    revenue = parity.measures["NetRevenueRaw"]
    assert (revenue.abs_tolerance, revenue.rel_tolerance) == (1, 0)
    assert revenue.reason, "a tolerance taken from the profile keeps the profile's reason"
    assert revenue.column == "net_revenue"
    assert revenue.legacy_expr == "round(NetRevenueRaw, 0)"


def test_the_manifest_wins_over_the_profile(pristine: Path, tmp_path: Path) -> None:
    def change(block: dict[str, Any]) -> None:
        block["fail_on_total"] = False  # explicitly false beats the profile's true
        block["max_key_mismatch"] = 2
        block["normalize"] = {"trim_strings": False}
        block["measures"]["NetRevenueRaw"] |= {"abs_tolerance": 2, "reason": "Manifest reason."}

    parity = resolved(pristine, tmp_path, change)
    assert parity.fail_on_total is False
    assert parity.max_key_mismatch == 2
    assert parity.normalize.trim_strings is False
    assert parity.measures["NetRevenueRaw"].abs_tolerance == 2
    assert parity.measures["NetRevenueRaw"].reason == "Manifest reason."
    assert (
        parity.measures["OrderCount"].abs_tolerance == 0
    )  # the manifest's 0 beats the profile's 1


def test_normalize_merges_key_by_key(pristine: Path, tmp_path: Path) -> None:
    def change(block: dict[str, Any]) -> None:
        block["normalize"] = {"case_insensitive_keys": True}

    parity = resolved(pristine, tmp_path, change)
    assert parity.normalize.case_insensitive_keys is True
    assert parity.normalize.trim_strings is True  # still the profile's


def test_another_profile_gives_its_own_defaults(pristine: Path, tmp_path: Path) -> None:
    def change(block: dict[str, Any]) -> None:
        block["profile"] = "core/counts"

    parity = resolved(pristine, tmp_path, change)
    assert parity.measures["NetRevenueRaw"].abs_tolerance == 0
    assert parity.fail_on_total is True


def test_the_cases_and_keys_of_the_manifest_are_kept(pristine: Path, tmp_path: Path) -> None:
    parity = resolved(pristine, tmp_path)
    assert [case.name for case in parity.cases] == ["h1_2026", "feb_boundary"]
    assert parity.cases[1].target_filter == "report_month = '2026-02'"
    assert parity.keys == {"ReportMonth": "report_month", "Region": "region"}


# --- usage errors -------------------------------------------------------------------------------


@pytest.mark.parametrize("profile", ["core/no_such_profile", "no-such-pack/default"])
def test_an_unknown_profile_is_a_config_error(pristine: Path, tmp_path: Path, profile: str) -> None:
    def change(block: dict[str, Any]) -> None:
        block["profile"] = profile

    with pytest.raises(ConfigError) as caught:
        resolved(pristine, tmp_path, change)
    assert profile.rpartition("/")[2] in str(caught.value) or profile in str(caught.value)


def key_not_in_oracle(block: dict[str, Any]) -> None:
    block["keys"] = {"ReportMonthX": "report_month", "Region": "region"}


def key_not_in_contract(block: dict[str, Any]) -> None:
    block["keys"] = {"ReportMonth": "report_monthx", "Region": "region"}


def measure_not_in_oracle(block: dict[str, Any]) -> None:
    block["measures"]["GrossRevenueX"] = {"column": "net_revenue"}
    del block["measures"]["NetRevenueRaw"]


def measure_not_in_contract(block: dict[str, Any]) -> None:
    block["measures"]["OrderCount"]["column"] = "order_countx"


def attribute_not_in_oracle(block: dict[str, Any]) -> None:
    block["attributes"] = {"RegionNameX": "region"}


def attribute_not_in_contract(block: dict[str, Any]) -> None:
    block["attributes"] = {"Region": "region_namex"}


@pytest.mark.parametrize(
    ("change", "name"),
    [
        (key_not_in_oracle, "ReportMonthX"),
        (key_not_in_contract, "report_monthx"),
        (measure_not_in_oracle, "GrossRevenueX"),
        (measure_not_in_contract, "order_countx"),
        (attribute_not_in_oracle, "RegionNameX"),
        (attribute_not_in_contract, "region_namex"),
    ],
    ids=lambda value: getattr(value, "__name__", str(value)),
)
def test_a_column_that_does_not_exist_is_a_config_error_that_names_it(
    pristine: Path, tmp_path: Path, change: Change, name: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        resolved(pristine, tmp_path, change)
    assert name in str(caught.value)


# --- a measure that the workbook computes -------------------------------------------------------


def computed(**fields: Any) -> Change:
    """Add the measure `NetRevenue`, which the workbook adds to the view with a formula."""

    def change(block: dict[str, Any]) -> None:
        rule = {"column": "net_revenue", "legacy_expr": "round(NetRevenueRaw, 0)"} | fields
        block["measures"]["NetRevenue"] = {k: v for k, v in rule.items() if v is not None}

    return change


def misspelled(block: dict[str, Any]) -> None:
    """An expression does not make a column of a name that nobody has."""
    rule = {"column": "net_revenue", "legacy_expr": "round(NetRevenueRaw, 0)"}
    block["measures"]["NetRevenueX"] = rule


def test_a_column_that_a_formula_adds_needs_no_oracle_column(
    pristine: Path, tmp_path: Path
) -> None:
    parity = resolved(pristine, tmp_path, computed())
    assert set(parity.measures) == {"NetRevenueRaw", "OrderCount", "NetRevenue"}
    assert parity.measures["NetRevenue"].legacy_expr == "round(NetRevenueRaw, 0)"


@pytest.mark.parametrize(
    ("change", "name"),
    [
        (computed(legacy_expr=None), "NetRevenue"),
        (computed(column="net_revenuex"), "net_revenuex"),
        (misspelled, "NetRevenueX"),
    ],
    ids=["no expression", "no target column", "no formula of the workbook"],
)
def test_a_computed_measure_needs_an_expression_a_formula_and_a_target_column(
    pristine: Path, tmp_path: Path, change: Change, name: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        resolved(pristine, tmp_path, change)
    assert name in str(caught.value)


@pytest.mark.parametrize("block_name", ["keys", "attributes"])
def test_a_computed_measure_is_no_key_and_no_attribute(
    pristine: Path, tmp_path: Path, block_name: str
) -> None:
    """Keys and attributes are what the legacy object returned."""

    def change(block: dict[str, Any]) -> None:
        computed()(block)
        block.setdefault(block_name, {})["NetRevenue"] = "region"

    with pytest.raises(ConfigError) as caught:
        resolved(pristine, tmp_path, change)
    assert "NetRevenue" in str(caught.value)


# --- the root manifest --------------------------------------------------------------------------


def test_the_root_parity_block_of_ret001_resolves() -> None:
    """Solved when: `harness verify RET-001` is green; its parity block must resolve first."""
    project = Project.load(ROOT)
    parity = resolve(project, find_migration(project, MIGRATION))
    # The profile of the retail pack since `industry-packs`: equal, where core allows 1 VND.
    assert parity.profile == "retail-ecommerce/retail_sales"
    assert all(measure.abs_tolerance <= 1 for measure in parity.measures.values())
    assert {case.name for case in parity.cases} == {"h1_2026", "feb_boundary"}
    assert parity.keys == {"ReportMonth": "report_month", "Region": "region"}
    assert parity.measures["NetRevenueRaw"].column == "net_revenue"
    assert parity.measures["NetRevenueRaw"].legacy_expr == "round(NetRevenueRaw, 0)"
    assert parity.measures["OrderCount"].column == "order_count"


# --- more usage errors: the block, the profile file, the bundle ----------------------------------


def resolved_manifest(pristine: Path, folder: Path, change: Callable[[Any], None]) -> Parity:
    """Resolve the parity spec of a copy whose whole manifest went through `change`."""
    root = folder / "project"
    shutil.copytree(pristine, root)

    def edit(manifest: Any) -> None:
        manifest["legacy"]["bundle"] = "legacy/bundle.yaml"
        manifest["parity"] = copy.deepcopy(PARITY)
        change(manifest)

    Folder(root).edit(MANIFEST, edit)
    project = Project.load(root)
    return resolve(project, find_migration(project, MIGRATION))


def no_block(manifest: Any) -> None:
    del manifest["parity"]


def block_not_a_mapping(manifest: Any) -> None:
    manifest["parity"] = "core/financial_amounts"


def profile_not_a_string(manifest: Any) -> None:
    manifest["parity"]["profile"] = 5


def no_such_result_set(manifest: Any) -> None:
    manifest["legacy"]["dataset"] = 3


def invalid_block(manifest: Any) -> None:
    manifest["parity"]["cases"] = []  # at least one case (SPEC 5.8)


@pytest.mark.parametrize(
    ("change", "text"),
    [
        (no_block, "parity"),
        (block_not_a_mapping, "parity"),
        (profile_not_a_string, "profile"),
        (no_such_result_set, "3"),
        (invalid_block, "parity"),
    ],
    ids=lambda value: getattr(value, "__name__", str(value)),
)
def test_a_broken_manifest_is_a_config_error(
    pristine: Path, tmp_path: Path, change: Callable[[Any], None], text: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        resolved_manifest(pristine, tmp_path, change)
    assert text in str(caught.value)


def test_an_invalid_profile_file_is_a_config_error(pristine: Path, tmp_path: Path) -> None:
    profile = pristine / "packs" / "core" / "parity-profiles" / "broken_test.yaml"
    profile.write_text("name: broken_test\nmeasures: {abs_tolerance: -1}\nsurprise: 1\n", "utf-8")
    try:

        def change(manifest: Any) -> None:
            manifest["parity"]["profile"] = "core/broken_test"

        with pytest.raises(ConfigError) as caught:
            resolved_manifest(pristine, tmp_path, change)
        assert "broken_test" in str(caught.value)
    finally:
        profile.unlink()
