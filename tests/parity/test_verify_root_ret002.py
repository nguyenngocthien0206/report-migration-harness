"""`harness verify RET-002` is green at the root, with committed evidence (`industry-packs`).

Best-selling products: the emulated procedure for the second quarter (top 20) and March (top 10)
of 2026. The ranks of the mart keep the gaps of the gifts that the workbook hides, so `RankNo` is a
measure of parity.
"""

from __future__ import annotations

from root_migrations import RET_002, ROOT
from root_support import RootChecks, manifest_of

EMULATION = ROOT / "tests" / "golden" / "emulation" / "RET-002" / "emulation.sql"


class TestRet002(RootChecks):
    """V1 to V9 and V13, V8 with the metrics of the monthly product mart."""

    root = RET_002


def test_the_golden_answers_have_ranks_with_gaps() -> None:
    """Otherwise a mart that ranks after it drops the gifts would pass as well."""
    for case in RET_002.cases:
        ranks = [int(row["RankNo"]) for row in RET_002.golden(case)]
        assert ranks == sorted(ranks)
        assert ranks != list(range(1, len(ranks) + 1)), case


def test_ranks_and_quantities_are_compared_without_tolerance() -> None:
    _, manifest = manifest_of(RET_002)
    measures = manifest.data["parity"]["measures"]
    for name in ("RankNo", "QuantityNet"):
        found = {key: measures[name].get(key) for key in ("abs_tolerance", "rel_tolerance")}
        assert found["abs_tolerance"] == 0, "written down, so that no profile adds one"
        assert not found["rel_tolerance"]


def test_the_oracle_is_the_reviewed_emulation() -> None:
    """SPEC 6.6: the emulation that the owner reviewed in `legacy-oracle`, not another one."""
    path = ROOT / RET_002.folder / "legacy" / "emulation.sql"
    assert path.is_file(), path
    assert path.read_bytes() == EMULATION.read_bytes()
