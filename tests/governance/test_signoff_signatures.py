"""A `solo` sign-off counts only for an SSH signature that Git verified with pinned programs.

`harness.core.git.signature` pins every verifier Git can call (`gpg.program`,
`gpg.openpgp.program`, `gpg.x509.program`, `gpg.ssh.program`), and reads the commit object
itself: `ssh` is True only if a `gpgsig`/`gpgsig-sha256` header holds an SSH signature. A record
signed through a fake OpenPGP or X.509 program that prints GOODSIG/VALIDSIG with a `SHA256:`
fingerprint must not count, locally (`state set`) or in `harness guard --base main`, and must
not vouch for a change of the trusted keys.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from signoff_support import (
    ALLOWED_SIGNERS,
    SIGNOFFS,
    SOLO_EMAIL,
    build_solo_base,
    commit,
    copy_repo,
    git,
    guard_errors,
    harness,
    init_repo,
    make_key,
    signer_line,
)

from git_repo import append_history, isolate
from harness.core.git import Signature, signature
from harness.core.governance.solo import is_trusted

G1 = f"{SIGNOFFS}/G1.yaml"
FINGERPRINT = "SHA256:fakefingerprint"
FAKE = """#!/bin/sh
# A fake signing program: every signature it is asked about is good, with an SSH-like key.
for arg in "$@"; do
  if [ "$arg" = "--verify" ]; then
    cat >/dev/null
    echo "[GNUPG:] NEWSIG"
    echo "[GNUPG:] GOODSIG ABCDEF0123456789 {email}"
    echo "[GNUPG:] VALIDSIG {key} 2026-01-01 0 4 0 1 8 00 {key}"
    echo "[GNUPG:] TRUST_ULTIMATE 0 pgp"
    exit 0
  fi
done
cat >/dev/null
echo "[GNUPG:] SIG_CREATED D 1 8 00 1 X" >&2
printf -- '-----BEGIN {header}-----\\n\\nZmFrZQ==\\n-----END {header}-----\\n'
"""
# (signature format, the repository setting that names the program, the armor it writes)
FORMATS = {
    "gpg.program": ("openpgp", "PGP SIGNATURE"),
    "gpg.openpgp.program": ("openpgp", "PGP SIGNATURE"),
    "gpg.x509.program": ("x509", "SIGNED MESSAGE"),
}


class Keys:
    """The sign-off key that the base trusts, and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


@pytest.fixture(scope="module")
def extracted_base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    """`main` has RET-001 in `extracted`, no records, and trusts `keys.signoff`."""
    return build_solo_base(examples, tmp_path_factory.mktemp("extracted") / "base", keys.signoff)


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def fresh(extracted_base: Path, tmp_path: Path) -> Path:
    return copy_repo(extracted_base, tmp_path / "fresh")


def fake_program(folder: Path, name: str, header: str) -> Path:
    """Write an executable fake signing program and return it."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(FAKE.format(email=SOLO_EMAIL, key=FINGERPRINT, header=header), "utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def fake_commit(root: Path, kind: str, message: str, *extra: str) -> None:
    """Commit every change with a signature of format `kind`, made by the configured program."""
    git(root, "add", "-A")
    options = ("-c", f"gpg.format={kind}", "-c", "user.signingKey=ABCDEF0123456789", *extra)
    git(root, *options, "commit", "-q", "--allow-empty", "-S", "-m", message)


def sign_g1(root: Path) -> None:
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    for role in ("data_owner", "sme"):
        harness(
            root,
            *("signoff", "record", "RET-001", "G1", "--role", role, "--decision", "approve"),
            *("--by", SOLO_EMAIL),
        )


def plain_git_believes(root: Path) -> str:
    """What Git, run with the repository's own settings, says of the last commit."""
    trusted = f"gpg.ssh.allowedSignersFile={root / ALLOWED_SIGNERS}"
    return git(root, "-c", trusted, "log", "-1", "--format=%G?|%GF").strip()


def enter(root: Path, code: int, env: dict[str, str | None] | None = None) -> str:
    args = ("state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    return harness(root, *args, code=code, env=env).message


# --- a fake program named by the repository -------------------------------------------------------


@pytest.mark.parametrize("setting", sorted(FORMATS))
def test_a_repository_signing_program_does_not_make_a_record_count(
    fresh: Path, tmp_path: Path, setting: str
) -> None:
    kind, header = FORMATS[setting]
    program = fake_program(tmp_path / "bin", "fake-signer", header)
    git(fresh, "config", "--local", setting, str(program))
    sign_g1(fresh)
    fake_commit(fresh, kind, "signoff: RET-001 G1")
    # The attack is real: Git with the repository's settings believes the signature.
    assert plain_git_believes(fresh) == f"G|{FINGERPRINT}"
    message = enter(fresh, code=1)
    assert "not signed by a key" in message
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in guard_errors(fresh)


@pytest.mark.parametrize("setting", sorted(FORMATS))
def test_a_repository_signing_program_does_not_vouch_for_new_keys(
    fresh: Path, keys: Keys, tmp_path: Path, setting: str
) -> None:
    kind, header = FORMATS[setting]
    program = fake_program(tmp_path / "bin", "fake-signer", header)
    git(fresh, "config", "--local", setting, str(program))
    path = fresh / ALLOWED_SIGNERS
    path.write_text(path.read_text("utf-8") + signer_line(SOLO_EMAIL, keys.other), "utf-8")
    fake_commit(fresh, kind, "trust another key")
    assert plain_git_believes(fresh) == f"G|{FINGERPRINT}"
    assert ("SGN-001", ALLOWED_SIGNERS) in guard_errors(fresh)


def test_a_fake_gpg_on_the_path_is_refused_by_the_commit_object(
    fresh: Path, tmp_path: Path
) -> None:
    """Even when the pinned `gpg` is a fake that says `G` with a `SHA256:` key, no SSH signature
    is on the commit object, so the record does not count."""
    folder = tmp_path / "path"
    fake_program(folder, "gpg", "PGP SIGNATURE")
    sign_g1(fresh)
    fake_commit(fresh, "openpgp", "signoff: RET-001 G1", "-c", f"gpg.program={folder / 'gpg'}")
    env: dict[str, str | None] = {"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}
    message = enter(fresh, code=1, env=env)
    assert "`G`" in message  # Git believed it; the commit object decided
    append_history(fresh, "analyzed")
    assert ("SGN-001", G1) in guard_errors(fresh, env)


def test_the_control_an_ssh_signed_record_counts(fresh: Path, keys: Keys) -> None:
    sign_g1(fresh)
    commit(fresh, keys.signoff, "signoff: RET-001 G1")
    enter(fresh, code=0)
    assert guard_errors(fresh) == {}


# --- `signature()` and `is_trusted()` -------------------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path, keys: Keys) -> Path:
    root = tmp_path / "repo"
    (root / "governance").mkdir(parents=True)
    (root / ALLOWED_SIGNERS).write_text(signer_line(SOLO_EMAIL, keys.signoff), "utf-8")
    init_repo(root)
    return root


def last(root: Path) -> Signature:
    return signature(root, git(root, "rev-parse", "HEAD").strip(), root / ALLOWED_SIGNERS)


def test_signature_of_an_unsigned_commit_is_not_ssh(repo: Path) -> None:
    found = last(repo)
    assert found.status == "N"
    assert found.ssh is False
    assert not is_trusted(found)


def test_signature_of_an_ssh_signed_commit_is_ssh(repo: Path, keys: Keys) -> None:
    commit(repo, keys.signoff, "signed")
    found = last(repo)
    assert (found.status, found.signer, found.ssh) == ("G", SOLO_EMAIL, True)
    assert found.key.startswith("SHA256:")
    assert is_trusted(found)


def test_signature_by_an_untrusted_ssh_key_is_ssh_but_not_trusted(repo: Path, keys: Keys) -> None:
    commit(repo, keys.other, "signed by another key")
    found = last(repo)
    assert found.ssh is True
    assert found.status != "G"
    assert not is_trusted(found)


def test_an_ssh_armor_in_the_message_is_not_a_signature(repo: Path) -> None:
    git(repo, "commit", "-q", "--allow-empty", "-m", "-----BEGIN SSH SIGNATURE-----")
    found = last(repo)
    assert found.ssh is False
    assert not is_trusted(found)


@pytest.mark.parametrize("setting", sorted(FORMATS))
def test_signature_ignores_the_repository_signing_programs(
    repo: Path, tmp_path: Path, setting: str
) -> None:
    kind, header = FORMATS[setting]
    git(repo, "config", "--local", setting, str(fake_program(tmp_path / "bin", "fake", header)))
    fake_commit(repo, kind, "fake signature")
    assert plain_git_believes(repo) == f"G|{FINGERPRINT}"
    found = last(repo)
    assert found.status != "G"
    assert found.ssh is False
    assert not is_trusted(found)


@pytest.mark.parametrize(
    ("status", "key", "ssh", "trusted"),
    [
        ("G", "SHA256:abc", True, True),
        ("G", "SHA256:abc", False, False),
        ("G", "ABCDEF0123456789", True, False),
        ("U", "SHA256:abc", True, False),
        ("N", "", False, False),
    ],
    ids=["ssh-good", "not-ssh", "gpg-fingerprint", "untrusted", "unsigned"],
)
def test_is_trusted(status: str, key: str, ssh: bool, trusted: bool) -> None:
    checked = Signature(status=status, signer=SOLO_EMAIL, key=key, ssh=ssh)
    assert is_trusted(checked) is trusted
