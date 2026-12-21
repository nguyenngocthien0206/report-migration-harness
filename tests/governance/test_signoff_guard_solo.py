"""The guard of profile `solo`: SGN-004, the trusted keys (Q-046) and GOV-004; `governance audit`.

Solved when: "the guard refuses `solo` with a non-synthetic connection" and "the CODEOWNERS bullet
of criterion 17 (generated from `roles.yaml`, GOV-004)" (SPEC 24, 26.1, D-041).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from signoff_support import (
    ALLOWED_SIGNERS,
    CODEOWNERS,
    CODEOWNERS_HEADER,
    HUMAN,
    SOLO_EMAIL,
    SOLO_LOGIN,
    SOLO_PRINCIPALS,
    build_solo_base,
    commit,
    copy_repo,
    git,
    harness,
    make_key,
    principal_line,
    replace_text,
    signer_line,
)
from typer.testing import CliRunner

from git_repo import isolate
from harness.cli import app

CONFIG = "harness.yaml"


class Keys:
    """The trusted sign-off key and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    return build_solo_base(examples, tmp_path_factory.mktemp("guard") / "base", keys.signoff)


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


def findings(root: Path, env: dict[str, str | None] | None = None) -> list[dict[str, str]]:
    """Run the guard against `main` and return its findings; the exit code must match them."""
    result = CliRunner().invoke(
        app,
        ["guard", "--base", "main", "--root", str(root), "--json"],
        env={**HUMAN, **(env or {})},
    )
    assert result.exit_code in (0, 1), result.output
    data = json.loads(result.stdout)
    assert (data["status"] == "pass") == (result.exit_code == 0)
    found: list[dict[str, str]] = data["findings"]
    return found


def errors(root: Path, rule: str, env: dict[str, str | None] | None = None) -> list[dict[str, str]]:
    return [f for f in findings(root, env) if f["rule"] == rule and f["severity"] == "error"]


# --- SGN-004 --------------------------------------------------------------------------------------


def test_solo_on_demo_data_passes_the_guard(repo: Path) -> None:
    assert findings(repo) == []
    harness(repo, "guard", "--base", "main")


def test_guard_refuses_a_salesdb_secret_on_another_host(repo: Path) -> None:
    env: dict[str, str | None] = {"SALESDB_URL": "postgresql://reader:pw-123@db.example.com/sales"}
    found = errors(repo, "SGN-004", env)
    assert len(found) == 1
    assert found[0]["location"] == CONFIG
    assert "salesdb" in found[0]["message"]
    assert "pw-123" not in found[0]["message"]
    harness(repo, "guard", "--base", "main", code=1, env=env)


def test_guard_accepts_a_salesdb_secret_on_loopback(repo: Path) -> None:
    assert errors(repo, "SGN-004", {"SALESDB_URL": "postgresql://127.0.0.1:5432/sales"}) == []


def test_guard_refuses_a_file_connection_outside_local(repo: Path) -> None:
    replace_text(repo, CONFIG, 'location: ".local/drops/adspend/"', 'location: "drops/adspend/"')
    found = errors(repo, "SGN-004")
    assert len(found) == 1
    assert "adspend_drop" in found[0]["message"]


def test_guard_refuses_a_databricks_environment(repo: Path) -> None:
    replace_text(repo, CONFIG, "uat:  {platform: duckdb", "uat:  {platform: databricks")
    found = errors(repo, "SGN-004")
    assert len(found) == 1
    assert "databricks" in found[0]["message"]


def test_guard_refuses_a_secrets_binding_other_than_env(repo: Path) -> None:
    replace_text(repo, CONFIG, "binding: env ", "binding: vault ")
    assert errors(repo, "SGN-004")


def test_guard_refuses_solo_even_when_the_change_is_on_the_base(repo: Path) -> None:
    """SGN-004 judges the project as it is, not only the files of the diff."""
    replace_text(repo, CONFIG, "uat:  {platform: duckdb", "uat:  {platform: databricks")
    commit(repo, None, "databricks")
    git(repo, "branch", "-f", "main", "HEAD")
    assert errors(repo, "SGN-004")


def test_enterprise_may_point_at_real_systems(repo: Path, examples: Path) -> None:
    for name in ("roles.yaml", "principals.yaml"):
        (repo / "governance" / name).write_bytes((examples / "governance" / name).read_bytes())
    env: dict[str, str | None] = {"SALESDB_URL": "postgresql://db.example.com/sales"}
    assert errors(repo, "SGN-004", env) == []


def test_the_oracle_label_does_not_downgrade_sgn004(repo: Path) -> None:
    env: dict[str, str | None] = {"SALESDB_URL": "postgresql://db.example.com/sales"}
    run = harness(
        repo, "guard", "--base", "main", "--label", "oracle-change-approved", code=1, env=env
    )
    found = [f for f in run.data["findings"] if f["rule"] == "SGN-004"]
    assert found
    assert all(f["severity"] == "error" for f in found)


# --- Q-046: the trusted keys ----------------------------------------------------------------------


def add_signer(root: Path, key: Path, principal: str = SOLO_EMAIL) -> None:
    path = root / ALLOWED_SIGNERS
    path.write_text(
        path.read_text(encoding="utf-8") + signer_line(principal, key), encoding="utf-8"
    )


def signer_findings(root: Path) -> list[dict[str, str]]:
    return [f for f in errors(root, "SGN-001") if f["location"] == ALLOWED_SIGNERS]


def test_new_key_signed_by_itself_is_refused(repo: Path, keys: Keys) -> None:
    add_signer(repo, keys.other)
    commit(repo, keys.other, "trust my key")
    assert signer_findings(repo)


def test_new_key_in_an_unsigned_commit_is_refused(repo: Path, keys: Keys) -> None:
    add_signer(repo, keys.other)
    commit(repo, None, "trust my key")
    assert signer_findings(repo)


def test_uncommitted_change_of_the_trusted_keys_is_refused(repo: Path, keys: Keys) -> None:
    add_signer(repo, keys.other)
    assert signer_findings(repo)


def test_new_key_signed_by_a_key_the_base_trusts_passes(repo: Path, keys: Keys) -> None:
    add_signer(repo, keys.other)
    commit(repo, keys.signoff, "rotate the sign-off key")
    assert signer_findings(repo) == []


def test_removed_key_in_a_commit_signed_by_it_passes(repo: Path, keys: Keys) -> None:
    """The commit verifies against the base version, which still trusts the key."""
    (repo / ALLOWED_SIGNERS).write_text(signer_line(SOLO_EMAIL, keys.other), encoding="utf-8")
    commit(repo, keys.signoff, "rotate the sign-off key")
    assert signer_findings(repo) == []


def test_later_commit_signed_by_the_new_key_does_not_hide_the_change(
    repo: Path, keys: Keys
) -> None:
    """Self-trust, then a second commit that touches the file again: still refused."""
    add_signer(repo, keys.other)
    commit(repo, keys.other, "trust my key")
    path = repo / ALLOWED_SIGNERS
    path.write_text(path.read_text(encoding="utf-8") + "# reviewed\n", encoding="utf-8")
    commit(repo, keys.other, "comment")
    assert signer_findings(repo)


def test_an_agent_key_that_signs_a_record_is_caught_by_the_guard(repo: Path, keys: Keys) -> None:
    """The attack of Q-046: add a key, sign a record with it. The state machine reads the working
    tree, so the guard is what refuses the branch."""
    add_signer(repo, keys.other)
    harness(repo, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    for role in ("data_owner", "sme"):
        harness(
            repo,
            "signoff",
            "record",
            "RET-001",
            "G1",
            "--role",
            role,
            "--decision",
            "approve",
            "--by",
            SOLO_EMAIL,
        )
    commit(repo, keys.other, "signoff")
    assert signer_findings(repo)


def test_creating_the_file_when_the_base_has_none_passes(repo: Path, keys: Keys) -> None:
    git(repo, "rm", "-q", ALLOWED_SIGNERS)
    commit(repo, None, "no keys yet")
    git(repo, "branch", "-f", "main", "HEAD")
    (repo / ALLOWED_SIGNERS).write_text(signer_line(SOLO_EMAIL, keys.other), encoding="utf-8")
    commit(repo, None, "first key")
    assert signer_findings(repo) == []


# --- CODEOWNERS and GOV-004 -----------------------------------------------------------------------


def test_solo_codeowners_names_the_one_principal(repo: Path) -> None:
    lines = (repo / CODEOWNERS).read_text(encoding="utf-8").splitlines()
    assert lines[0] == CODEOWNERS_HEADER
    rules = [line.split() for line in lines if line.strip() and not line.startswith("#")]
    assert rules
    assert {owner for _, *owners in rules for owner in owners} == {f"@{SOLO_LOGIN}"}


def test_solo_codeowners_is_byte_stable(repo: Path) -> None:
    before = (repo / CODEOWNERS).read_bytes()
    assert harness(repo, "governance", "codeowners").data["changed"] is False
    (repo / CODEOWNERS).unlink()
    harness(repo, "governance", "codeowners")
    assert (repo / CODEOWNERS).read_bytes() == before


def test_hand_edited_codeowners_gives_gov004(repo: Path) -> None:
    path = repo / CODEOWNERS
    path.write_text(path.read_text(encoding="utf-8") + "/docs/ @someone-else\n", encoding="utf-8")
    harness(repo, "governance", "codeowners", "--check", code=1)
    found = errors(repo, "GOV-004")
    assert len(found) == 1
    assert found[0]["location"] == CODEOWNERS
    harness(repo, "governance", "codeowners")
    assert errors(repo, "GOV-004") == []


def test_changed_roles_without_new_codeowners_gives_gov004(repo: Path) -> None:
    replace_text(
        repo, "governance/roles.yaml", f'"*": ["@{SOLO_LOGIN}"]', '"*": ["@another-login"]'
    )
    assert errors(repo, "GOV-004")


def test_removed_codeowners_gives_gov004(repo: Path) -> None:
    (repo / CODEOWNERS).unlink()
    assert errors(repo, "GOV-004")


# --- governance audit -----------------------------------------------------------------------------


def test_audit_of_a_clean_solo_project_passes(repo: Path) -> None:
    assert harness(repo, "governance", "audit").data == {"findings": []}


def test_audit_finds_a_second_principal(repo: Path) -> None:
    (repo / "governance/principals.yaml").write_text(
        SOLO_PRINCIPALS.replace(
            "review:", principal_line("second-person", "second.person@example.com") + "review:"
        ),
        encoding="utf-8",
    )
    found = harness(repo, "governance", "audit", code=1).data["findings"]
    assert found
    assert {item["rule"] for item in found} == {"governance/audit"}


@pytest.mark.parametrize("owner", ["@someone-else", "@example-org/retail-data-owners"])
def test_audit_finds_an_owner_who_is_not_the_principal(repo: Path, owner: str) -> None:
    path = repo / "governance/roles.yaml"
    path.write_text(
        path.read_text(encoding="utf-8") + f'  retail:\n    data_owner: ["{owner}"]\n',
        encoding="utf-8",
    )
    found = harness(repo, "governance", "audit", code=1).data["findings"]
    assert any(owner in item["message"] for item in found)
