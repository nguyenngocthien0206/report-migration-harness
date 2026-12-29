"""Reads commits and changes of the Git repository that holds the project."""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from harness.core.layout import kind_of
from harness.core.loading import decode
from harness.core.project import Project
from harness.errors import ConfigError, InfrastructureError

# Modes of a tree entry that are no plain file.
LINK, EXECUTABLE, MODULE = "120000", "100755", "160000"


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        result = subprocess.run(  # noqa: S603 - no shell, and a ref cannot act as an option
            ["git", *args],  # noqa: S607 - the Git the user runs
            cwd=root,
            input=stdin,
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise InfrastructureError(f"Git does not run: {error}") from error
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise ConfigError(f"`git {args[0]}` failed in {root}: {detail}")
    return result.stdout


def run_git(root: Path, *args: str) -> bytes:
    """Run a Git command that changes a repository, and return what it prints.

    Nothing of the harness pushes: that is for a human.
    """
    if "push" in args:
        raise ConfigError("The harness never pushes.")
    return _git(root, *args)


def _names(output: bytes) -> list[str]:
    return [name.decode("utf-8", "surrogateescape") for name in output.split(b"\0") if name]


def ignored_paths(root: Path, folder: str) -> tuple[str, ...]:
    """Return the untracked paths below a folder that Git ignores; a folder ends with `/`.

    Outside a Git work tree, or without Git, nothing counts as ignored.
    """
    try:
        output = _git(
            root,
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "--directory",
            "-z",
            "--",
            folder,
        )
    except (ConfigError, InfrastructureError):
        return ()
    return tuple(_names(output))


def prefix_in_repository(root: Path) -> str:
    """Return the folder of the project inside its Git work tree, like `tests/fixtures/x/`.

    Empty for the top of the work tree, outside one, or without Git.
    """
    try:
        output = _git(root, "rev-parse", "--show-prefix")
    except (ConfigError, InfrastructureError):
        return ""
    return output.decode("utf-8", "surrogateescape").strip()


def resolve(root: Path, ref: str) -> str:
    """Return the commit of a branch, tag or id."""
    query = ("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    try:
        return _git(root, *query).decode().strip()
    except ConfigError as error:
        raise ConfigError(f"Git knows no commit `{ref}` in {root}.") from error


def merge_base(root: Path, ref: str) -> str:
    """Return the commit where the current branch left another one."""
    commit = resolve(root, ref)
    try:
        return _git(root, "merge-base", commit, "HEAD").decode().strip()
    except ConfigError as error:
        raise ConfigError(
            f"`{ref}` and the current branch share no history. A shallow clone lacks it."
        ) from error


def changed_files(root: Path, commit: str) -> list[str]:
    """Return files that differ from a commit, also when not committed yet. Renames give both."""
    diff = ("diff", "--name-only", "--no-renames", "--no-ext-diff", "--relative", "-z", commit)
    found = {
        *_names(_git(root, *diff, "--")),  # working tree
        *_names(_git(root, *diff, "HEAD", "--")),  # committed, even if undone in the working tree
        *_names(_git(root, "ls-files", "--others", "--exclude-standard", "-z")),
    }
    return sorted(found)


def blobs_of(root: Path, commit: str) -> dict[str, tuple[str, str]]:
    """Return mode and blob id of every file of a commit, whatever replaces it in the repository."""
    found = {}
    for entry in _names(_git(root, "--no-replace-objects", "ls-tree", "-r", "-z", commit)):
        meta, _, path = entry.partition("\t")
        mode, _, blob = meta.split()
        found[path] = (mode, blob)
    return found


def write_blobs(root: Path, blobs: Mapping[str, tuple[str, str]], folder: Path) -> None:
    """Write files as Git holds them, without the filters and attributes of the repository."""
    contents = _read_blobs(root, sorted({blob for mode, blob in blobs.values() if mode != MODULE}))
    for path, (mode, blob) in blobs.items():
        target = folder / path
        if mode == MODULE:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == LINK:
            target.symlink_to(contents[blob].decode("utf-8", "surrogateescape"))
        else:
            target.write_bytes(contents[blob])
            target.chmod(0o755 if mode == EXECUTABLE else 0o644)


def blob_id(content: bytes, like: str) -> str:
    """Return the id that Git gives a content, with the hash of another id."""
    digest = hashlib.sha256 if len(like) == 64 else hashlib.sha1
    return digest(b"blob %d\0" % len(content) + content).hexdigest()


def tracked_files(root: Path) -> list[str]:
    """Return every file of the index."""
    return _names(_git(root, "ls-files", "-z"))


def last_commit(root: Path, path: str) -> str | None:
    """Return the last commit that changed a file, None when it was never committed."""
    found = _git(root, "--no-replace-objects", "log", "-1", "--format=%H", "--", path)
    return found.decode().strip() or None


def changed_outside(root: Path, commit: str, path: str) -> list[str]:
    """Return commits of HEAD's history that changed a file and do not come before `commit`.

    Merges are left out: a merge commit made by the forge carries no new change. A merge can
    still bring back an older version of a file, so `last_commit` alone is not enough.
    """
    output = _git(
        root,
        "--no-replace-objects",
        "rev-list",
        "--full-history",
        "--no-merges",
        "HEAD",
        f"^{commit}",
        "--",
        path,
    )
    return output.decode().split()


def has_local_changes(root: Path, path: str) -> bool:
    """Tell whether a file differs from HEAD in the index or the working tree, or is untracked."""
    return bool(_git(root, "status", "--porcelain", "--untracked-files=all", "--", path).strip())


@dataclass(frozen=True)
class Signature:
    """What Git says about the signature of a commit."""

    status: str  # one letter of `%G?`
    signer: str  # `%GS`: for SSH, the principal of the allowed signers file
    key: str  # `%GF`: fingerprint of the key
    ssh: bool = False  # the commit object carries an SSH signature, whatever Git reports


SSH_SIGNATURE = b"-----BEGIN SSH SIGNATURE-----"
# Every verifier Git can call is pinned, so the repository cannot name a program that fakes one.
VERIFIERS = (
    "gpg.ssh.program=ssh-keygen",
    "gpg.program=gpg",
    "gpg.openpgp.program=gpg",
    "gpg.x509.program=gpgsm",
)


def signature(root: Path, commit: str, allowed_signers: Path) -> Signature:
    """Check the signature of a commit against an allowed signers file, not the user's setup.

    Replacement refs cannot swap the commit, and the repository cannot name another program to
    verify signatures. `ssh` is read from the commit object itself.
    """
    pinned = [option for item in VERIFIERS for option in ("-c", item)]
    output = _git(
        root,
        "--no-replace-objects",
        *pinned,
        "-c",
        f"gpg.ssh.allowedSignersFile={allowed_signers}",
        "log",
        "-1",
        "--no-show-signature",
        "--format=%G?%x00%GS%x00%GF",
        commit,
    ).decode("utf-8", "replace")
    status, signer, key = [*output.rstrip("\n").split("\0"), "", "", ""][:3]
    raw = _git(root, "--no-replace-objects", "cat-file", "commit", commit)
    header = raw.split(b"\n\n", 1)[0]
    ssh = any(
        line.split(b" ", 1)[-1] == SSH_SIGNATURE
        for line in header.split(b"\n")
        if line.startswith((b"gpgsig ", b"gpgsig-sha256 "))
    )
    return Signature(status=status, signer=signer, key=key, ssh=ssh)


def commits_since(root: Path, base: str, path: str) -> list[str]:
    """Return the commits after `base` on the current branch that changed a file, oldest first."""
    output = _git(
        root, "--no-replace-objects", "log", "--reverse", "--format=%H", f"{base}..HEAD", "--", path
    )
    return output.decode().split()


def show_file(root: Path, commit: str, path: str) -> bytes | None:
    """Return a file as a commit holds it, None when the commit has no such file."""
    try:
        return _git(root, "--no-replace-objects", "show", f"{commit}:{path}")
    except ConfigError:
        return None


def project_at(root: Path, commit: str) -> Project:
    """Return the project as it was in a commit."""
    blobs: dict[str, str] = {}
    for entry in _names(_git(root, "--no-replace-objects", "ls-tree", "-r", "-z", commit)):
        meta, _, path = entry.partition("\t")
        _, kind, blob = meta.split()
        if kind == "blob":
            blobs[path] = blob
    wanted = {blob for path, blob in blobs.items() if kind_of(path)}
    contents = _read_blobs(root, sorted(wanted))
    return Project.build(root, blobs, lambda path: decode(contents[blobs[path]]))


def _read_blobs(root: Path, blobs: list[str]) -> dict[str, bytes]:
    output = _git(
        root,
        "--no-replace-objects",
        "cat-file",
        "--batch",
        stdin="".join(f"{b}\n" for b in blobs).encode(),
    )
    contents: dict[str, bytes] = {}
    position = 0
    while position < len(output):
        end = output.index(b"\n", position)
        blob, _, size = output[position:end].decode().split()
        start = end + 1
        contents[blob] = output[start : start + int(size)]
        position = start + int(size) + 1
    return contents
