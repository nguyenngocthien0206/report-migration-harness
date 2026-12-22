"""Security and documentation rules: SEC-002, DOC-001 and DOC-002."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.loading import DataPath
from harness.core.protection import main_state, reached
from harness.core.standards.registry import Context, Hit, at, items, rule, where
from harness.core.standards.rules.common import documents

PASSWORD_URL = re.compile(r"://[^/\s:@]+:[^/\s@]+@")
SECRET_REF = "_secret_ref"  # noqa: S105  # pragma: allowlist secret - a key suffix
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


@rule("SEC-002")
def no_secrets(context: Context, item: Rule) -> Iterator[Hit]:
    """No literal secret, secret value in a `*_secret_ref`, or URL with a password."""
    keys = {str(key).lower() for key in items(item, "secret_keys")}
    ref = re.compile(str(item.params.get("ref_pattern", r"^[A-Z][A-Z0-9_]*$")))
    for kind in sorted(token for token in item.applies_to if ":" not in token):
        for artifact in documents(context, kind):
            for path, problem in _secrets(artifact.data, (), keys, ref):
                yield Hit(
                    at(artifact, path), {"where": where(path) or artifact.path, "problem": problem}
                )


def _secrets(
    value: Any, path: DataPath, keys: set[str], ref: re.Pattern[str]
) -> Iterator[tuple[DataPath, str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            name = str(key).lower()
            here = (*path, key)
            if name.endswith(SECRET_REF):
                if isinstance(item, str) and not ref.match(item):
                    yield here, "a `*_secret_ref` must name a secret, not hold its value"
            elif (name in keys or any(name.endswith(f"_{k}") for k in keys)) and _literal(item):
                yield here, f"`{key}` holds a literal secret"
            else:
                yield from _secrets(item, here, keys, ref)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _secrets(item, (*path, index), keys, ref)
    elif isinstance(value, str) and PASSWORD_URL.search(value):
        yield path, "the URL holds a password"


def _literal(value: Any) -> bool:
    return isinstance(value, str | int | float) and not isinstance(value, bool) and value != ""


def headings(text: str) -> list[tuple[int, str]]:
    """Return level and title of each heading; `#` inside a code fence is no heading."""
    found: list[tuple[int, str]] = []
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        match = None if fenced else HEADING.match(line)
        if match:
            found.append((len(match.group(1)), match.group(2)))
    return found


@rule("DOC-001")
def analysis_sections(context: Context, item: Rule) -> Iterator[Hit]:
    """Every migration has an analysis with the required `##` sections."""
    sections = [str(section) for section in items(item, "sections")]
    for manifest in documents(context, "manifest"):
        state = main_state(manifest.data)
        if state is None or not reached(state, "analyzed"):
            continue  # the analysis is written while analyzing (SPEC 9)
        file = f"{manifest.folder}/analysis.md"
        migration = str(manifest.data.get("id") or manifest.path)  # the waiver target
        if not context.project.has_file(file):
            hint = f"Write {file} with the sections {', '.join(sections)}."
            values = {"file": file, "section": sections[0]}
            yield Hit(manifest.path, values, target=migration, hint=hint)
            continue
        have = {title.lower() for level, title in headings(_read(context, file)) if level == 2}
        for section in sections:
            if section.lower() not in have:
                yield Hit(file, {"file": file, "section": section}, target=migration)


@rule("DOC-002")
def mirrors(context: Context, item: Rule) -> Iterator[Hit]:
    """English and Vietnamese docs have the same files and the same heading levels."""
    english = str(item.params.get("english", "docs/en")).rstrip("/")
    vietnamese = str(item.params.get("vietnamese", "docs/vi")).rstrip("/")
    left = _markdown(context, english)
    right = _markdown(context, vietnamese)
    for name in sorted(left - right):
        yield Hit(
            f"{english}/{name}",
            {"file": f"{english}/{name}", "problem": f"{vietnamese}/{name} is missing"},
        )
    for name in sorted(right - left):
        yield Hit(
            f"{vietnamese}/{name}",
            {"file": f"{vietnamese}/{name}", "problem": f"{english}/{name} is missing"},
        )
    for name in sorted(left & right):
        a = [level for level, _ in headings(_read(context, f"{english}/{name}"))]
        b = [level for level, _ in headings(_read(context, f"{vietnamese}/{name}"))]
        if a != b:
            problem = f"heading levels {b} differ from {a} in {english}/{name}"
            yield Hit(f"{vietnamese}/{name}", {"file": f"{vietnamese}/{name}", "problem": problem})


def _markdown(context: Context, folder: str) -> set[str]:
    """Markdown files under a docs folder; `docs/` is outside the managed folders of SPEC 4.1."""
    base = context.root / folder
    if not base.is_dir():
        return set()
    return {
        path.relative_to(base).as_posix()
        for path in base.rglob("*.md")
        if path.is_file() and not any(part.startswith(".") for part in path.relative_to(base).parts)
    }


def _read(context: Context, path: str) -> str:
    return (context.root / path).read_text("utf-8")
