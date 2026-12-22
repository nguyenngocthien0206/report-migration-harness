"""`harness inventory plan [--create]`: rank, complete by hand, scaffold (SPEC 6.1, 5.3, D-050).

Solved when (legacy-sql-extraction):
- the TEL-002 upstream ETL procedure is detected and attached as `legacy.upstream`
- every migration that `harness inventory plan --create` scaffolds passes `harness lint`
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from estate_table import LOADER, OBJECTS, QUARTER_START, REPORT_OBJECTS
from extraction_cli import (
    HUMAN_FIELDS,
    PLAN,
    USAGE_FILE,
    amount,
    answers,
    assert_lint_passes,
    complete,
    edit_entry,
    edit_yaml,
    harness,
    inventory,
    load,
    manifests,
    migration,
    new_project,
    plan,
    replace,
    scaffolded,
    scan,
    small_project,
    snapshot,
)

type Copy = Callable[[Path], Path]

WEIGHTS = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 2}
CREATE = ("inventory", "plan", "--create")
CONNECTIONS = {"SalesDB": "salesdb", "BssDB": "bssdb", "MktDB": "mktdb"}
CHURN, REVENUE = REPORT_OBJECTS["TEL-002"], REPORT_OBJECTS["RET-001"]


@pytest.fixture(scope="module")
def planned(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo estate with a new plan that nobody completed. Read only."""
    root = new_project(tmp_path_factory.mktemp("planned"))
    scan(root)
    plan(root)
    return root


@pytest.fixture(scope="module")
def created(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo estate with its eight migrations. Read only."""
    return scaffolded(tmp_path_factory.mktemp("created"))


@pytest.fixture
def copy(tmp_path: Path) -> Copy:
    return lambda root: Path(shutil.copytree(root, tmp_path / "project"))


def check_scores(root: Path, data: dict[str, Any]) -> None:
    """Score is executions x priority / complexity, and the rank follows it."""
    objects = inventory(root)
    entries = data["migrations"]
    assert [entry["rank"] for entry in entries] == list(range(1, len(entries) + 1))
    for entry in entries:
        complexity = amount(objects[entry["object"]]["complexity"])
        assert amount(entry["complexity"]) == complexity
        weight = WEIGHTS[entry["priority"]]
        expected = objects[entry["object"]]["executions_180d"] * weight / complexity
        assert entry["score"] == pytest.approx(expected, rel=0.01, abs=0.01)
    scores = [entry["score"] for entry in entries]
    assert scores == sorted(scores, reverse=True)


# --- a new plan -----------------------------------------------------------------------------------


def test_one_entry_per_export_dataset(planned: Path) -> None:
    data = load(planned / PLAN)
    assert data["overrides"] == []
    entries = {entry["object"]: entry for entry in data["migrations"]}
    assert set(entries) == set(REPORT_OBJECTS.values())
    assert len(data["migrations"]) == 8
    for name, entry in entries.items():
        assert entry["dataset"] == 0
        assert entry["executions_180d"] == OBJECTS[name].executions
        assert entry["system"] == CONNECTIONS[name.partition(".")[0]]
        assert {field: entry[field] for field in ("id", *HUMAN_FIELDS)} == dict.fromkeys(
            ("id", *HUMAN_FIELDS)
        ), "people fill these"
    check_scores(planned, data)


def test_upstream_in_the_plan(planned: Path) -> None:
    for entry in load(planned / PLAN)["migrations"]:
        assert (LOADER in str(entry["upstream"])) is (entry["object"] == CHURN)


def test_what_is_not_migrated_says_why(planned: Path) -> None:
    found = {entry["object"]: entry for entry in load(planned / PLAN)["not_migrated"]}
    expected = {n: o.recommendation for n, o in OBJECTS.items() if o.recommendation != "migrate"}
    assert {name: entry["recommendation"] for name, entry in found.items()} == expected
    assert all(entry["reason"].strip() for entry in found.values())


def test_the_plan_needs_an_inventory(tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    assert "inventory scan" in harness(root, "inventory", "plan", code=2)
    assert not (root / PLAN).exists()


def test_every_result_set_gets_its_own_entry(tmp_path: Path) -> None:
    root = small_project(tmp_path / "project")
    scan(root)
    datasets = [
        entry["dataset"]
        for entry in plan(root)["migrations"]
        if entry["object"] == "SalesDB.dbo.usp_TwoResults"
    ]
    assert sorted(datasets) == [0, 1]


# --- running it again -----------------------------------------------------------------------------


def test_ids_follow_the_pack_and_the_rank(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root, ids=False)
    data = plan(root)
    for prefix, number in {"RET": 3, "TEL": 3, "MKT": 2}.items():
        ids = [e["id"] for e in data["migrations"] if e["id"].startswith(prefix)]
        assert ids == [f"{prefix}-{n:03}" for n in range(1, number + 1)], "in rank order"
    assert all(answers(entry["id"])["pack"] == entry["pack"] for entry in data["migrations"])
    check_scores(root, data)


def set_pack_prefix(root: Path, pack: str, old: str, new: str | None) -> None:
    """Change the `id_prefix` line of a pack, or drop it when `new` is None (D-053)."""
    replace(
        root / "packs" / pack / "pack.yaml",
        f"id_prefix: {old}",
        "" if new is None else f"id_prefix: {new}",
    )


def test_ids_use_the_prefix_the_pack_declares(planned: Path, copy: Copy) -> None:
    """No hard-coded prefixes: the pack's own `id_prefix` numbers its entries (D-053)."""
    root = copy(planned)
    set_pack_prefix(root, "retail-ecommerce", "RET", "XYZ")
    set_pack_prefix(root, "telco", "TEL", "TELCO")
    complete(root, ids=False)
    data = plan(root)
    by_pack: dict[str, list[str]] = {}
    for entry in data["migrations"]:
        by_pack.setdefault(entry["pack"], []).append(entry["id"])
    assert by_pack["retail-ecommerce"] == ["XYZ-001", "XYZ-002", "XYZ-003"], "in rank order"
    assert by_pack["telco"] == ["TELCO-001", "TELCO-002", "TELCO-003"]
    assert by_pack["marketing"] == ["MKT-001", "MKT-002"]
    assert not any(str(entry["id"]).startswith(("RET-", "TEL-")) for entry in data["migrations"])


def test_an_entry_whose_pack_has_no_prefix_gets_no_id(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    set_pack_prefix(root, "marketing", "MKT", None)
    complete(root, ids=False)
    entries = plan(root)["migrations"]
    assert [e["id"] for e in entries if e["pack"] == "marketing"] == [None, None]
    assert all(e["id"] for e in entries if e["pack"] != "marketing"), "the others are numbered"


def test_an_entry_whose_pack_does_not_exist_gets_no_id(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root, ids=False)
    edit_entry(root, REVENUE, pack="no-such-pack")
    entries = {entry["object"]: entry for entry in plan(root)["migrations"]}
    assert entries[REVENUE]["id"] is None
    assert entries[REPORT_OBJECTS["RET-002"]]["id"].startswith("RET-")


def test_a_new_id_skips_the_ids_in_use(created: Path, copy: Copy) -> None:
    """RET-001 belongs to a migration that is not in the plan, RET-002 to an entry of the plan."""
    root = copy(created)
    replace(migration(root, "RET-001") / "migration.yaml", REVENUE, "SalesDB.dbo.vw_Elsewhere")
    for report in ("RET-002", "RET-003"):
        shutil.rmtree(migration(root, report))
    for report in ("RET-001", "RET-003"):
        edit_entry(root, REPORT_OBJECTS[report], id=None)
    entries = {entry["object"]: entry["id"] for entry in plan(root)["migrations"]}
    assert entries[REPORT_OBJECTS["RET-002"]] == "RET-002"
    found = {entries[REVENUE], entries[REPORT_OBJECTS["RET-003"]]}
    assert found == {"RET-003", "RET-004"}


def test_priority_changes_the_rank(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    last = load(root / PLAN)["migrations"][-1]
    edit_entry(root, last["object"], priority="critical")
    data = plan(root)
    check_scores(root, data)
    (entry,) = [e for e in data["migrations"] if e["object"] == last["object"]]
    assert entry["score"] == pytest.approx(2 * last["score"], rel=0.02)


def test_running_again_keeps_what_people_wrote(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    edit_entry(root, REVENUE, id="RET-042", system="bssdb", regulatory=True)
    before = {e["object"]: e for e in plan(root)["migrations"]}
    replace(root / USAGE_FILE, "vw_ExportArpu,view,12,", "vw_ExportArpu,view,500,")
    scan(root)
    after = {e["object"]: e for e in plan(root)["migrations"]}
    kept = ("id", "system", *HUMAN_FIELDS)
    for name, entry in after.items():
        assert [entry[k] for k in kept] == [before[name][k] for k in kept], name
    assert (after[REVENUE]["id"], after[REVENUE]["system"]) == ("RET-042", "bssdb")
    assert after[REVENUE]["title"] == answers("RET-001")["title"]
    assert after[REPORT_OBJECTS["TEL-001"]]["executions_180d"] == 500


def test_same_input_gives_the_same_bytes(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    assert (plan(root), snapshot(root)) == (load(planned / PLAN), snapshot(planned))


# --- scaffolding ----------------------------------------------------------------------------------


def test_every_scaffolded_migration_passes_lint(created: Path) -> None:
    assert set(manifests(created)) == set(REPORT_OBJECTS)
    assert_lint_passes(created)


@pytest.mark.parametrize("report", REPORT_OBJECTS)
def test_scaffolded_manifest(created: Path, report: str) -> None:
    manifest = manifests(created)[report]
    assert {field: manifest[field] for field in HUMAN_FIELDS} == answers(report)
    assert manifest["status"] == "inventoried"
    (entry,) = manifest["history"]
    assert (entry["from"], entry["to"]) == (None, "inventoried")
    legacy = manifest["legacy"]
    assert legacy["tool"] == "sqlserver_object"
    assert (legacy["object"], legacy["dataset"]) == (REPORT_OBJECTS[report], 0)
    assert legacy["system"] == CONNECTIONS[legacy["object"].partition(".")[0]]
    assert not legacy.get("bundle"), "only `extract` writes one"


def test_the_upstream_etl_of_tel_002_is_attached(created: Path) -> None:
    upstream = {
        report: [(item["object"], item["decision"]) for item in m["legacy"].get("upstream") or []]
        for report, m in manifests(created).items()
    }
    assert upstream.pop("TEL-002") == [(LOADER, "transform")]
    # SPEC 5.3: helper objects of the chain belong there too.
    assert upstream.pop("RET-003") == [(QUARTER_START, "transform")]
    assert not any(upstream.values()), upstream


def test_create_tells_what_it_made(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    payload = harness(root, *CREATE)
    assert set(payload) == {"created", "skipped", "existing"}
    assert sorted(item["id"] for item in payload["created"]) == sorted(REPORT_OBJECTS)
    for item in payload["created"]:
        assert re.match(rf"migrations/{item['id']}-[a-z0-9-]+(/|$)", item["path"])
        assert (root / item["path"]).exists()
    assert (payload["skipped"], payload["existing"]) == ([], [])


def test_missing_fields_are_named_and_the_rest_is_made(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    edit_entry(root, REVENUE, owner=None, priority=None)
    edit_entry(root, CHURN, regulatory=None, reviewers=[])
    payload = harness(root, *CREATE)
    assert {item["object"]: set(item["missing"]) for item in payload["skipped"]} == {
        REVENUE: {"owner", "priority"},
        CHURN: {"regulatory", "reviewers"},
    }
    assert {item["dataset"] for item in payload["skipped"]} == {0}
    # `regulatory: false` is an answer.
    assert set(manifests(root)) == set(REPORT_OBJECTS) - {"RET-001", "TEL-002"}
    assert_lint_passes(root)


def test_nothing_completed_creates_nothing(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    payload = harness(root, *CREATE)
    assert payload["created"] == []
    assert len(payload["skipped"]) == 8
    assert all(set(HUMAN_FIELDS) <= set(item["missing"]) for item in payload["skipped"])
    assert not list((root / "migrations").glob("*"))


def test_a_database_without_a_connection_needs_a_system(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    edit_yaml(root / "harness.yaml", lambda data: data["connections"].pop("mktdb"))
    (root / PLAN).unlink()
    plan(root)
    complete(root)
    payload = harness(root, *CREATE)
    assert {item["object"]: item["missing"] for item in payload["skipped"]} == {
        name: ["system"] for name in REPORT_OBJECTS.values() if name.startswith("MktDB")
    }


def test_a_title_with_vietnamese_letters(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    edit_entry(root, REVENUE, title="Doanh thu theo tháng: đơn / vùng")
    harness(root, *CREATE)
    assert migration(root, "RET-001").name.startswith("RET-001-doanh-thu-theo-thang-")
    assert manifests(root)["RET-001"]["title"] == "Doanh thu theo tháng: đơn / vùng"
    assert_lint_passes(root)


def test_a_wrong_value_never_becomes_a_migration(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    edit_entry(root, REVENUE, priority="urgent")
    harness(root, *CREATE, code=(0, 1, 2))
    assert "RET-001" not in manifests(root)


def test_two_entries_with_the_same_id(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    complete(root)
    edit_entry(root, REPORT_OBJECTS["RET-002"], id="RET-001")
    harness(root, *CREATE, code=(0, 1, 2))
    manifests(root)  # fails when an id is there twice


# --- nothing is overwritten -----------------------------------------------------------------------


def test_create_again_changes_nothing(created: Path, copy: Copy) -> None:
    root = copy(created)
    manifest = migration(root, "RET-001") / "migration.yaml"
    replace(manifest, "status: inventoried", "# checked by a person\nstatus: inventoried")
    edit_entry(root, REVENUE, title="Another title", owner="somebody-else@example.com")
    before = snapshot(root / "migrations")
    payload = harness(root, *CREATE)
    assert (payload["created"], payload["skipped"]) == ([], [])
    assert sorted(payload["existing"]) == sorted(REPORT_OBJECTS)
    assert snapshot(root / "migrations") == before


@pytest.mark.parametrize("other", [REVENUE, "SalesDB.dbo.vw_SomethingElse"])
def test_an_object_or_an_id_in_use_is_not_scaffolded_again(
    created: Path, copy: Copy, other: str
) -> None:
    """The same object under another id, or the same id for another object."""
    root = copy(created)
    manifest = migration(root, "RET-001") / "migration.yaml"
    if other == REVENUE:
        edit_entry(root, REVENUE, id="RET-077")
    else:
        replace(manifest, REVENUE, other)
    before = snapshot(root / "migrations")
    assert harness(root, *CREATE)["created"] == []
    assert snapshot(root / "migrations") == before


# --- `--treat-as-export` --------------------------------------------------------------------------

TREAT = ("inventory", "plan", "--treat-as-export", LOADER)
PERSON = ("--by", "telco-owner@example.com")
NOTE = ("--note", "The team reads its output table directly.")


def test_a_person_can_override_a_role(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    harness(root, *TREAT, *NOTE, *PERSON)
    expected = [{"object": LOADER, "role": "export", "by": PERSON[1], "reason": NOTE[1]}]
    assert load(root / PLAN)["overrides"] == expected
    entry = scan(root)[LOADER]
    assert (entry["role"], entry["recommendation"]) == ("export", "migrate")
    assert plan(root)["overrides"] == expected, "a later run keeps it"
    assert {n for n, e in inventory(root).items() if e["role"] == "etl"} == set()


@pytest.mark.parametrize(
    ("env", "by"),
    [
        ({"HARNESS_AGENT": "1"}, PERSON),
        ({"CLAUDE_CODE_CHILD_SESSION": "1"}, PERSON),
        ({"HARNESS_AGENT": "1"}, ()),
        ({}, ("--by", "agent:claude")),
    ],
)
def test_an_agent_cannot_override_a_role(
    planned: Path, copy: Copy, env: dict[str, str], by: tuple[str, ...]
) -> None:
    root = copy(planned)
    harness(root, *TREAT, *NOTE, *by, code=1, env=env)
    assert snapshot(root) == snapshot(planned)


@pytest.mark.parametrize("note", [(), ("--note", "  ")])
def test_an_override_needs_a_reason(planned: Path, copy: Copy, note: tuple[str, ...]) -> None:
    root = copy(planned)
    assert "note" in harness(root, *TREAT, *note, *PERSON, code=(1, 2)).casefold()
    assert snapshot(root) == snapshot(planned)


def test_an_override_needs_a_known_object(planned: Path, copy: Copy) -> None:
    root = copy(planned)
    args = ("inventory", "plan", "--treat-as-export", "BssDB.dbo.usp_Nothing", *NOTE, *PERSON)
    assert "usp_Nothing" in harness(root, *args, code=2)
    assert snapshot(root) == snapshot(planned)
