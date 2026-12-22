"""CON-012 in `harness guard` (SPEC 14): a breaking contract change needs a major version bump.

Breaking: a property removed, its `logicalType` changed, the primary key changed, `required`
changed either way, or `unique` dropped. A version that is not MAJOR.MINOR.PATCH cannot prove a
major bump, so a breaking change with one fails too. Like PCK-003, the label
`oracle-change-approved` does not lower it.
CON-012 applies to land, in, mart and ref contracts (core catalog); system and legacy contracts
describe sources and oracles, which other rules protect.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from git_repo import INPUT, LANDING, REFERENCE, SYSTEM, TARGET, Bases, GitRepo, isolate
from harness.core.guard import GuardReport, check_changes
from harness.interfaces import Finding

LABEL = "oracle-change-approved"
IS_DELETED_IN = (
    "      - {name: is_deleted, logicalType: boolean, required: true, classification: internal, "
    "description: Soft delete flag.}\n"
)
IS_DELETED_LAND = (
    "      - {name: is_deleted, logicalType: boolean, required: true, classification: internal, "
    "description: From IsDeleted.}\n"
)
VALID_TO = "{name: valid_to, logicalType: date, required: false,"
ORDER_ID_IN = (
    "{name: order_id, logicalType: integer, required: true, primaryKey: true, unique: true,"
)
NET_REVENUE = "      - name: net_revenue\n        logicalType: number\n"


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def repo(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    isolate(monkeypatch)
    return bases.copy("approved", tmp_path / "repo")


def con012(report: GuardReport) -> list[Finding]:
    return [f for f in report.findings if f.rule == "CON-012"]


def files(report: GuardReport) -> list[str]:
    return sorted({f.location.partition(":")[0] for f in con012(report)})


def guard(repo: GitRepo, *labels: str) -> GuardReport:
    return check_changes(repo.root, "main", labels)


def remove_mart_property(repo: GitRepo) -> None:
    """Remove `order_count`, the last property of the mart contract."""
    path = repo.root / TARGET
    text = path.read_text(encoding="utf-8")
    start = text.index("      - name: order_count\n")
    end = text.index("slaProperties:")
    path.write_text(text[:start] + text[end:], encoding="utf-8")


# Each breaking change: (contract, old text, new text). `None` means a custom edit.
BREAKING: dict[str, tuple[str, str, str] | None] = {
    "property removed (in)": (INPUT, IS_DELETED_IN, ""),
    "property removed (mart)": None,
    "property removed (land)": (LANDING, IS_DELETED_LAND, ""),
    "logicalType changed (mart)": (
        TARGET, "        logicalType: integer\n", "        logicalType: number\n"
    ),
    "logicalType changed (in)": (
        INPUT, "{name: order_id, logicalType: integer,", "{name: order_id, logicalType: string,"
    ),
    "primary key column dropped (in)": (
        INPUT, ORDER_ID_IN, "{name: order_id, logicalType: integer, required: true, unique: true,"
    ),
    "primary key column added (mart)": (
        TARGET, NET_REVENUE, NET_REVENUE + "        primaryKey: true\n"
    ),
    "required false to true (ref)": (
        REFERENCE, VALID_TO, "{name: valid_to, logicalType: date, required: true,"
    ),
    "required true to false (in)": (
        INPUT, IS_DELETED_IN, IS_DELETED_IN.replace("required: true", "required: false")
    ),
    "unique dropped (in)": (
        INPUT, ORDER_ID_IN,
        "{name: order_id, logicalType: integer, required: true, primaryKey: true,"
    ),
}  # fmt: skip


def make_breaking_change(repo: GitRepo, name: str) -> str:
    """Apply one breaking change and return the changed contract."""
    change = BREAKING[name]
    if change is None:
        remove_mart_property(repo)
        return TARGET
    file, old, new = change
    repo.edit(file, old, new)
    return file


def bump(repo: GitRepo, file: str, version: str) -> None:
    repo.edit(file, "version: 1.0.0", f"version: {version}")


@pytest.mark.parametrize("name", BREAKING)
def test_breaking_change_without_major_bump_fails(repo: GitRepo, name: str) -> None:
    file = make_breaking_change(repo, name)
    report = guard(repo)
    assert files(report) == [file]
    assert all(f.severity == "error" and f.message and f.hint for f in con012(report))
    assert not report.passed


@pytest.mark.parametrize("name", BREAKING)
def test_breaking_change_fails_even_with_the_label(repo: GitRepo, name: str) -> None:
    file = make_breaking_change(repo, name)
    report = guard(repo, LABEL)
    assert report.approved
    assert files(report) == [file]
    assert all(f.severity == "error" for f in con012(report))
    assert not report.passed


@pytest.mark.parametrize("version", ["1.0.1", "1.1.0", "0.9.0", "1.0.0-rc.1"])
def test_bump_below_the_next_major_is_not_enough(repo: GitRepo, version: str) -> None:
    file = make_breaking_change(repo, "property removed (in)")
    bump(repo, file, version)
    assert files(guard(repo)) == [file]


@pytest.mark.parametrize("version", ['"2.0"', "v2.0.0", "draft", '"2"'])
def test_version_that_is_not_semantic_cannot_prove_a_bump(repo: GitRepo, version: str) -> None:
    file = make_breaking_change(repo, "property removed (in)")
    bump(repo, file, version)
    report = guard(repo, LABEL)
    assert files(report) == [file]
    assert "not semantic" in con012(report)[0].message
    assert not report.passed


def test_version_that_is_not_semantic_without_breaking_change_passes(repo: GitRepo) -> None:
    bump(repo, INPUT, "v1.0.1")
    assert con012(guard(repo)) == []


@pytest.mark.parametrize("name", BREAKING)
def test_breaking_change_with_major_bump_passes(repo: GitRepo, name: str) -> None:
    file = make_breaking_change(repo, name)
    bump(repo, file, "2.0.0")
    assert con012(guard(repo)) == []


def test_required_false_to_true_in_an_input_contract(repo: GitRepo) -> None:
    optional = IS_DELETED_IN.replace("required: true", "required: false")
    repo.edit(INPUT, IS_DELETED_IN, optional)
    repo.commit_to_base()
    repo.edit(INPUT, optional, IS_DELETED_IN)
    assert files(guard(repo)) == [INPUT]
    bump(repo, INPUT, "2.0.0")
    assert con012(guard(repo)) == []


def test_committed_change_is_compared_with_the_base(repo: GitRepo) -> None:
    file = make_breaking_change(repo, "logicalType changed (mart)")
    repo.commit()
    assert files(guard(repo)) == [file]


def test_each_changed_contract_is_reported(repo: GitRepo) -> None:
    make_breaking_change(repo, "property removed (in)")
    make_breaking_change(repo, "logicalType changed (mart)")
    assert files(guard(repo)) == sorted([INPUT, TARGET])


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        (TARGET, "description: Region code HN, HCM or DN.", "description: Region: HN, HCM, DN."),
        (TARGET, "purpose: Net revenue excluding VAT", "purpose: Revenue excluding VAT"),
        (INPUT, "description: Soft delete flag.}", "description: True when the row is deleted.}"),
        (TARGET, "{synonym: doanh thu, locale: vi}", "{synonym: doanh thu, locale: vi}\n"
                 "          - {synonym: doanh số, locale: vi}"),
        (TARGET, "latency, value: 1, unit: d}", "latency, value: 2, unit: d}"),
    ],
    ids=["property description", "purpose", "input description", "synonym", "sla"],
)  # fmt: skip
def test_non_breaking_change_needs_no_bump(repo: GitRepo, file: str, old: str, new: str) -> None:
    repo.edit(file, old, new)
    assert con012(guard(repo)) == []


def test_new_optional_property_needs_no_major_bump(repo: GitRepo) -> None:
    added = IS_DELETED_IN + (
        "      - {name: channel_code, logicalType: string, required: false, "
        "classification: internal, description: Sales channel code.}\n"
    )
    repo.edit(INPUT, IS_DELETED_IN, added)
    bump(repo, INPUT, "1.1.0")
    assert con012(guard(repo)) == []


def test_system_contracts_are_out_of_scope(repo: GitRepo) -> None:
    key = "        physicalType: int\n        required: true\n        primaryKey: true"
    repo.edit(SYSTEM, f"        logicalType: integer\n{key}", f"        logicalType: string\n{key}")
    assert con012(guard(repo)) == []


def test_new_contract_needs_no_bump(repo: GitRepo) -> None:
    text = (
        (repo.root / REFERENCE)
        .read_text("utf-8")
        .replace("ref.telco.recharge_channel_map", "ref.telco.recharge_region_map")
    )
    repo.write("catalog/contracts/reference/ref.telco.recharge_region_map.odcs.yaml", text)
    assert con012(guard(repo)) == []


def test_no_change_has_no_finding(repo: GitRepo) -> None:
    assert con012(guard(repo)) == []
