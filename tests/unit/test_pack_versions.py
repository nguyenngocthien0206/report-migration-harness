"""Pack versions and constraints (SPEC 15.1 "packs are pinned"): SemVer 2.0.0 and caret ranges.

The expansions are those shared by npm and Cargo (docs/REFERENCES.md, "Pack version pins"). A bare
version is refused because the two disagree on it (Q-052).
"""

from __future__ import annotations

import itertools
import random

import pytest

from harness.core.packs.versions import parse_version, satisfies

# --- parse_version ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["0.0.0", "1.0.0", "10.20.30", "1.2.3-alpha", "1.2.3-alpha.1", "1.2.3-0.3.7",
     "1.2.3-x.7.z.92", "1.2.3+build.5", "1.2.3-rc.1+build.5", "1.0.0-alpha-a.b-c"],
)  # fmt: skip
def test_valid_semver_is_parsed(text: str) -> None:
    assert parse_version(text) == parse_version(text)


@pytest.mark.parametrize(
    "text",
    ["", "1", "1.0", "1.0.0.0", "v1.0.0", "01.0.0", "1.01.0", "1.0.01", "1.0.0-",
     "1.0.0-01", "1.0.0+", "1.0.0-alpha..1", "a.b.c", "-1.0.0",
     "1.0.0-al pha"],
)  # fmt: skip
def test_anything_else_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        parse_version(text)


# The chain of semver.org, item 11, plus numeric fields compared as numbers.
ORDERED = [
    "0.9.9",
    "1.0.0-alpha",
    "1.0.0-alpha.1",
    "1.0.0-alpha.beta",
    "1.0.0-beta",
    "1.0.0-beta.2",
    "1.0.0-beta.11",
    "1.0.0-rc.1",
    "1.0.0",
    "1.0.1",
    "1.9.0",
    "1.10.0",
    "2.0.0",
    "10.0.0",
]


def test_versions_sort_by_semver_precedence() -> None:
    shuffled = ORDERED[:]
    random.Random(7).shuffle(shuffled)  # noqa: S311 - a fixed order, not security
    assert [str(v) for v in sorted(parse_version(t) for t in shuffled)] == ORDERED


@pytest.mark.parametrize(("lower", "higher"), list(itertools.pairwise(ORDERED)))
def test_each_neighbour_is_strictly_lower(lower: str, higher: str) -> None:
    assert parse_version(lower) < parse_version(higher)
    assert not parse_version(higher) < parse_version(lower)
    assert parse_version(lower) != parse_version(higher)


def test_numeric_identifier_is_lower_than_alphanumeric() -> None:
    assert parse_version("1.0.0-1") < parse_version("1.0.0-a")
    assert parse_version("1.0.0-9") < parse_version("1.0.0-10")


def test_build_metadata_is_ignored_for_order_and_equality() -> None:
    assert parse_version("1.0.0+a") == parse_version("1.0.0+b") == parse_version("1.0.0")
    assert not parse_version("1.0.0+a") < parse_version("1.0.0+b")
    assert not parse_version("1.0.0+b") < parse_version("1.0.0+a")


# --- satisfies --------------------------------------------------------------------------------

# (constraint, version, expected)
TABLE = [
    # caret, major above 0
    ("^1.2.3", "1.2.3", True), ("^1.2.3", "1.2.2", False), ("^1.2.3", "1.9.9", True),
    ("^1.2.3", "2.0.0", False),
    ("^1.2", "1.2.0", True), ("^1.2", "1.1.9", False), ("^1.2", "1.99.0", True),
    ("^1.2", "2.0.0", False),
    ("^1", "1.0.0", True), ("^1", "1.99.99", True), ("^1", "0.9.9", False), ("^1", "2.0.0", False),
    ("^1.0", "1.0.0", True), ("^1.0", "1.4.2", True), ("^1.0", "2.0.0", False),
    # caret below 1.0.0: the leftmost non-zero field is fixed
    ("^0.2.3", "0.2.3", True), ("^0.2.3", "0.2.9", True), ("^0.2.3", "0.2.2", False),
    ("^0.2.3", "0.3.0", False),
    ("^0.2", "0.2.0", True), ("^0.2", "0.2.99", True), ("^0.2", "0.3.0", False),
    ("^0.1", "0.1.0", True), ("^0.1", "0.2.0", False), ("^0.1", "1.0.0", False),
    ("^0.0.3", "0.0.3", True), ("^0.0.3", "0.0.4", False), ("^0.0.3", "0.0.2", False),
    ("^0.0", "0.0.0", True), ("^0.0", "0.0.9", True), ("^0.0", "0.1.0", False),
    ("^0", "0.0.0", True), ("^0", "0.9.9", True), ("^0", "1.0.0", False),
    # tilde
    ("~1.2.3", "1.2.3", True), ("~1.2.3", "1.2.9", True), ("~1.2.3", "1.2.2", False),
    ("~1.2.3", "1.3.0", False),
    ("~1.2", "1.2.0", True), ("~1.2", "1.2.9", True), ("~1.2", "1.3.0", False),
    ("~1", "1.0.0", True), ("~1", "1.9.0", True), ("~1", "2.0.0", False),
    # exact and partial `=`
    ("=1.2.3", "1.2.3", True), ("=1.2.3", "1.2.4", False), ("=1.2.3", "1.2.2", False),
    ("=1.2", "1.2.0", True), ("=1.2", "1.2.9", True), ("=1.2", "1.3.0", False),
    ("=1.2", "1.1.9", False),
    # comparators, partial versions filled with zeros except where it would widen them
    (">=0.1", "0.1.0", True), (">=0.1", "0.0.9", False), (">=0.1", "3.0.0", True),
    (">1.2", "1.2.9", False), (">1.2", "1.3.0", True),
    ("<=1.2", "1.2.9", True), ("<=1.2", "1.3.0", False),
    (">1.2.3", "1.2.3", False), (">1.2.3", "1.2.4", True),
    ("<1.0.0", "0.9.9", True), ("<1.0.0", "1.0.0", False),
    ("<=1.0.0", "1.0.0", True),
    # comma = and, spaces allowed
    (">=0.1,<0.2", "0.1.0", True), (">=0.1,<0.2", "0.1.7", True), (">=0.1,<0.2", "0.2.0", False),
    (">=0.1,<0.2", "0.0.9", False),
    (">= 0.1 , < 0.2", "0.1.5", True), (">= 0.1 , < 0.2", "0.2.0", False),
    (">=1.0.0, <1.5.0, >1.1.0", "1.2.0", True), (">=1.0.0, <1.5.0, >1.1.0", "1.1.0", False),
    # pre-releases only when a comparator names one with the same MAJOR.MINOR.PATCH
    ("^1.0", "1.1.0-beta.1", False),
    (">=1.0.0", "2.0.0-rc.1", False),
    (">=0.1,<0.2", "0.1.5-rc.1", False),
    (">=1.1.0-beta.0,<2", "1.1.0-beta.1", True),
    (">=1.1.0-beta.0,<2", "1.1.0-alpha", False),
    (">=1.1.0-beta.0,<2", "1.2.0-beta.1", False),
    (">=1.1.0-beta.0,<2", "1.2.0", True),
    ("^1.0.0-beta.1", "1.0.0-beta.2", True), ("^1.0.0-beta.1", "1.0.0-alpha", False),
    ("^1.0.0-beta.1", "1.0.0", True), ("^1.0.0-beta.1", "1.0.1-beta.1", False),
    ("=1.0.0-rc.1", "1.0.0-rc.1", True), ("=1.0.0-rc.1", "1.0.0", False),
    # build metadata of the version does not matter
    ("=1.2.3", "1.2.3+build.9", True), ("^1.0", "1.4.0+sha.abc", True),
]  # fmt: skip


@pytest.mark.parametrize(("constraint", "version", "expected"), TABLE)
def test_constraint_table(constraint: str, version: str, expected: bool) -> None:
    assert satisfies(version, constraint) is expected


def test_harness_requirement_of_the_skeleton_packs() -> None:
    assert satisfies("0.1.0", ">=0.1,<0.2")
    assert not satisfies("0.2.0", ">=0.1,<0.2")


@pytest.mark.parametrize("constraint", ["1.2.3", "1.2", "1", "0.1.0"])
def test_bare_version_is_refused_because_npm_and_cargo_disagree(constraint: str) -> None:
    with pytest.raises(ValueError, match="operator"):
        satisfies("1.2.3", constraint)


@pytest.mark.parametrize(
    "constraint",
    ["", " ", "^", "~", ">=", "^x", "^1.x", ">>1.0", "=>1.0", "^1.2.3.4", "^v1.0",
     ">=1.0,", ",>=1.0", ">=1.0,,<2", "latest", "1.0.0 || 2.0.0", "^01.0", "^1.0-"],
)  # fmt: skip
def test_bad_constraint_is_refused(constraint: str) -> None:
    with pytest.raises(ValueError):
        satisfies("1.0.0", constraint)


@pytest.mark.parametrize("version", ["1.0", "v1.0.0", "", "01.0.0"])
def test_bad_version_is_refused(version: str) -> None:
    with pytest.raises(ValueError):
        satisfies(version, "^1.0")
