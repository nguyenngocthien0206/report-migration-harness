"""The CI guard against attacks on `solo` sign-offs (SPEC 16.4, 27.2; Q-046).

What was approved is read from the base branch. Each attack below is something a branch could do
to pass or keep a gate without a valid sign-off; `harness guard --base main` must refuse it.

- A: change the evidence and rewrite the base record's hashes on the branch.
- B: remove or break the record of a gate the base passed.
- C: pass a gate by editing the history, with no record or a record that does not count.
- D: forge a step back by tampering with the record instead of changing the evidence.
- E: trust a new key on the branch: in one of several commits, or only for the record.
- F: make Git believe a signature: a repository `gpg.ssh.program`, or a replacement ref.
- G: retire without migration on the branch without a G6-lite record.

The reviewer's own reproducers were lost with the scratch folder; these are rebuilt from the
rules of commit 1cc7c8e. The user's keys, agent and Git configuration are never used.
"""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    ALLOWED_SIGNERS,
    ANALYSIS,
    HUMAN,
    SOLO_EMAIL,
    append,
    build_solo_base,
    commit,
    copy_repo,
    gate_evidence,
    git,
    harness,
    make_key,
    manifest,
    record_file,
    rewrite_record,
    signer_line,
)
from typer.testing import CliRunner

from git_repo import FOLDER, MANIFEST, append_history, isolate
from harness.cli import app

G1 = f"{FOLDER}/signoffs/G1.yaml"
G6 = f"{FOLDER}/signoffs/G6.yaml"
NOTE = f"G1 evidence changed: {ANALYSIS}"


class Keys:
    """The sign-off key that the base trusts, and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


def sign_g1(root: Path) -> None:
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    for role in ("data_owner", "sme"):
        harness(
            root,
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


@pytest.fixture(scope="module")
def passed_base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    """`main` has RET-001 in `analyzed`, passed with a valid G1 signed by the principal."""
    root = build_solo_base(examples, tmp_path_factory.mktemp("passed") / "base", keys.signoff)
    sign_g1(root)
    commit(root, keys.signoff, "signoff: RET-001 G1")
    harness(root, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    commit(root, None, "RET-001 analyzed")
    git(root, "branch", "-f", "main", "HEAD")
    return root


@pytest.fixture(scope="module")
def extracted_base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    """`main` has RET-001 in `extracted` and no records."""
    return build_solo_base(examples, tmp_path_factory.mktemp("extracted") / "base", keys.signoff)


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def passed(passed_base: Path, tmp_path: Path) -> Path:
    return copy_repo(passed_base, tmp_path / "passed")


@pytest.fixture
def fresh(extracted_base: Path, tmp_path: Path) -> Path:
    return copy_repo(extracted_base, tmp_path / "fresh")


def findings(root: Path) -> list[dict[str, str]]:
    """Run the guard against `main`; the exit code must agree with the findings."""
    args = ["guard", "--base", "main", "--root", str(root), "--json"]
    result = CliRunner().invoke(app, args, env=HUMAN)
    assert result.exit_code in (0, 1), result.output
    data = json.loads(result.stdout)
    assert (data["status"] == "pass") == (result.exit_code == 0)
    found: list[dict[str, str]] = data["findings"]
    return found


def errors(root: Path) -> set[tuple[str, str]]:
    return {
        (f["rule"], f["location"].partition(":")[0])
        for f in findings(root)
        if f["severity"] == "error"
    }


def digest(root: Path, path: str) -> str:
    return hashlib.sha256((root / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def enter(root: Path, to: str = "analyzed", code: int = 0) -> str:
    run = harness(root, "state", "set", "RET-001", to, "--by", SOLO_EMAIL, code=code)
    return run.message


# --- A: rehash the evidence on the branch ---------------------------------------------------------


def test_attack_a_rehashed_record_does_not_hide_changed_evidence(passed: Path, keys: Keys) -> None:
    append(passed, ANALYSIS)
    new = digest(passed, ANALYSIS)

    def rehash(data: Any) -> None:
        for item in data["approvals"]:
            for evidence in item["evidence"]:
                if evidence["path"] == ANALYSIS:
                    evidence["sha256"] = new

    rewrite_record(passed, "G1", rehash)
    commit(passed, keys.signoff, "the analysis and its record")
    assert ("SGN-001", G1) in errors(passed)


# --- B: remove or break the base record -----------------------------------------------------------


def test_attack_b_removed_record_of_a_passed_gate(passed: Path) -> None:
    record_file(passed, "G1").unlink()
    assert ("SGN-001", G1) in errors(passed)


def test_attack_b_removed_record_and_changed_evidence(passed: Path) -> None:
    record_file(passed, "G1").unlink()
    append(passed, ANALYSIS)
    assert ("SGN-001", G1) in errors(passed)


def test_attack_b_broken_record_of_a_passed_gate(passed: Path) -> None:
    record_file(passed, "G1").write_text("gate: [\n", encoding="utf-8")
    assert ("SGN-001", G1) in errors(passed)


# --- C: pass a gate by editing the history --------------------------------------------------------


def test_attack_c_gate_passed_by_hand_without_a_record(fresh: Path) -> None:
    append_history(fresh, "analyzed")
    found = errors(fresh)
    assert ("SGN-001", G1) in found


def test_attack_c_gate_passed_by_hand_with_an_unsigned_record(fresh: Path) -> None:
    sign_g1(fresh)
    commit(fresh, None, "unsigned record")
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in errors(fresh)


def test_attack_c_gate_passed_with_a_record_signed_by_another_key(fresh: Path, keys: Keys) -> None:
    sign_g1(fresh)
    commit(fresh, keys.other, "record")
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in errors(fresh)


def test_gate_passed_on_the_branch_with_a_valid_record_passes(fresh: Path, keys: Keys) -> None:
    """The control: the same branch, done the right way."""
    sign_g1(fresh)
    commit(fresh, keys.signoff, "signoff: RET-001 G1")
    enter(fresh)
    assert errors(fresh) == set()


def test_gate_passed_while_the_base_trusts_no_key(fresh: Path, keys: Keys) -> None:
    """Keys created on the branch vouch for nothing yet: merge them first."""
    git(fresh, "rm", "-q", ALLOWED_SIGNERS)
    commit(fresh, None, "no keys yet")
    git(fresh, "branch", "-f", "main", "HEAD")
    (fresh / ALLOWED_SIGNERS).write_text(signer_line(SOLO_EMAIL, keys.signoff), encoding="utf-8")
    commit(fresh, None, "first key")
    sign_g1(fresh)
    commit(fresh, keys.signoff, "signoff: RET-001 G1")
    enter(fresh)
    assert ("SGN-001", G1) in errors(fresh)


# --- D: forge a step back -------------------------------------------------------------------------


def test_attack_d_step_back_with_a_tampered_record(passed: Path) -> None:
    """The record now names a hash nobody approved; the evidence itself did not change."""
    rewrite_record(
        passed, "G1", lambda data: data["approvals"][0]["evidence"][0].update(sha256="0" * 64)
    )
    append_history(passed, "extracted", f', note: "{NOTE}"')
    found = errors(passed)
    assert ("guard/history", MANIFEST) in found


def test_attack_d_step_back_for_evidence_changed_before_the_base(passed: Path) -> None:
    """Only files changed in this diff justify a step back."""
    append_history(passed, "extracted", f', note: "{NOTE}"')
    assert ("guard/history", MANIFEST) in errors(passed)


def test_step_back_for_evidence_changed_in_the_diff_passes(passed: Path) -> None:
    append(passed, ANALYSIS)
    harness(passed, "signoff", "check", "--apply", "--by", SOLO_EMAIL)
    assert errors(passed) == set()


# --- E: trust a new key on the branch -------------------------------------------------------------


def add_signer(root: Path, key: Path) -> None:
    path = root / ALLOWED_SIGNERS
    path.write_text(path.read_text(encoding="utf-8") + signer_line(SOLO_EMAIL, key), "utf-8")


def test_attack_e_every_commit_on_the_keys_is_checked(passed: Path, keys: Keys) -> None:
    """A self-signed commit adds the key; a later commit signed by the trusted key hides it."""
    add_signer(passed, keys.other)
    commit(passed, keys.other, "trust my key")
    path = passed / ALLOWED_SIGNERS
    path.write_text(path.read_text(encoding="utf-8") + "# reviewed\n", encoding="utf-8")
    commit(passed, keys.signoff, "comment")
    assert ("SGN-001", ALLOWED_SIGNERS) in errors(passed)


def test_attack_e_unsigned_commit_then_trusted_commit(passed: Path, keys: Keys) -> None:
    add_signer(passed, keys.other)
    commit(passed, None, "trust my key")
    path = passed / ALLOWED_SIGNERS
    path.write_text(path.read_text(encoding="utf-8") + "# reviewed\n", encoding="utf-8")
    commit(passed, keys.signoff, "comment")
    assert ("SGN-001", ALLOWED_SIGNERS) in errors(passed)


def test_every_commit_signed_by_a_trusted_key_passes(passed: Path, keys: Keys) -> None:
    add_signer(passed, keys.other)
    commit(passed, keys.signoff, "trust a second key")
    path = passed / ALLOWED_SIGNERS
    path.write_text(path.read_text(encoding="utf-8") + "# reviewed\n", encoding="utf-8")
    commit(passed, keys.signoff, "comment")
    assert ("SGN-001", ALLOWED_SIGNERS) not in errors(passed)


def test_attack_e_record_signed_by_a_key_trusted_only_on_the_branch(
    fresh: Path, keys: Keys
) -> None:
    """`state set` trusts HEAD, so it opens the gate; the guard trusts the base, and refuses."""
    add_signer(fresh, keys.other)
    commit(fresh, keys.other, "trust my key")
    sign_g1(fresh)
    commit(fresh, keys.other, "signoff: RET-001 G1")
    enter(fresh)
    found = errors(fresh)
    assert ("SGN-001", G1) in found
    assert ("SGN-001", ALLOWED_SIGNERS) in found


def test_uncommitted_key_makes_every_solo_record_invalid(fresh: Path, keys: Keys) -> None:
    sign_g1(fresh)
    commit(fresh, keys.signoff, "signoff: RET-001 G1")
    add_signer(fresh, keys.other)
    assert "allowed_signers" in enter(fresh, code=1)


# --- F: make Git believe a signature --------------------------------------------------------------

FAKE = """#!/bin/sh
# A fake ssh-keygen that says every signature is good.
for arg in "$@"; do
  if [ "$arg" = "find-principals" ]; then echo "solo.owner@example.com"; exit 0; fi
done
echo 'Good "git" signature for solo.owner@example.com with ED25519 key SHA256:fake'
exit 0
"""


def test_attack_f_repository_ssh_program_is_ignored(
    fresh: Path, keys: Keys, tmp_path: Path
) -> None:
    program = tmp_path / "fake-ssh-keygen"
    program.write_text(FAKE, encoding="utf-8")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    sign_g1(fresh)
    commit(fresh, keys.other, "signoff: RET-001 G1")
    git(fresh, "config", "--local", "gpg.ssh.program", str(program))
    trusted = f"gpg.ssh.allowedSignersFile={fresh / ALLOWED_SIGNERS}"
    # The attack is real: plain Git in this repository now believes the signature.
    assert git(fresh, "-c", trusted, "log", "-1", "--format=%G?").strip() == "G"
    message = enter(fresh, code=1)
    assert "`U`" in message or "not signed" in message
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in errors(fresh)


def test_attack_f_replacement_ref_does_not_lend_a_signature(fresh: Path, keys: Keys) -> None:
    """The unsigned commit of the record is replaced by a signed copy of itself."""
    sign_g1(fresh)
    commit(fresh, None, "signoff: RET-001 G1")
    unsigned = git(fresh, "rev-parse", "HEAD").strip()
    tree = git(fresh, "rev-parse", "HEAD^{tree}").strip()
    parent = git(fresh, "rev-parse", "HEAD^").strip()
    signing = ("-c", "gpg.format=ssh", "-c", f"user.signingKey={keys.signoff}")
    signed = git(fresh, *signing, "commit-tree", "-S", tree, "-p", parent, "-m", "copy").strip()
    git(fresh, "replace", unsigned, signed)
    assert "`N`" in enter(fresh, code=1)
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in errors(fresh)


# --- G: retire without migration without G6-lite --------------------------------------------------


def test_attack_g_retired_without_a_g6_lite_record(fresh: Path) -> None:
    append_history(fresh, "retire_without_migration", ', note: "nobody reads it"')
    assert ("SGN-001", G6) in errors(fresh)


def test_retired_with_a_valid_g6_lite_record_passes(fresh: Path, keys: Keys) -> None:
    gate_evidence(fresh, "G6")
    harness(fresh, "signoff", "request", "RET-001", "G6", "--by", SOLO_EMAIL)
    harness(
        fresh,
        "signoff",
        "record",
        "RET-001",
        "G6",
        "--role",
        "data_owner",
        "--decision",
        "approve",
        "--by",
        SOLO_EMAIL,
    )
    commit(fresh, keys.signoff, "signoff: RET-001 G6")
    harness(
        fresh,
        "state",
        "set",
        "RET-001",
        "retire_without_migration",
        "--by",
        SOLO_EMAIL,
        "--note",
        "Nobody reads the report.",
    )
    assert manifest(fresh)["status"] == "retire_without_migration"
    assert errors(fresh) == set()


# --- future dates and the hook --------------------------------------------------------------------


def test_an_approval_dated_in_the_future_does_not_count_in_solo(fresh: Path, keys: Keys) -> None:
    sign_g1(fresh)
    rewrite_record(fresh, "G1", lambda data: data["approvals"][0].update(at="2099-01-01T00:00:00Z"))
    commit(fresh, keys.signoff, "signoff: RET-001 G1")
    assert "future" in enter(fresh, code=1)


@pytest.mark.parametrize("mode", ["build", "runtime", None])
def test_the_hook_blocks_the_trusted_keys_in_every_mode(fresh: Path, mode: str | None) -> None:
    args = ["guard", "--hook", "--path", ALLOWED_SIGNERS, "--root", str(fresh)]
    result = CliRunner().invoke(app, args, env={**HUMAN, "HARNESS_MODE": mode})
    assert result.exit_code == 2
    assert "guard-hook-block" in result.stderr
