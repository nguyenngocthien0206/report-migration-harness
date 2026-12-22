"""The content hash of a pack (`packs.lock`, SPEC 15.1): every path and its LF-normalized content.

The hash must be the same on every checkout of the same content (line endings, mtimes, creation
order), and change with any content, rename, addition or deletion.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

import pytest

from harness.core.oracle import content_digest
from harness.core.packs.lock import pack_digest
from harness.core.project import Project
from packs_support import FIXTURES, GLOSSARY, METRIC, PACK, SAMPLE, add_sample, write


@pytest.fixture
def root(project: Path) -> Path:
    add_sample(project)
    return project


def digest(root: Path, name: str = "sample") -> str:
    return pack_digest(Project.load(root), name)


def expected_digest(root: Path, name: str) -> str:
    """The documented algorithm, written out independently."""
    folder = root / "packs" / name
    lines = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        relative = path.relative_to(folder).as_posix()
        if any(part.startswith(".") for part in relative.split("/")):
            continue
        lines.append(f"{relative}\0{content_digest(path.read_bytes())}\n")
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def test_digest_is_sha256_hex(root: Path) -> None:
    value = digest(root)
    assert len(value) == 64
    assert set(value) <= set("0123456789abcdef")


@pytest.mark.parametrize("name", ["sample", "retail-ecommerce", "core"])
def test_digest_follows_the_documented_algorithm(root: Path, name: str) -> None:
    assert digest(root, name) == expected_digest(root, name)


def test_digest_is_the_same_twice(root: Path) -> None:
    assert digest(root) == digest(root)


def test_crlf_and_lf_give_the_same_digest(root: Path) -> None:
    before = digest(root)
    for path in (root / SAMPLE).rglob("*.yaml"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert digest(root) == before


def test_creation_order_and_mtime_do_not_change_the_digest(root: Path, tmp_path: Path) -> None:
    before = digest(root)
    files = sorted((root / SAMPLE).rglob("*"))
    contents = {p.relative_to(root): p.read_bytes() for p in files if p.is_file()}
    shutil.rmtree(root / SAMPLE)
    for number, (relative, data) in enumerate(sorted(contents.items(), reverse=True)):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        os.utime(target, (1_000_000 + number * 3600, 1_000_000 + number * 3600))
    assert digest(root) == before


@pytest.mark.parametrize(
    "change",
    ["content", "whitespace", "rename", "add", "delete", "move into a folder"],
)
def test_any_change_of_the_files_changes_the_digest(root: Path, change: str) -> None:
    before = digest(root)
    glossary = root / GLOSSARY
    if change == "content":
        glossary.write_text(glossary.read_text("utf-8").replace("Widget", "Gizmo", 1), "utf-8")
    elif change == "whitespace":
        glossary.write_text(glossary.read_text("utf-8") + "\n", "utf-8")
    elif change == "rename":
        glossary.rename(glossary.with_name("words.yaml"))
    elif change == "add":
        write(root, f"{SAMPLE}/seeds/widgets.csv", "event_date,amount\n2026-01-05,1\n")
    elif change == "delete":
        (root / FIXTURES / "boundary.yaml").unlink()
    else:
        target = root / SAMPLE / "glossary" / "extra" / "terms.yaml"
        target.parent.mkdir()
        glossary.rename(target)
    assert digest(root) != before


def test_swapping_contents_of_two_files_changes_the_digest(root: Path) -> None:
    before = digest(root)
    first, second = root / FIXTURES / "basic.yaml", root / FIXTURES / "boundary.yaml"
    a, b = first.read_bytes(), second.read_bytes()
    first.write_bytes(b)
    second.write_bytes(a)
    assert digest(root) != before


@pytest.mark.parametrize(
    "hidden", [".gitkeep", "metrics/.DS_Store", ".cache/notes.yaml", "glossary/.terms.yaml.swp"]
)
def test_hidden_files_are_ignored(root: Path, hidden: str) -> None:
    before = digest(root)
    write(root, f"{SAMPLE}/{hidden}", "anything\n")
    assert digest(root) == before


def test_other_packs_do_not_change_the_digest(root: Path) -> None:
    before = digest(root)
    write(root, "packs/sample-extra/pack.yaml", "name: sample-extra\n")
    write(root, "packs/core/glossary/terms.yaml", "terms: []\n")
    (root / METRIC).with_name("x.txt").write_text("in the pack\n", "utf-8")
    after_own_change = digest(root)
    (root / METRIC).with_name("x.txt").unlink()
    assert digest(root) == before
    assert after_own_change != before


def test_pack_yaml_is_part_of_the_digest(root: Path) -> None:
    before = digest(root)
    (root / PACK).write_text((root / PACK).read_text("utf-8").replace("beta", "stable"), "utf-8")
    assert digest(root) != before
