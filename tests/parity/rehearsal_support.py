"""The way of a migration from `inventoried` to `implemented` through G1 and G2, on a copy.

Solved when (`industry-packs`, `telco-pack`, `marketing-pack`): the migrations "are `implemented`,
with valid G1 and G2 records". Only the owner signs the real ones, once, at the end. This rehearses
it on a copy of the repository with a synthetic owner and a throwaway key: the same files, only
`harness` commands and signed commits, so a missing analysis, legacy contract or control figure
shows up before the owner sits down to sign.

The order follows from the control figures. V1 refuses a figure that nobody signed (REC-003) and
stops the run, and `ingestion_ready` asks for a green run, so the owner signs G2 at `analyzed`,
before `ingestion_ready`; SPEC 26 has both states behind G2.

The states of the copy are taken back first, so the test says the same after the owner signed. The
migrations of one pack run side by side, each on a copy of its own. Each pack has a test file of its
own, so that CI can split them: `class TestRetail(RehearsalChecks)` with its `migrations`.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

import pytest
from estate_project import Done, Project, Results, demo_api, parallel
from root_migrations import ROOT
from verify_support import as_drafts, evidence, folder_of, harness, setup, statuses, steps, verify

sys.path.insert(0, str(ROOT / "tests" / "governance"))

from signoff_support import (
    ALLOWED_SIGNERS,
    SOLO_EMAIL,
    SOLO_PRINCIPALS,
    SOLO_ROLES,
    commit,
    load_yaml,
    make_key,
    signer_line,
)

ROLES = {"G1": ("data_owner", "sme"), "G2": ("data_owner", "platform_owner")}  # approval_matrix
PATH = ["inventoried", "extracted", "analyzed", "ingestion_ready", "specified", "implemented"]
AGENT_ENV = {"HARNESS_AGENT": "1"}
AGENT_NAME = "agent:rehearsal"
LEVELS = {"L0", "L1", "L2", "L4"}


@dataclass
class Story:
    """What happened to one migration."""

    project: Project
    id: str
    refused: dict[str, str] = field(default_factory=dict)  # what was tried -> what it said
    before: dict[str, Any] = field(default_factory=dict)  # evidence while nothing is signed
    after: dict[str, Any] = field(default_factory=dict)  # evidence with a valid G2
    signoffs: dict[str, dict[str, Any]] = field(default_factory=dict)  # `signoff status` at the end

    @property
    def folder(self) -> Path:
        """`migrations/<ID>-<name>` of the copy."""
        return self.project.root / folder_of(self.project.root, self.id)

    @property
    def manifest(self) -> dict[str, Any]:
        """The manifest as it is now."""
        found: dict[str, Any] = load_yaml(self.folder / "migration.yaml")
        return found

    def record(self, gate: str) -> dict[str, Any]:
        """A sign-off record as it is now."""
        found: dict[str, Any] = load_yaml(self.folder / "signoffs" / f"{gate}.yaml")
        return found

    def files(self) -> dict[str, bytes]:
        """The manifest and the records, to see that a refused command changed nothing."""
        paths = [self.folder / "migration.yaml", *sorted((self.folder / "signoffs").glob("*"))]
        return {path.name: path.read_bytes() for path in paths}

    def run(self, *args: str, by: str = SOLO_EMAIL, env: dict[str, str] | None = None) -> Done:
        """One command in the name of somebody."""
        done = harness(self.project, *args, "--by", by, env=env)
        assert "Traceback" not in done.text, done.text
        return done

    def refuse(self, what: str, *args: str, agent: bool = False) -> None:
        """A command that must be refused and change nothing; an agent is tried in both guises."""
        guises: list[dict[str, Any]] = (
            [{"env": AGENT_ENV}, {"by": AGENT_NAME}] if agent else [{"by": SOLO_EMAIL}]
        )
        before = self.files()
        for guise in guises:
            done = self.run(*args, **guise)
            assert done.code == 1, f"{self.id} {what} {guise}: exit {done.code}: {done.text}"
            assert self.files() == before, f"{self.id} {what} {guise} changed a file"
            if agent:
                assert "agent" in done.text.lower(), f"{self.id} {what}: {done.text}"
            self.refused[what] = done.text

    def enter(self, state: str) -> None:
        """The owner moves the migration on."""
        done = self.run("state", "set", self.id, state)
        assert done.code == 0, f"{self.id} cannot enter `{state}`: {done.text}"
        assert self.manifest["status"] == state


def walk(story: Story, key: Path) -> Story:
    """All the steps, in the order in which the owner takes them."""
    assert story.manifest["status"] == "inventoried"
    story.before = run_verify(story)
    story.enter("extracted")
    approve(story, "G1", key)
    pass_gate(story, "G1", "analyzed", key)
    approve(story, "G2", key)
    story.after = run_verify(story)
    errors = [
        (step["id"], finding["rule"], finding["message"])
        for step in story.after["steps"]
        for finding in step["findings"]
        if finding["severity"] == "error"
    ]
    assert errors == [], f"{story.id} is not green with a signed G2: {errors}"
    enter = ("state", "set", story.id, "ingestion_ready")
    story.refuse("an agent enters ingestion_ready", *enter, agent=True)
    story.enter("ingestion_ready")
    pass_gate(story, "G2", "specified", key)
    story.enter("implemented")
    (row,) = harness(story.project, "signoff", "status", story.id).ok()["migrations"]
    assert row["state"] == "implemented"
    story.signoffs = {item["gate"]: item for item in row["signoffs"]}
    return story


def run_verify(story: Story) -> dict[str, Any]:
    """The evidence of a verify on the copy as it is."""
    return evidence(story.project, verify(story.project, migration=story.id), story.id)


def approve(story: Story, gate: str, key: Path) -> None:
    """Request, approve in every role and commit signed. An agent may only request."""
    asked = story.run("signoff", "request", story.id, gate, env=AGENT_ENV, by=AGENT_NAME)
    assert asked.code == 0, f"{story.id} {gate} cannot be requested: {asked.text}"
    for role in ROLES[gate]:
        args = ("signoff", "record", story.id, gate, "--role", role, "--decision", "approve")
        story.refuse(f"an agent records {gate}", *args, agent=True)
        done = story.run(*args)
        assert done.code == 0, f"{story.id} {gate} cannot be signed: {done.text}"
    commit(story.project.root, key, f"sign {gate}")


def pass_gate(story: Story, gate: str, state: str, key: Path) -> None:
    """Enter a state with the approved record, after every weaker form of it was refused."""
    root, enter = story.project.root, ("state", "set", story.id, state)
    path = story.folder / "signoffs" / f"{gate}.yaml"
    content = path.read_bytes()
    path.unlink()
    commit(root, None, f"take {gate} back")
    story.refuse(f"{state} without {gate}", *enter)
    path.write_bytes(content)
    story.refuse(f"{state} before {gate} is committed", *enter)
    commit(root, None, f"{gate} without a signature")
    story.refuse(f"{state} with an unsigned {gate}", *enter)
    path.unlink()
    commit(root, None, f"take {gate} back again")
    path.write_bytes(content)
    commit(root, key, f"sign {gate} again")
    story.refuse(f"an agent enters {state}", *enter, agent=True)
    story.enter(state)


class RehearsalChecks:
    """The tests of the migrations of one pack."""

    migrations: ClassVar[tuple[str, ...]]

    def pytest_generate_tests(self, metafunc: pytest.Metafunc) -> None:
        """Every test runs for every migration of the subclass."""
        metafunc.parametrize("migration", self.migrations)

    @pytest.fixture(scope="class")
    def stories(self, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, Story]]:
        """The way of each migration, on a copy that a synthetic owner signs."""
        key = make_key(tmp_path_factory.mktemp("rehearsal-key"), "signoff")
        base = setup(tmp_path_factory.mktemp("rehearsal") / "pristine", drafts=False)
        as_drafts(base.root, figures=True)
        (base.root / "governance" / "roles.yaml").write_text(SOLO_ROLES, encoding="utf-8")
        (base.root / "governance" / "principals.yaml").write_text(SOLO_PRINCIPALS, encoding="utf-8")
        (base.root / ALLOWED_SIGNERS).write_text(signer_line(SOLO_EMAIL, key), encoding="utf-8")

        def rehearse(migration: str) -> Story:
            copy = base.copy(base.root.with_name(migration.lower()))
            return walk(Story(copy, migration), key)

        jobs = {name: (lambda name=name: rehearse(name)) for name in self.migrations}
        with demo_api(base):  # MKT-001 and MKT-002 read the touchpoints from it
            commit(base.root, None, "a synthetic owner")
            done = parallel(jobs, workers=3)
        yield done

    def test_the_owner_can_take_the_migration_to_implemented(
        self, stories: Results[str, Story], migration: str
    ) -> None:
        story = stories[migration]
        history = story.manifest["history"]
        assert [entry["to"] for entry in history] == PATH
        assert {entry["by"] for entry in history[1:]} == {SOLO_EMAIL}
        records = {entry["to"]: entry.get("signoff") for entry in history if entry.get("signoff")}
        assert records == {"analyzed": "signoffs/G1.yaml", "specified": "signoffs/G2.yaml"}
        assert history[PATH.index("analyzed")]["oracle_hash"].startswith("sha256:")

    def test_both_records_are_valid_and_name_every_role(
        self, stories: Results[str, Story], migration: str
    ) -> None:
        story = stories[migration]
        assert set(story.signoffs) == set(ROLES)
        for gate, item in story.signoffs.items():
            assert (item["status"], item["valid"], item["changed"]) == ("approved", True, []), item
            given = [
                (entry["role"], entry["principal"]) for entry in story.record(gate)["approvals"]
            ]
            assert sorted(given) == [(role, SOLO_EMAIL) for role in sorted(ROLES[gate])]

    def test_no_gate_opens_without_a_signed_record_or_for_an_agent(
        self, stories: Results[str, Story], migration: str
    ) -> None:
        refused = stories[migration].refused
        wanted = {"an agent enters ingestion_ready"}
        for gate, state in (("G1", "analyzed"), ("G2", "specified")):
            wanted |= {f"an agent records {gate}", f"an agent enters {state}"}
            for weaker in ("without {}", "before {} is committed", "with an unsigned {}"):
                what = f"{state} {weaker.format(gate)}"
                wanted.add(what)
                # Refused because of the gate, not because something else is missing.
                assert refused[what].count(f"Gate {gate}") + refused[what].count(f"of {gate}") > 0
        assert set(refused) == wanted

    def test_a_control_figure_counts_only_once_g2_is_signed(
        self, stories: Results[str, Story], migration: str
    ) -> None:
        """Unsigned, V1 refuses the figure and nothing else, and no recon passes with it. With G2
        every level of V13 passes."""
        story = stories[migration]
        listed = {name for name in story.manifest["reconciliations"] if name.startswith("rec.l4.")}
        assert listed, f"{migration} reconciles with no control figure"
        before, after = story.before, story.after
        assert [step for step, status in statuses(before).items() if status == "fail"] == ["V1"]
        errors = [f for f in steps(before)["V1"]["findings"] if f["severity"] == "error"]
        assert "REC-003" in {f["rule"] for f in errors}
        for finding in errors:
            assert "control_figures/" in finding["location"], finding
        recons = (before.get("reconciliation") or {}).get("recons") or []
        assert not listed & {item["id"] for item in recons}
        assert after["status"] == "pass"
        found = {item["id"]: item for item in after["reconciliation"]["recons"]}
        assert listed <= set(found)
        assert {item["level"] for item in found.values()} == LEVELS
        assert all(item["passed"] and item["compared"] > 0 for item in found.values())

    def test_the_data_owner_signs_the_figures_themselves(
        self, stories: Results[str, Story], migration: str
    ) -> None:
        """G2 lists each figure file with its hash: a figure that changes is not signed any more."""
        story = stories[migration]
        figures = {
            path.relative_to(story.project.root).as_posix()
            for path in (story.project.root / "reconciliations" / "control_figures").rglob("*.yaml")
            if load_yaml(path)["sign_off"] == f"{folder_of(ROOT, migration)}/signoffs/G2.yaml"
        }
        assert figures, f"no control figure names the G2 record of {migration}"
        approvals = [a for a in story.record("G2")["approvals"] if a["role"] == "data_owner"]
        assert len(approvals) == 1
        assert figures <= {entry["path"] for entry in approvals[0]["evidence"]}
        copy = Story(
            story.project.copy(story.project.root.with_name(f"{migration}-moved")), migration
        )
        moved = copy.project.root / sorted(figures)[0]
        moved.write_bytes(moved.read_bytes() + b"# changed after the signature\n")
        (row,) = harness(copy.project, "signoff", "status", migration).ok()["migrations"]
        verdict = {item["gate"]: item for item in row["signoffs"]}["G2"]
        assert verdict["valid"] is False, verdict
