"""Versions and version constraints of packs: SemVer 2.0.0 and caret, tilde and comparators.

The ranges are those npm and Cargo share (`docs/REFERENCES.md`). A bare version is refused,
because npm reads it as exact and Cargo as a caret range (Q-052): write `=1.2.3` or `^1.2.3`.
Comparators joined by commas must all hold, as in Cargo. A pre-release version matches only
a constraint that names a pre-release of the same `MAJOR.MINOR.PATCH`.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass

CORE = r"(0|[1-9]\d*)"
IDENTIFIER = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
VERSION = re.compile(
    rf"^{CORE}\.{CORE}\.{CORE}"
    rf"(?:-({IDENTIFIER}(?:\.{IDENTIFIER})*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
PARTIAL = re.compile(rf"^{CORE}(?:\.{CORE}(?:\.{CORE}(?:-([0-9A-Za-z.-]+))?)?)?$")
OPERATOR = re.compile(r"^(\^|~|>=|<=|>|<|=)?\s*(.+)$")


@functools.total_ordering
@dataclass(frozen=True)
class Version:
    """A SemVer 2.0.0 version. Build metadata is kept but takes no part in ordering."""

    major: int
    minor: int
    patch: int
    pre: tuple[str, ...] = ()
    build: str = ""

    @property
    def core(self) -> tuple[int, int, int]:
        """Return MAJOR, MINOR and PATCH."""
        return (self.major, self.minor, self.patch)

    def __eq__(self, other: object) -> bool:
        """Equal by precedence: build metadata does not count."""
        if not isinstance(other, Version):
            return NotImplemented
        return (self.core, self.pre) == (other.core, other.pre)

    def __hash__(self) -> int:
        """Hash by precedence."""
        return hash((self.core, self.pre))

    def __lt__(self, other: Version) -> bool:
        """Order by SemVer precedence (semver.org, item 11)."""
        if self.core != other.core:
            return self.core < other.core
        if not self.pre or not other.pre:
            return bool(self.pre) and not other.pre
        for mine, theirs in zip(self.pre, other.pre, strict=False):
            if mine != theirs:
                return _identifier_key(mine) < _identifier_key(theirs)
        return len(self.pre) < len(other.pre)

    def __str__(self) -> str:
        """Write the version back."""
        text = ".".join(map(str, self.core))
        if self.pre:
            text += "-" + ".".join(self.pre)
        return text + (f"+{self.build}" if self.build else "")


def _identifier_key(identifier: str) -> tuple[int, int, str]:
    """Numeric identifiers sort numerically and before alphanumeric ones."""
    if identifier.isdigit():
        return (0, int(identifier), "")
    return (1, 0, identifier)


def parse_version(text: str) -> Version:
    """Read a full SemVer 2.0.0 version, such as `1.2.3-beta.1+build.5`."""
    found = VERSION.match(text.strip())
    if found is None:
        raise ValueError(f"`{text}` is not a version MAJOR.MINOR.PATCH (SemVer 2.0.0).")
    major, minor, patch, pre, build = found.groups()
    identifiers = tuple(pre.split(".")) if pre else ()
    return Version(int(major), int(minor), int(patch), identifiers, build or "")


@dataclass(frozen=True)
class _Comparator:
    operator: str  # one of >=, >, <=, <, =
    version: Version

    def holds(self, version: Version) -> bool:
        if self.operator == "=":
            return version == self.version
        if self.operator == ">=":
            return version >= self.version
        if self.operator == ">":
            return version > self.version
        if self.operator == "<=":
            return version <= self.version
        return version < self.version


def satisfies(version: str, constraint: str) -> bool:
    """Tell whether a version meets a constraint, such as `^1.0` or `>=0.1,<0.2`."""
    candidate = parse_version(version)
    comparators = parse_constraint(constraint)
    if candidate.pre and not any(
        item.version.pre and item.version.core == candidate.core for item in comparators
    ):
        return False
    return all(item.holds(candidate) for item in comparators)


def parse_constraint(constraint: str) -> list[_Comparator]:
    """Turn a constraint into comparators that must all hold."""
    parts = [part.strip() for part in constraint.split(",")]
    if not constraint.strip() or not all(parts):
        raise ValueError(f"`{constraint}` is not a version constraint.")
    found: list[_Comparator] = []
    for part in parts:
        found.extend(_comparators(part, constraint))
    return found


def _comparators(part: str, constraint: str) -> list[_Comparator]:
    matched = OPERATOR.match(part)
    if matched is None:
        raise ValueError(f"`{constraint}` is not a version constraint.")
    if matched.group(1) is None:
        raise ValueError(
            f"`{constraint}`: `{part}` needs an operator; write `={part}` for exactly that "
            f"version or `^{part}` for compatible ones (Q-052)."
        )
    operator, rest = matched.group(1), matched.group(2).strip()
    partial = PARTIAL.match(rest)
    if partial is None:
        raise ValueError(f"`{constraint}`: `{rest}` is not a version.")
    major_text, minor_text, patch_text, pre_text = partial.groups()
    numbers = [int(text) for text in (major_text, minor_text, patch_text) if text is not None]
    pre = tuple(pre_text.split(".")) if pre_text else ()
    major, minor, patch = [*numbers, 0, 0][:3]
    low = Version(major, minor, patch, pre)
    if operator == "^":
        return [_Comparator(">=", low), _Comparator("<", _caret_top(numbers))]
    if operator == "~":
        return [_Comparator(">=", low), _Comparator("<", _caret_top(numbers, partial=True))]
    if len(numbers) < 3:  # a partial version stands for its whole range, as in npm and Cargo
        top = _caret_top(numbers, partial=True)
        if operator == "=":
            return [_Comparator(">=", low), _Comparator("<", top)]
        if operator == ">":
            return [_Comparator(">=", top)]
        if operator == "<=":
            return [_Comparator("<", top)]
    return [_Comparator(operator, low)]


def _caret_top(numbers: list[int], *, partial: bool = False) -> Version:
    """The first version a caret range leaves out; `partial` gives the range of `=1.2` instead."""
    if partial or len(numbers) == 1 or numbers[0] != 0:
        if len(numbers) == 1 or (not partial and numbers[0] != 0):
            return Version(numbers[0] + 1, 0, 0)
        return Version(numbers[0], numbers[1] + 1, 0)
    if numbers[1] != 0 or len(numbers) == 2:
        return Version(0, numbers[1] + 1, 0)
    return Version(0, 0, numbers[2] + 1)
