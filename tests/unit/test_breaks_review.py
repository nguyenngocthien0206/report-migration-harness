"""Breaks after the review of `reconciliation`: who may accept, for what, and what is written.

An acceptance belongs to one difference, one reason and one domain (SPEC 25.4, 26.1). The basics
are in `test_breaks.py` and `test_breaks_update.py`.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "recon"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from breaks_support import (  # noqa: E402
    ACCEPT,
    RECON,
    RECON_FILE,
    current,
    january,
    listed,
    opened,
    records,
    run_tiny,
    spec_with,
    staging,
    tiny_project,
    update,
    write,
)
from estate_project import Project  # noqa: E402
from recon_support import (  # noqa: E402
    EXAMPLES,
    MART,
    STORE,
    execute,
    with_migration,
)
from signoff_support import (  # noqa: E402
    HUMAN,
    PEOPLE,
    REVIEW,
    TEAMS,
    MockGitHub,
    harness,
    mock_github,
    principal_line,
    replace_text,
)
from typer.testing import CliRunner  # noqa: E402

from harness.cli import app  # noqa: E402

MATRIX = "governance/approval_matrix.yaml"
ONE_ROLE = "accepted_difference: {all_of: [data_owner]"
SEPARATORS = ["\u2028", "\u2029", "\x85"]
NAMES = ["U+2028", "U+2029", "U+0085"]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tiny_project(tmp_path_factory.mktemp("review") / "base")


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


# --- the store ------------------------------------------------------------------------------------


@pytest.mark.parametrize("character", SEPARATORS, ids=NAMES)
def test_a_resolution_with_a_line_separator_keeps_the_store_readable(
    root: Path, character: str
) -> None:
    """These characters end a line for Python, but not for JSON."""
    name = opened(root)
    reason = f"First.{character}Second."
    update(root, name, "--status", "explained", "--resolution", reason)
    assert current(root, name)["resolution"] == reason
    assert january(root, 11)["seen"] == [name]
    (item,) = listed(root)
    assert (item["resolution"], item["occurrences"]) == (reason, 2)


@pytest.mark.parametrize("character", SEPARATORS, ids=NAMES)
def test_a_partition_with_a_line_separator_keeps_the_store_readable(
    root: Path, character: str
) -> None:
    grain = 'grain: [report_month]\nleft_grain_expr: {report_month: "format_year_month(order_date)"'
    write(
        root,
        RECON_FILE,
        spec_with((grain, 'grain: [region]\nleft_grain_expr: {region: "region_code"')),
    )
    staging(root, f"select * replace ('H{character}N' as region_code) from {{old}}")  # noqa: S608
    first = run_tiny(root, 1)["changes"]
    assert len(first["opened"]) == 4, "two measures of two regions, each on one side only"
    second = run_tiny(root, 1)["changes"]
    assert (second["seen"], second["opened"]) == (first["opened"], [])
    assert f"H{character}N" in {item["partition"]["region"] for item in listed(root)}


def hook(root: Path, mode: str) -> tuple[int, str]:
    """What the agent hook answers for the break store."""
    args = ["guard", "--hook", "--path", STORE, "--root", str(root)]
    result = CliRunner().invoke(app, args, env={**HUMAN, "HARNESS_MODE": mode})
    return result.exit_code, result.output


def test_an_agent_may_not_edit_the_break_store(root: Path) -> None:
    """A line written by hand could accept a break in the name of the owner."""
    opened(root)
    code, text = hook(root, "runtime")
    assert code != 0
    assert "guard-hook-block" in text


# --- what an acceptance covers --------------------------------------------------------------------


@pytest.mark.parametrize("off", [-10, -4])
def test_an_accepted_break_opens_again_when_its_sign_changes(root: Path, off: int) -> None:
    """Too much was accepted. Too little is another story, however small it is."""
    name = opened(root, 10)
    update(root, name, *ACCEPT)
    assert january(root, off)["reopened"] == [name]
    record = current(root, name)
    assert (record["status"], record["accepted_by"]) == ("open", [])


def accept(root: Path, name: str, role: str, reason: str, code: int = 0) -> dict[str, Any]:
    args = ("--status", "accepted", "--role", role, "--resolution", reason)
    found: dict[str, Any] = update(root, name, *args, code=code).data["break"]
    return found


@pytest.fixture
def two_roles(root: Path) -> Path:
    replace_text(root, MATRIX, ONE_ROLE, ONE_ROLE.replace("data_owner]", "data_owner, sme]"))
    return root


def roles(items: list[dict[str, Any]]) -> list[str]:
    return sorted(item["role"] for item in items)


def test_two_roles_accept_one_reason(two_roles: Path) -> None:
    name = opened(two_roles)
    first = accept(two_roles, name, "data_owner", "Known rounding.")
    assert (first["status"], first["accepted_by"]) == ("open", [])
    second = accept(two_roles, name, "sme", "Known rounding.")
    assert second["status"] == "accepted"
    assert roles(second["accepted_by"]) == ["data_owner", "sme"]


def test_two_roles_with_two_reasons_accept_nothing(two_roles: Path) -> None:
    """The owner never saw the second reason, so the record must not carry both names."""
    name = opened(two_roles)
    accept(two_roles, name, "data_owner", "Known rounding.")
    second = accept(two_roles, name, "sme", "The legacy report is wrong.")
    assert (second["status"], second["accepted_by"]) == ("open", [])
    assert roles(second["approvals"]) == ["sme"]
    third = accept(two_roles, name, "data_owner", "The legacy report is wrong.")
    assert third["status"] == "accepted"
    assert third["resolution"] == "The legacy report is wrong."


def test_another_reason_without_a_status_drops_the_first_approval(two_roles: Path) -> None:
    """The same trick in two steps: approve, rewrite the reason, approve again."""
    name = opened(two_roles)
    accept(two_roles, name, "data_owner", "Known rounding.")
    update(two_roles, name, "--resolution", "The legacy report is wrong.")
    last = accept(two_roles, name, "sme", "The legacy report is wrong.")
    assert last["status"] != "accepted"


@pytest.mark.parametrize("option", ["--owner", "--resolution"])
def test_an_empty_text_is_a_usage_error(root: Path, option: str) -> None:
    name = opened(root)
    before = (root / STORE).read_bytes()
    run = update(root, name, option, "", code=2)
    assert "Traceback" not in run.stdout + run.stderr
    assert run.message.strip()
    assert (root / STORE).read_bytes() == before


# --- whose break it is ----------------------------------------------------------------------------

RETAIL, TELCO = "retail-lead-a", "platform-lead-e"
OTHER = RECON.replace("retail", "telco")


@pytest.fixture
def forge() -> Iterator[MockGitHub]:
    with mock_github() as server:
        server.teams.update({team: list(members) for team, members in TEAMS.items()})
        server.teams["example-org/telco-data-owners"] = [TELCO]
        yield server


@pytest.fixture
def enterprise(root: Path) -> Path:
    """The small project with teams: one data owner for retail and another one for telco."""
    shutil.copy(EXAMPLES / "governance/roles.yaml", root / "governance/roles.yaml")
    people = "".join(principal_line(login, email) for login, email in PEOPLE.items())
    write(root, "governance/principals.yaml", f"principals:\n{people}{REVIEW}")
    return root


def decide(root: Path, forge: MockGitHub, name: str, login: str, code: int) -> str:
    args = ("breaks", "update", name, *ACCEPT, "--by", PEOPLE[login])
    before = (root / STORE).read_bytes()
    message = harness(root, *args, code=code, env=forge.env()).message
    status = records(root)[-1]["status"]
    assert (status == "accepted") == (code == 0)
    assert code == 0 or (root / STORE).read_bytes() == before
    return message


def open_break(root: Path, recon: str) -> str:
    """A break of the small recon under a name of its own."""
    write(root, RECON_FILE, spec_with(name=recon))
    execute(Project(root), f"update {MART} set net_revenue = 310 where report_month = '2026-01'")  # noqa: S608
    (name,) = harness(root, "recon", "run", "--id", recon, code=1).data["breaks"]["opened"]
    return str(name)


@pytest.mark.parametrize("recon", [RECON, OTHER])
def test_without_a_migration_the_domain_is_that_of_the_mart(
    enterprise: Path, forge: MockGitHub, recon: str
) -> None:
    """Whoever writes the file chooses the name of a recon, so the name decides nothing."""
    name = open_break(enterprise, recon)
    decide(enterprise, forge, name, TELCO, 1)
    decide(enterprise, forge, name, RETAIL, 0)


@pytest.mark.parametrize("recon", [RECON, OTHER])
def test_the_domain_of_the_migration_that_uses_the_recon_decides(
    enterprise: Path, forge: MockGitHub, recon: str
) -> None:
    """Here a migration of telco reads a mart of retail: its data owner answers for the numbers."""
    with_migration(Project(enterprise), l4=False)
    manifest = "migrations/RET-001-monthly-net-revenue/migration.yaml"
    replace_text(enterprise, manifest, "contract: legacy.retail.", "contract: legacy.telco.")
    text = (enterprise / manifest).read_text(encoding="utf-8")
    listed_one = "  - rec.l0.salesdb.sales_order\n"
    assert text.count(listed_one) == 1
    write(enterprise, manifest, text.replace(listed_one, f"{listed_one}  - {recon}\n"))
    name = open_break(enterprise, recon)
    decide(enterprise, forge, name, RETAIL, 1)
    decide(enterprise, forge, name, TELCO, 0)


def test_somebody_without_a_team_accepts_nothing(enterprise: Path, forge: MockGitHub) -> None:
    name = open_break(enterprise, RECON)
    decide(enterprise, forge, name, "platform-arch-f", 1)
