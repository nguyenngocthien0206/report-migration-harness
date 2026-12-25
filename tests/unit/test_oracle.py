"""Solved when: a changed oracle hash is detected (SPEC 9, D-046)."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from git_repo import (
    ANALYSIS,
    BUNDLE,
    EVIDENCE,
    FIGURES,
    FOLDER,
    INGEST,
    INPUT,
    LEGACY,
    LEGACY_SQL,
    MANIFEST,
    MART_SQL,
    RECON_L2,
    RECON_L4,
    SIGNOFF,
    STAGING_SQL,
    TARGET,
    WORKBOOK,
    append_history,
    put_at_state,
    replace_once,
)
from harness.core.lint import lint
from harness.core.loading import parse_yaml
from harness.core.oracle import oracle_hash
from harness.core.project import Project
from harness.errors import HarnessError

type Change = Callable[[Path], None]

STATES = ("analyzed", "specified")


def current(root: Path, state: str) -> str:
    return oracle_hash(Project.load(root), "RET-001", state)


def current_or_error(root: Path, state: str) -> str:
    """A missing part may give another hash or a typed error, but never the old hash."""
    try:
        return current(root, state)
    except HarnessError:
        return "error"


def line_added(file: str) -> Change:
    def change(root: Path) -> None:
        path = root / file
        path.write_bytes(path.read_bytes() + b"# changed\n")

    return change


def in_manifest(old: str, new: str) -> Change:
    return lambda root: replace_once(root / MANIFEST, old, new)


def new_file(file: str, data: bytes = b"new\n") -> Change:
    def change(root: Path) -> None:
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).write_bytes(data)

    return change


def renamed(old: str, new: str) -> Change:
    def change(root: Path) -> None:
        (root / old).rename(root / new)

    return change


def deleted(file: str) -> Change:
    return lambda root: (root / file).unlink()


# Protected from `analyzed`, so also from `specified`.
LEGACY_SIDE: dict[str, Change] = {
    "legacy SQL": line_added(LEGACY_SQL),
    "bundle": line_added(BUNDLE),
    "workbook bundle": line_added(WORKBOOK),
    "new legacy file": new_file(f"{FOLDER}/legacy/emulation.sql"),
    "new binary file": new_file(f"{FOLDER}/legacy/snapshot/h1.parquet", b"\x00\xff"),
    "new hidden file": new_file(f"{FOLDER}/legacy/snapshot/.h1.csv"),
    "renamed legacy file": renamed(LEGACY_SQL, f"{FOLDER}/legacy/vw_Other.sql"),
    "deleted legacy file": deleted(WORKBOOK),
    "legacy contract": line_added(LEGACY),
    "postfilter": in_manifest("postfilter: null", "postfilter: \"Region <> 'HN'\""),
    "removed duplicates": in_manifest(
        "postfilter: null", "postfilter: null\n    deduplicate: [ReportMonth, Region]"
    ),
    "emulation": in_manifest("emulation: null", "emulation: legacy/emulation.sql"),
    "oracle mode": in_manifest("mode: emulated", "mode: live"),
    "other legacy contract": in_manifest(
        "contract: legacy.retail.ret_001_vw_export_monthly_revenue", "contract: legacy.retail.other"
    ),
}

# Protected from `specified` only.
TARGET_SIDE: dict[str, Change] = {
    "target contract": line_added(TARGET),
    "other target contract": in_manifest(
        "contract: mart.retail.monthly_net_revenue", "contract: mart.retail.other"
    ),
    "tolerance": in_manifest("abs_tolerance: 1\n", "abs_tolerance: 1000\n"),
    "parity case": in_manifest("\"report_month = '2026-02'\"", "\"report_month = '2026-03'\""),
    "key mismatch": in_manifest("max_key_mismatch: 0", "max_key_mismatch: 5"),
    "accepted difference": in_manifest(
        "accepted_differences: []",
        "accepted_differences:\n"
        "  - {case: feb_boundary, key: {region: HN}, measure: NetRevenueRaw, reason: Agreed., "
        'approved_by: retail-owner@example.com, approved_on: "2026-12-20"}',
    ),
    "dropped recon": in_manifest("  - rec.l4.retail.finance_close\n", ""),
    "L2 recon spec": line_added(RECON_L2),
    "L4 recon spec": line_added(RECON_L4),
    "control figure": line_added(FIGURES),
}


# --- what the hash covers -------------------------------------------------------------------------


def test_hash_has_the_documented_form_and_is_stable(examples: Path, project: Path) -> None:
    for state in STATES:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", current(examples, state))
        # The place of the project on disk does not matter.
        assert current(examples, state) == current(project, state)


def test_hash_accepts_the_manifest_instead_of_the_id(examples: Path) -> None:
    project = Project.load(examples)
    manifest = project.artifacts[MANIFEST]
    for state in STATES:
        assert oracle_hash(project, manifest, state) == oracle_hash(project, "RET-001", state)


def test_scope_grows_at_specified(examples: Path) -> None:
    assert current(examples, "analyzed") != current(examples, "specified")
    assert current(examples, "ingestion_ready") == current(examples, "analyzed")
    assert current(examples, "approved") == current(examples, "specified")


@pytest.mark.parametrize("change", LEGACY_SIDE.values(), ids=LEGACY_SIDE.keys())
def test_changed_legacy_oracle_changes_the_hash(project: Path, change: Change) -> None:
    before = {state: current(project, state) for state in STATES}
    change(project)
    for state, value in before.items():
        assert current_or_error(project, state) != value, state


@pytest.mark.parametrize("change", TARGET_SIDE.values(), ids=TARGET_SIDE.keys())
def test_changed_target_oracle_changes_the_hash_of_specified_only(
    project: Path, change: Change
) -> None:
    analyzed, specified = current(project, "analyzed"), current(project, "specified")
    change(project)
    assert current(project, "analyzed") == analyzed
    assert current_or_error(project, "specified") != specified


@pytest.mark.parametrize("file", [LEGACY, TARGET, FIGURES, RECON_L4])
def test_deleted_oracle_is_never_the_same_oracle(project: Path, file: str) -> None:
    before = current(project, "specified")
    (project / file).unlink()
    assert current_or_error(project, "specified") != before


def test_two_files_that_swap_their_content_change_the_hash(project: Path) -> None:
    first, second = project / LEGACY_SQL, project / WORKBOOK
    before = current(project, "analyzed")
    one, two = first.read_bytes(), second.read_bytes()
    first.write_bytes(two)
    second.write_bytes(one)
    assert current_or_error(project, "analyzed") != before


# --- what it does not cover -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "file", [ANALYSIS, EVIDENCE, SIGNOFF, MART_SQL, STAGING_SQL, INGEST, INPUT]
)
def test_other_files_keep_the_hash(project: Path, file: str) -> None:
    before = current(project, "specified")
    line_added(file)(project)
    assert current(project, "specified") == before


@pytest.mark.parametrize(
    ("file", "copy", "old", "new"),
    [
        (RECON_L4, "other.recon.yaml", "id: rec.l4.retail.finance_close",
         "id: rec.l4.retail.other"),
        (FIGURES, "2026-03.yaml", 'period: "2026-02"', 'period: "2026-03"'),
        (TARGET, "mart.retail.other.odcs.yaml", "id: mart.retail.monthly_net_revenue",
         "id: mart.retail.other"),
    ],
)  # fmt: skip
def test_unused_neighbour_keeps_the_hash(
    project: Path, file: str, copy: str, old: str, new: str
) -> None:
    before = current(project, "specified")
    text = (project / file).read_text(encoding="utf-8")
    assert text.count(old) == 1
    ((project / file).parent / copy).write_text(text.replace(old, new), encoding="utf-8")
    assert current(project, "specified") == before


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("title: Monthly net revenue by region", "title: Net revenue"),
        ("priority: high", "priority: low"),
        ("fail_on_total: false", "fail_on_total: false   # totals are only reported"),
        ("  system: salesdb\n  tool: sqlserver_object\n",
         "  tool: sqlserver_object\n  system: salesdb\n"),
        ("keys: {ReportMonth: report_month, Region: region}",
         "keys:\n    Region: region\n    ReportMonth: report_month"),
    ],
    ids=["title", "priority", "comment", "key order", "layout"],
)  # fmt: skip
def test_harmless_manifest_change_keeps_the_hash(project: Path, old: str, new: str) -> None:
    before = [current(project, state) for state in STATES]
    replace_once(project / MANIFEST, old, new)
    assert [current(project, state) for state in STATES] == before


def test_recording_the_hash_does_not_change_it(project: Path) -> None:
    before = [current(project, state) for state in STATES]
    append_history(project, "shadow", f', oracle_hash: "{before[1]}"')
    assert [current(project, state) for state in STATES] == before


def test_line_endings_do_not_change_the_hash(project: Path) -> None:
    before = [current(project, state) for state in STATES]
    for file in (LEGACY_SQL, BUNDLE, WORKBOOK, LEGACY, TARGET, RECON_L4, FIGURES, MANIFEST):
        path = project / file
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert [current(project, state) for state in STATES] == before


def test_binary_files_are_hashed_as_bytes(project: Path) -> None:
    snapshot = project / FOLDER / "legacy" / "snapshot" / "h1.parquet"
    snapshot.parent.mkdir()
    snapshot.write_bytes(b"PAR1\x00\xff\r\n\xfe\x00PAR1")
    before = current(project, "analyzed")
    snapshot.write_bytes(b"PAR1\x00\xff\n\xfe\x00PAR1")
    assert current(project, "analyzed") != before


# --- lint compares the recorded hash --------------------------------------------------------------


def oracle_findings(root: Path) -> list[str]:
    found = [f for f in lint(root).findings if f.rule == "V2/oracle"]
    assert all(f.severity == "error" and f.message for f in found)
    return [f.location for f in found]


def at_entry(root: Path, text: str) -> str:
    """Return the location of the only manifest line with this text."""
    lines = (root / MANIFEST).read_text(encoding="utf-8").splitlines()
    (number,) = [number for number, line in enumerate(lines, 1) if text in line]
    return f"{MANIFEST}:{number}"


def test_recorded_hashes_of_the_example_are_real(examples: Path) -> None:
    history = parse_yaml((examples / MANIFEST).read_text(encoding="utf-8")).data["history"]
    recorded = {entry["to"]: entry["oracle_hash"] for entry in history if "oracle_hash" in entry}
    assert recorded == {state: current(examples, state) for state in STATES}


def test_lint_passes_on_an_unchanged_oracle(project: Path) -> None:
    assert lint(project).findings == ()
    put_at_state(project, "ingestion_ready")
    assert oracle_findings(project) == []


@pytest.mark.parametrize(
    "change", [*LEGACY_SIDE.values(), *TARGET_SIDE.values()], ids=[*LEGACY_SIDE, *TARGET_SIDE]
)
def test_lint_reports_a_changed_oracle_at_the_recorded_hash(project: Path, change: Change) -> None:
    change(project)
    assert oracle_findings(project) == [at_entry(project, "to: specified,")]


def test_lint_uses_the_scope_of_the_recorded_state(project: Path) -> None:
    """Before `specified` the target contract is a draft, but the legacy side is fixed."""
    put_at_state(project, "ingestion_ready")
    line_added(TARGET)(project)
    assert oracle_findings(project) == []
    line_added(LEGACY)(project)
    assert oracle_findings(project) == [at_entry(project, "to: analyzed,")]


def test_lint_without_a_recorded_hash_has_nothing_to_compare(project: Path) -> None:
    put_at_state(project, "extracted")
    line_added(LEGACY_SQL)(project)
    line_added(TARGET)(project)
    assert oracle_findings(project) == []


def test_lint_compares_the_last_recorded_hash(project: Path) -> None:
    """An approved change is recorded again, so the older entry no longer matches."""
    line_added(TARGET)(project)
    new = current(project, "specified")
    append_history(project, "ingestion_ready", ", note: new contract")
    append_history(project, "specified", f', oracle_hash: "{new}"')
    assert oracle_findings(project) == []
    line_added(TARGET)(project)
    assert oracle_findings(project) == [at_entry(project, new)]


def test_after_moving_back_only_hashes_up_to_the_state_count(project: Path) -> None:
    """The target is a draft again, but the analysis is still approved."""
    append_history(project, "ingestion_ready", ", note: new tolerance")
    line_added(TARGET)(project)
    assert oracle_findings(project) == []
    line_added(LEGACY)(project)
    assert oracle_findings(project) == [at_entry(project, "from: extracted, to: analyzed,")]
    append_history(project, "extracted", ", note: the view changed")
    assert oracle_findings(project) == []


def test_blocked_migration_keeps_its_oracle(project: Path) -> None:
    append_history(project, "blocked", ", note: waiting")
    assert oracle_findings(project) == []
    line_added(TARGET)(project)
    assert oracle_findings(project) == [at_entry(project, "to: specified,")]


def test_blocked_counts_as_the_state_before_it(project: Path) -> None:
    append_history(project, "ingestion_ready", ", note: new tolerance")
    append_history(project, "blocked", ", note: waiting")
    line_added(TARGET)(project)
    assert oracle_findings(project) == []


def test_lint_of_the_manifest_alone_sees_the_change(project: Path) -> None:
    """The check after an agent edit lints one file."""
    line_added(TARGET)(project)
    rules = {f.rule for f in lint(project, [project / MANIFEST]).findings}
    assert "V2/oracle" in rules


# --- ways around the hash -------------------------------------------------------------------------


@pytest.mark.parametrize("state", STATES)
def test_approval_without_a_hash_is_reported(project: Path, state: str) -> None:
    """A state that was written by hand has no hash."""
    put_at_state(project, state)
    path = project / MANIFEST
    text = path.read_text(encoding="utf-8")
    entry = next(line for line in text.splitlines() if f" to: {state}," in line)
    replace_once(path, entry, re.sub(r', oracle_hash: "[^"]+"', "", entry))
    assert oracle_findings(project) == [at_entry(project, f" to: {state},")]


def test_skipped_approval_is_reported(project: Path) -> None:
    """After a new analysis the old specification no longer counts."""
    append_history(project, "extracted", ", note: start again")
    append_history(project, "analyzed", f', oracle_hash: "{current(project, "analyzed")}"')
    assert oracle_findings(project) == []
    append_history(project, "approved")
    assert len(oracle_findings(project)) == 1


def test_hash_of_a_step_back_does_not_count(project: Path) -> None:
    line_added(TARGET)(project)
    new = current(project, "specified")
    append_history(project, "specified", f', oracle_hash: "{new}"')
    assert len(oracle_findings(project)) == 1


@pytest.mark.parametrize("state", ["extracted", "approved"])
def test_emulation_outside_legacy_is_reported(project: Path, state: str) -> None:
    """Such an oracle would be a file that the agent may edit."""
    put_at_state(project, state)
    in_manifest("emulation: null", f"emulation: ../../{MART_SQL}")(project)
    assert at_entry(project, "emulation: ../../") in oracle_findings(project)


@pytest.mark.parametrize("folder", [True, False])
def test_link_in_legacy_is_reported(project: Path, folder: bool) -> None:
    """The content behind a folder link is not part of the hash."""
    put_at_state(project, "extracted")
    target = project / (MART_SQL.rpartition("/")[0] if folder else MART_SQL)
    (project / FOLDER / "legacy" / "snapshot").symlink_to(target)
    assert len(oracle_findings(project)) == 1


def test_second_contract_with_the_id_changes_the_hash(project: Path) -> None:
    before = current(project, "specified")
    text = (project / TARGET).read_text(encoding="utf-8")
    new_file("catalog/contracts/aaa/x.odcs.yaml", f"{text}# looser\n".encode())(project)
    assert current(project, "specified") != before


def test_second_migration_with_the_id_is_an_error(project: Path) -> None:
    text = (project / MANIFEST).read_bytes()
    new_file("migrations/RET-001-a/migration.yaml", text)(project)
    with pytest.raises(HarnessError, match="RET-001-a"):
        current(project, "specified")


def test_file_name_cannot_stand_for_two_files(project: Path) -> None:
    """The listing has one line per file, so a line break in a name must not add one."""
    first, second = f"{FOLDER}/legacy/a.txt", f"{FOLDER}/legacy/b.txt"
    new_file(first, b"1\n")(project)
    new_file(second, b"2\n")(project)
    before = current(project, "analyzed")
    (project / second).unlink()
    (project / first).unlink()
    digest = hashlib.sha256(b"2\n").hexdigest()
    new_file(f"{FOLDER}/legacy/a.txt\n{digest}  file:legacy/b.txt", b"1\n")(project)
    assert current(project, "analyzed") != before


@pytest.mark.parametrize("folder", [FOLDER, f"{FOLDER}/legacy"])
def test_linked_folder_is_reported(project: Path, folder: str) -> None:
    """Nothing below such a link is part of the hash."""
    put_at_state(project, "extracted")
    moved = project / "elsewhere"
    (project / folder).rename(moved)
    (project / folder).symlink_to(moved, target_is_directory=True)
    if folder == FOLDER:  # the project does not follow it, so there is no migration
        with pytest.raises(HarnessError):
            current(project, "analyzed")
    else:
        assert len(oracle_findings(project)) >= 1


def test_emulation_that_the_hash_leaves_out_is_reported(project: Path) -> None:
    put_at_state(project, "extracted")
    new_file(f"{FOLDER}/legacy/.DS_Store")(project)
    in_manifest("emulation: null", "emulation: legacy/.DS_Store")(project)
    assert len(oracle_findings(project)) == 1


def test_control_figure_in_another_spelling_is_hashed(project: Path) -> None:
    replace_once(project / RECON_L4, "reconciliations/control", "./reconciliations/control")
    before = current(project, "specified")
    line_added(FIGURES)(project)
    assert current(project, "specified") != before
