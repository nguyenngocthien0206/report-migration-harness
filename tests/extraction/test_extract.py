"""`harness extract <ID>` writes the legacy bundle of one migration (SPEC 5.4, 6.2, 6.3, 9).

Solved when (legacy-sql-extraction):
- `harness extract <ID>` matches golden object bundles for all 8
- the TEL-002 upstream ETL procedure is detected and attached

The golden files come from the tool, so every bundle is also compared with the tables in
`estate_table.py` and `estate_shapes.py`, which are written by hand.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from estate_shapes import SHAPES
from estate_table import (
    FEATURES,
    LIST_FEATURES,
    LOADER,
    OBJECTS,
    QUARTER_START,
    REPORT_OBJECTS,
    ROOT,
    expected_columns,
    full_names,
    source_file,
)
from extraction_cli import (
    PLAN,
    SMALL_ETL,
    SOURCES,
    answers,
    assert_lint_passes,
    edit_entry,
    edit_yaml,
    harness,
    load,
    manifests,
    migration,
    plan,
    replace,
    scaffolded,
    scan,
    small_project,
    snapshot,
)

from harness.core.oracle import file_digest

GOLDEN = ROOT / "tests" / "golden" / "bundles"
# The definitions next to the bundle: the object itself, then what it depends on.
FILES = {report: [name.rpartition(".")[2]] for report, name in REPORT_OBJECTS.items()}
FILES["RET-003"].append("fn_QuarterStart")
FILES["TEL-002"].append("usp_LoadSubscriberDaily")
COMMENT = "# the owner is on leave until March\n"
VIEW = "SalesDB/views/dbo.vw_ExportMonthlyRevenue.sql"


@pytest.fixture(scope="module")
def outputs() -> dict[str, Any]:
    """What each `extract` printed, filled by `extracted`."""
    return {}


@pytest.fixture(scope="module")
def extracted(tmp_path_factory: pytest.TempPathFactory, outputs: dict[str, Any]) -> Path:
    """The demo estate with eight migrations, all extracted but still `inventoried`. Read only."""
    root = scaffolded(tmp_path_factory.mktemp("extracted"))
    manifest = migration(root, "RET-001") / "migration.yaml"
    replace(manifest, "owner: ", f"{COMMENT}owner: ")
    for report in REPORT_OBJECTS:
        outputs[report] = harness(root, "extract", report)
    return root


@pytest.fixture
def project(extracted: Path, tmp_path: Path) -> Path:
    """An extracted project that a test may change. Hides the shared fixture of that name."""
    return Path(shutil.copytree(extracted, tmp_path / "project"))


def bundle_of(root: Path, report: str) -> Any:
    return load(migration(root, report) / "legacy" / "bundle.yaml")


# --- extract matches golden object bundles for all 8 ----------------------------------------------


def without_time(text: bytes) -> bytes:
    cut, count = re.subn(rb"^extracted_at: .*\n", b"", text, flags=re.M)
    assert count == 1, "one line says when it was extracted"
    return cut


@pytest.mark.parametrize("report", REPORT_OBJECTS)
def test_matches_golden_bundle(extracted: Path, report: str) -> None:
    if not (GOLDEN / report).exists():
        if os.environ.get("HARNESS_WRITE_GOLDEN") != "1":
            pytest.fail(
                f"there is no golden bundle for {report} (HARNESS_WRITE_GOLDEN=1 writes it)"
            )
        shutil.copytree(migration(extracted, report) / "legacy", GOLDEN / report)
        pytest.skip(f"wrote the bundle of {report}: review it, then run again")
    golden = snapshot(GOLDEN / report)
    found = snapshot(migration(extracted, report) / "legacy")
    assert set(found) == set(golden)
    assert without_time(found.pop("bundle.yaml")) == without_time(golden.pop("bundle.yaml"))
    assert found == golden


@pytest.mark.parametrize("report", REPORT_OBJECTS)
def test_bundle_matches_the_table_written_by_hand(extracted: Path, report: str) -> None:
    name = REPORT_OBJECTS[report]
    expected, bundle = OBJECTS[name], bundle_of(extracted, report)
    database, schema, short = name.split(".")
    obj = bundle["object"]
    assert (obj["database"], obj["schema"], obj["name"]) == (database, schema, short)
    assert obj["type"] == expected.kind
    assert obj["server_hint"] == database.lower(), "the connection of the database"
    assert obj["definition_file"] == f"legacy/{short}.sql"
    assert obj["definition_sha256"] == file_digest(source_file(name))
    assert [(p["name"], p["type"]) for p in bundle["parameters"]] == list(expected.parameters)
    (result,) = bundle["result_sets"]
    assert (result["index"], result["source"]) == (0, "inferred")
    columns = [(c["name"], c["type"], c["nullable"]) for c in result["columns"]]
    assert columns == [tuple(column) for column in SHAPES[name]]
    features = bundle["procedural_features"]
    used = {feature for feature in LIST_FEATURES if features[feature]}
    assert used == set(FEATURES.get(name, {}))
    assert features["multiple_result_sets"] is False
    assert (bundle["role"], bundle["parse_status"]) == ("export", "complete")
    assert not bundle.get("needs_human_review")
    assert bundle["lineage"] == {
        "reads": full_names(name, expected.reads),
        "writes": [],
        "columns": expected_columns(name),
        "depends_on": list(expected.depends_on),
        "upstream_chain": [LOADER] if report == "TEL-002" else [],
    }
    assert bundle["workbooks"] == []
    assert bundle["complexity"]["joins"] in expected.joins
    assert bundle["complexity"]["workbook_logic_items"] == 0
    assert bundle["extractor"]["name"] == "sqlserver_object"


@pytest.mark.parametrize("report", REPORT_OBJECTS)
def test_definitions_are_copied_word_for_word(extracted: Path, report: str) -> None:
    found = snapshot(migration(extracted, report) / "legacy")
    assert set(found) == {"bundle.yaml", *(f"{name}.sql" for name in FILES[report])}
    database = REPORT_OBJECTS[report].partition(".")[0]
    for name in FILES[report]:
        assert found[f"{name}.sql"] == source_file(f"{database}.dbo.{name}").read_bytes()


def test_the_upstream_etl_of_tel_002_comes_with_the_bundle(extracted: Path) -> None:
    """Its port-out rule is part of the churn numbers, so whoever analyzes TEL-002 must see it."""
    folder = migration(extracted, "TEL-002") / "legacy"
    assert "'PORT_OUT'" in (folder / "usp_LoadSubscriberDaily.sql").read_text(encoding="utf-8")


def test_helper_of_ret_003_is_a_dependency_and_no_etl(extracted: Path) -> None:
    lineage = bundle_of(extracted, "RET-003")["lineage"]
    assert (lineage["depends_on"], lineage["upstream_chain"]) == ([QUARTER_START], [])


@pytest.mark.parametrize(
    ("report", "who"),
    [("RET-001", "retail-analyst"), ("RET-003", "supply-analyst"), ("TEL-002", "telco-analyst")],
)
def test_distribution_hints(extracted: Path, report: str, who: str) -> None:
    """The nightly job runs the ETL procedure of TEL-002, not the report."""
    hints = bundle_of(extracted, report)["distribution_hints"]
    assert {hint["source"] for hint in hints} == {"usage_log"}
    assert who in " ".join(hint["detail"] for hint in hints)


def test_bundle_header(extracted: Path) -> None:
    for report in REPORT_OBJECTS:
        text = (migration(extracted, report) / "legacy" / "bundle.yaml").read_text(encoding="utf-8")
        assert text.startswith("# generated by harness extract; do not edit\n")


def test_output_of_the_command(extracted: Path, outputs: dict[str, Any]) -> None:
    for report in REPORT_OBJECTS:
        output = outputs[report]
        assert set(output) == {
            "id", "files", "changed", "removed", "parse_status", "needs_human_review", "review",
        }  # fmt: skip
        assert (output["id"], output["parse_status"]) == (report, "complete")
        assert (output["needs_human_review"], list(output["review"])) == (False, [])
        assert output["changed"]
        names = {file.rpartition("/")[2] for file in output["files"]}
        assert {"bundle.yaml", *(f"{name}.sql" for name in FILES[report])} <= names


# --- the manifest and the state -------------------------------------------------------------------


def test_manifest_names_the_bundle_and_keeps_its_comments(extracted: Path) -> None:
    for report, manifest in manifests(extracted).items():
        assert manifest["legacy"]["bundle"] == "legacy/bundle.yaml"
        assert (manifest["status"], len(manifest["history"])) == ("inventoried", 1), report
        assert {field: manifest[field] for field in answers(report)} == answers(report)
    text = (migration(extracted, "RET-001") / "migration.yaml").read_text(encoding="utf-8")
    assert COMMENT in text


def test_extracted_migrations_pass_lint_and_can_change_state(project: Path) -> None:
    assert_lint_passes(project)
    for report in REPORT_OBJECTS:
        harness(project, "state", "set", report, "extracted", "--by", "owner@example.com")
    assert {m["status"] for m in manifests(project).values()} == {"extracted"}
    assert_lint_passes(project)


def test_refused_after_the_state_extracted(project: Path) -> None:
    """From then on the bundle is an oracle (SPEC 9)."""
    harness(project, "state", "set", "RET-001", "extracted", "--by", "owner@example.com")
    replace(project / SOURCES / VIEW, "o.Status <> 'C'", "o.Status = 'F'")
    before = snapshot(project)
    assert "extracted" in harness(project, "extract", "RET-001", code=1)
    assert snapshot(project) == before


# --- running it again -----------------------------------------------------------------------------


def test_second_run_changes_no_byte(project: Path) -> None:
    before = snapshot(project)
    for report in REPORT_OBJECTS:
        assert not harness(project, "extract", report)["changed"]
    assert snapshot(project) == before


def test_windows_line_ends_change_nothing(project: Path) -> None:
    file = project / SOURCES / VIEW
    file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
    before = snapshot(project)
    assert not harness(project, "extract", "RET-001")["changed"]
    assert snapshot(project) == before


def test_a_changed_source_is_extracted_again(project: Path) -> None:
    before = bundle_of(project, "RET-001")
    replace(project / SOURCES / VIEW, "COUNT(*)      ", "COUNT_BIG(*)  ")
    assert harness(project, "extract", "RET-001")["changed"]
    after = bundle_of(project, "RET-001")
    folder = migration(project, "RET-001")
    digest = file_digest(folder / "legacy" / "vw_ExportMonthlyRevenue.sql")
    assert after["object"]["definition_sha256"] == digest != before["object"]["definition_sha256"]
    assert after["result_sets"][0]["columns"][3]["type"] == "bigint"
    assert_lint_passes(project)


def test_a_changed_etl_procedure_is_extracted_again(project: Path) -> None:
    file = project / SOURCES / "BssDB/procedures/dbo.usp_LoadSubscriberDaily.sql"
    replace(file, "'PORT_OUT'", "'PORTED'")
    assert harness(project, "extract", "TEL-002")["changed"]
    copy = migration(project, "TEL-002") / "legacy" / "usp_LoadSubscriberDaily.sql"
    assert "'PORTED'" in copy.read_text(encoding="utf-8")


# --- objects that cannot be read completely -------------------------------------------------------


@pytest.fixture(scope="module")
def small(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The invented estate, with migrations for its dynamic SQL, two results and a long chain."""
    root = small_project(tmp_path_factory.mktemp("small"))
    scan(root)
    plan(root)
    ids = {
        ("SalesDB.dbo.usp_Dynamic", 0): "RET-001",
        ("SalesDB.dbo.usp_TwoResults", 0): "RET-002",
        ("SalesDB.dbo.usp_TwoResults", 1): "RET-003",
        ("SalesDB.dbo.vw_Report", 0): "RET-004",
    }

    def change(data: Any) -> None:
        for entry in data["migrations"]:
            report = ids.get((entry["object"], entry["dataset"]))
            if report:
                entry.update({**answers("RET-001"), "title": f"Report {report}", "id": report})

    edit_yaml(root / PLAN, change)
    payload = harness(root, "inventory", "plan", "--create")
    assert {item["id"] for item in payload["created"]} == set(ids.values())
    return root


def test_dynamic_sql_is_extracted_for_review(small: Path) -> None:
    output = harness(small, "extract", "RET-001")
    assert (output["parse_status"], output["needs_human_review"]) == ("partial", True)
    assert output["review"]
    bundle = bundle_of(small, "RET-001")
    assert (bundle["parse_status"], bundle["needs_human_review"]) == ("partial", True)
    source = small / SOURCES / "SalesDB/procedures/dbo.usp_Dynamic.sql"
    copy = migration(small, "RET-001") / "legacy" / "usp_Dynamic.sql"
    assert copy.read_bytes() == source.read_bytes()


def test_each_dataset_has_its_migration(small: Path) -> None:
    for report, dataset in (("RET-002", 0), ("RET-003", 1)):
        harness(small, "extract", report)
        assert manifests(small)[report]["legacy"]["dataset"] == dataset
        assert bundle_of(small, report)["procedural_features"]["multiple_result_sets"] is True
        assert len(bundle_of(small, report)["result_sets"]) == 2


def test_the_whole_chain_is_attached_and_extracted(small: Path) -> None:
    harness(small, "extract", "RET-004")
    upstream = manifests(small)["RET-004"]["legacy"]["upstream"]
    assert {item["object"] for item in upstream} >= SMALL_ETL
    assert set(bundle_of(small, "RET-004")["lineage"]["upstream_chain"]) == SMALL_ETL
    files = {file.name for file in (migration(small, "RET-004") / "legacy").iterdir()}
    assert files >= {f"{name.rpartition('.')[2]}.sql" for name in SMALL_ETL}
    assert "vw_Stage.sql" in files, "a step of the chain filters through this helper"


NESTED = {
    "SalesDB/functions/dbo.fn_Outer": (
        "CREATE FUNCTION dbo.fn_Outer (@v int) RETURNS int AS\nBEGIN\n"
        "  RETURN dbo.fn_Inner(@v) + BssDB.dbo.fn_Inner(@v);\nEND"
    ),
    "SalesDB/functions/dbo.fn_Inner": (
        "CREATE FUNCTION dbo.fn_Inner (@v int) RETURNS int AS\nBEGIN\n  RETURN @v * 2;\nEND"
    ),
    "BssDB/functions/dbo.fn_Inner": (
        "CREATE FUNCTION dbo.fn_Inner (@v int) RETURNS int AS\nBEGIN\n  RETURN @v * 3;\nEND"
    ),
    "SalesDB/views/dbo.vw_Nested": (
        "CREATE VIEW dbo.vw_Nested AS\nSELECT ID, dbo.fn_Outer(Val), Val AS Val2 FROM dbo.Raw"
    ),
}  # fmt: skip


def test_helpers_of_helpers_are_attached_and_extracted(tmp_path: Path) -> None:
    """Both databases have a `fn_Inner`, and neither may replace the other."""
    root = small_project(tmp_path / "project")
    for path, text in NESTED.items():
        file = root / SOURCES / f"{path}.sql"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{text}\n", encoding="utf-8")
    scan(root)
    plan(root)
    edit_entry(root, "SalesDB.dbo.vw_Nested", id="RET-009", **answers("RET-001"))
    assert len(harness(root, "inventory", "plan", "--create")["created"]) == 1
    output = harness(root, "extract", "RET-009")
    upstream = manifests(root)["RET-009"]["legacy"]["upstream"]
    names = ["BssDB.dbo.fn_Inner", "SalesDB.dbo.fn_Inner", "SalesDB.dbo.fn_Outer"]
    assert [item["object"] for item in upstream] == names
    folder = migration(root, "RET-009") / "legacy"
    texts = {file.name: file.read_text(encoding="utf-8") for file in folder.glob("*.sql")}
    assert len(texts) == 4
    assert sum("@v * 2" in text for text in texts.values()) == 1
    assert sum("@v * 3" in text for text in texts.values()) == 1
    assert "Result set 0 has a column without a name." in output["review"]


# --- wrong use ------------------------------------------------------------------------------------


def test_unknown_migration(project: Path) -> None:
    assert "RET-999" in harness(project, "extract", "RET-999", code=2)


def test_an_object_that_the_source_does_not_have(project: Path) -> None:
    (project / SOURCES / VIEW).unlink()
    before = snapshot(project)
    message = harness(project, "extract", "RET-001", code=(1, 2))
    assert "vw_ExportMonthlyRevenue" in message
    assert snapshot(project) == before


def test_an_unknown_connection(project: Path) -> None:
    assert "nowhere" in harness(project, "extract", "RET-001", "--connection", "nowhere", code=2)
