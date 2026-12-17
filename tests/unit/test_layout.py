"""Repository layout (SPEC 4.1), bilingual docs (SPEC 23, DOC-002) and licence (D-037)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# Folders with a fixed name in SPEC 4.1. `build/` is an output and is not in Git.
FOLDERS = (
    "agent/prompts",
    "agent/skills",
    "catalog/contracts/input",
    "catalog/contracts/landing",
    "catalog/contracts/legacy",
    "catalog/contracts/reference",
    "catalog/contracts/system",
    "catalog/contracts/target",
    "catalog/products/legacy",
    "catalog/products/target",
    "deliveries",
    "demo",
    "docs/en",
    "docs/examples",
    "docs/problems",
    "docs/vi",
    "evals/cases",
    "evals/reference",
    "evals/results",
    "governance/policies",
    "infrastructure",
    "ingestion",
    "inventory/sources/sqlserver",
    "inventory/sources/workbooks",
    "inventory/usage",
    "migrations",
    "monitors",
    "ops/incidents",
    "packs/core",
    "packs/marketing",
    "packs/retail-ecommerce",
    "packs/telco",
    "pipelines",
    "platforms/_canonical",
    "platforms/bigquery",
    "platforms/clickhouse",
    "platforms/databricks",
    "platforms/duckdb",
    "platforms/fabric",
    "platforms/snowflake",
    "reconciliations/control_figures",
    "reference_data",
    "reports",
    "src/harness/agent",
    "src/harness/bindings",
    "src/harness/core",
    "src/harness/extractors",
    "src/harness/interfaces",
    "standards/rules",
    "standards/sql",
    "tests/conformance/ingestion",
    "tests/conformance/orchestration",
    "tests/conformance/semantic",
    "tests/conformance/sql",
    "tests/conformance/transform",
    "tests/golden",
    "tests/integration",
    "tests/unit",
    "transforms/intermediate",
    "transforms/mart",
    "transforms/staging",
    "waves",
)

DOCS = (
    "agent-guide",
    "authoring-contracts",
    "canonical-sql",
    "catalog",
    "cli-reference",
    "concepts",
    "cutover",
    "extractors",
    "getting-started",
    "glossary",
    "ingestion",
    "lifecycle",
    "neutrality-and-bindings",
    "pipelines",
    "standards",
    "transforms",
    "troubleshooting",
    "writing-a-binding",
    "writing-a-pack",
)


def heading_levels(text: str) -> list[int]:
    """Return heading levels in order. A `#` inside a code fence is not a heading."""
    levels: list[int] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (match := re.match(r"(#{1,6})\s", line)):
            levels.append(len(match.group(1)))
    return levels


@pytest.mark.parametrize("folder", FOLDERS)
def test_spec_folder_exists(repo_root: Path, folder: str) -> None:
    assert (repo_root / folder).is_dir()


@pytest.mark.parametrize("language", ["en", "vi"])
def test_docs_have_exactly_the_spec_pages(repo_root: Path, language: str) -> None:
    folder = repo_root / "docs" / language
    found = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
    assert found == [f"{name}.md" for name in DOCS]


@pytest.mark.parametrize(
    ("english", "vietnamese"),
    [("README.md", "README.vi.md"), *((f"docs/en/{n}.md", f"docs/vi/{n}.md") for n in DOCS)],
)
def test_english_and_vietnamese_have_the_same_headings(
    repo_root: Path, english: str, vietnamese: str
) -> None:
    expected = heading_levels((repo_root / english).read_text(encoding="utf-8"))
    assert expected, f"{english} has no heading"
    assert heading_levels((repo_root / vietnamese).read_text(encoding="utf-8")) == expected


def test_heading_levels_ignore_comments_in_code_fences() -> None:
    assert heading_levels("# A\n```bash\n# comment\n```\n### B\n#tag\n") == [1, 3]


def test_licence_is_mit(repo_root: Path) -> None:
    text = " ".join((repo_root / "LICENSE").read_text(encoding="utf-8").split())
    assert text.startswith("MIT License Copyright (c)")
    assert "Permission is hereby granted, free of charge, to any person obtaining a copy" in text
    assert 'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND' in text
