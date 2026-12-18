"""Golden translations for the platforms other than the reference engine (SPEC 7.3, compile level).

Solved when (canonical-sql): `uv run pytest tests/conformance/sql` is green: golden translations
for the other five platforms.

Each golden file is reviewed by a human against the platform's official documentation, not copied
from the renderer. `HARNESS_WRITE_GOLDEN=1 uv run pytest tests/conformance/sql/test_golden.py`
writes the files that are missing and skips those tests so that the run is not green until a
human has reviewed them and run again; it never overwrites an existing file. To change a golden
file, delete it, regenerate it, review it, and note the change in PROGRESS.md.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest
import sqlglot
from sql_catalog import (
    GOLDEN,
    OTHERS,
    ROOT,
    dialect,
    functions,
    overrides,
    raw_functions,
    typemap,
)

from harness.core.project import Project
from harness.core.sql import render_file, render_sql, vector_sql

MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
MART_GOLDEN = "ret_001_mart"
# Harness functions that no platform has under this name: a translation must replace them.
HARNESS_ONLY = {
    "format_year_month": OTHERS,
    "to_local": OTHERS,
    "to_utc": OTHERS,
    "surrogate_key": OTHERS,
    "date_trunc_week": OTHERS,
    "round_half_even": OTHERS,
    "week_of_year": OTHERS,
    # BigQuery has SAFE_DIVIDE with the same meaning.
    "safe_divide": tuple(p for p in OTHERS if p != "bigquery"),
}


def cases() -> list[tuple[str, str]]:
    """Return (platform, function) for every function a platform supports."""
    return [
        (platform, str(raw["name"]))
        for platform in OTHERS
        for raw in raw_functions()
        if platform not in (raw.get("unsupported_on") or [])
    ]


def vector_cases() -> list[tuple[str, str, int]]:
    """Return (platform, function, vector index) for every vector a platform runs (SPEC 7.3)."""
    counts = {str(raw["name"]): len(raw.get("vectors") or []) for raw in raw_functions()}
    return [(p, name, index) for p, name in cases() for index in range(counts[name])]


def golden_file(platform: str, name: str) -> Path:
    return GOLDEN / platform / f"{name}.sql"


def compare_with_golden(platform: str, name: str, rendered: str) -> None:
    """Assert equality with the golden file, or write it when it is missing and writing is on."""
    path = golden_file(platform, name)
    shown = path.relative_to(ROOT).as_posix()
    if not path.is_file():
        if os.environ.get("HARNESS_WRITE_GOLDEN") == "1":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(rendered.strip() + "\n", encoding="utf-8")
            pytest.skip(f"wrote {shown}: review it against the {platform} docs, then run again")
        pytest.fail(f"golden file {shown} is missing (HARNESS_WRITE_GOLDEN=1 writes it)")
    expected = path.read_text(encoding="utf-8").strip()
    assert rendered.strip() == expected, f"{shown} differs; golden files are never overwritten"


def render_vector(platform: str, name: str, index: int = 0) -> str:
    function = functions()[name]
    canonical = vector_sql(function, function.vectors[index])
    return render_sql(
        canonical, dialect(platform), overrides=overrides(platform), typemap=typemap(platform)
    )


@pytest.mark.parametrize(("platform", "name", "index"), vector_cases())
def test_function_translation_equals_golden(platform: str, name: str, index: int) -> None:
    compare_with_golden(platform, f"{name}.{index}", render_vector(platform, name, index))


@pytest.mark.parametrize(
    ("platform", "name"),
    [(p, name) for name, platforms in sorted(HARNESS_ONLY.items()) for p in platforms],
)
def test_harness_functions_are_translated_not_passed_through(platform: str, name: str) -> None:
    if (platform, name) not in cases():
        pytest.skip(f"{name} is unsupported on {platform}")
    rendered = render_vector(platform, name)
    assert not re.search(rf"\b{name}\s*\(", rendered, re.IGNORECASE), rendered


@pytest.fixture
def example_with_repository_platforms(tmp_path: Path, examples: Path) -> Project:
    """The example project with the platform data and full catalog of this repository."""
    root = Path(shutil.copytree(examples, tmp_path / "project"))
    shutil.rmtree(root / "platforms")
    shutil.copytree(ROOT / "platforms", root / "platforms", ignore=shutil.ignore_patterns(".*"))
    return Project.load(root)


@pytest.mark.parametrize("platform", OTHERS)
def test_example_mart_translation_equals_golden(
    platform: str, example_with_repository_platforms: Project
) -> None:
    rendered = render_file(example_with_repository_platforms, MART_SQL, platform)
    assert "'Asia/Ho_Chi_Minh'" in rendered
    compare_with_golden(platform, MART_GOLDEN, rendered)


def golden_files() -> list[tuple[str, str]]:
    return sorted(
        (path.parent.name, path.stem) for path in GOLDEN.glob("*/*.sql") if path.is_file()
    )


@pytest.mark.parametrize(("platform", "name"), golden_files())
def test_golden_file_parses_in_its_dialect(platform: str, name: str) -> None:
    assert platform in OTHERS, f"golden/{platform} is not a platform of the suite"
    text = golden_file(platform, name).read_text(encoding="utf-8")
    statements = sqlglot.parse(text, read=dialect(platform))
    assert len([s for s in statements if s is not None]) == 1, f"{platform}/{name}.sql"


@pytest.mark.parametrize(("platform", "name"), golden_files())
def test_golden_file_belongs_to_a_supported_function(platform: str, name: str) -> None:
    # A stale golden file would hide a function that was removed or marked unsupported.
    function, _, index = name.rpartition(".")
    current = index.isdigit() and (platform, function, int(index)) in vector_cases()
    assert name == MART_GOLDEN or current, f"{platform}/{name}.sql is stale"


def test_every_platform_has_golden_files() -> None:
    assert {platform for platform, _ in golden_files()} == set(OTHERS)
