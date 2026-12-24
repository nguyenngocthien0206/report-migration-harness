"""pyproject.toml, CI and pre-commit keep the promises of SPEC 4.2 and 22."""

from __future__ import annotations

import re
from fnmatch import fnmatch
from importlib.metadata import PackageNotFoundError, distribution, packages_distributions
from pathlib import Path
from typing import Any

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from ruamel.yaml import YAML

from harness.core.registry import discover_bindings, is_installed

PROJECT = "report-migration-harness"
SPEC_EXTRAS = (
    "duckdb",
    "sqlalchemy",
    "mssql",
    "excel",
    "dlt",
    "dbt",
    "metricflow",
    "soda",
    "airflow",
    "databricks",
    "fabric",
    "snowflake",
    "bigquery",
    "clickhouse",
    "datahub",
    "mcp",
)
# Owner decision of 2026-12-17 in PROGRESS.md, until `monitoring-and-alerting`.
NOT_IN_DEV_ALL = {"soda"}


@pytest.fixture(scope="module")
def extras(pyproject: dict[str, Any]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = pyproject["project"]["optional-dependencies"]
    return found


def expand(extras: dict[str, list[str]], name: str) -> set[str]:
    """Return the requirements of an extra, following references to the project itself."""
    result: set[str] = set()
    for line in extras[name]:
        requirement = Requirement(line)
        if canonicalize_name(requirement.name) == PROJECT:
            for nested in requirement.extras:
                result |= expand(extras, nested)
        else:
            result.add(str(requirement))
    return result


@pytest.mark.parametrize("extra", [*SPEC_EXTRAS, "dev-all"])
def test_spec_extra_is_declared(extras: dict[str, list[str]], extra: str) -> None:
    assert extra in extras


@pytest.mark.parametrize("extra", sorted(set(SPEC_EXTRAS) - NOT_IN_DEV_ALL))
def test_dev_all_installs_every_other_extra(extras: dict[str, list[str]], extra: str) -> None:
    assert expand(extras, extra) <= expand(extras, "dev-all")


def test_dev_all_leaves_out_soda_until_monitoring_is_solved(extras: dict[str, list[str]]) -> None:
    assert not expand(extras, "soda") & expand(extras, "dev-all")


def test_duckdb_stays_on_the_approved_line(extras: dict[str, list[str]]) -> None:
    versions = [Requirement(line).specifier for line in extras["duckdb"]]
    assert len(versions) == 1
    assert versions[0].contains("1.5.6")
    assert not versions[0].contains("1.6.0")
    assert not versions[0].contains("2.0.1")


def test_core_dependencies_are_the_spec_allow_list(pyproject: dict[str, Any]) -> None:
    names = {canonicalize_name(Requirement(d).name) for d in pyproject["project"]["dependencies"]}
    allowed = {"pydantic", "ruamel-yaml", "jsonschema", "typer", "rich", "sqlglot", "jinja2"}
    assert names <= allowed


def test_project_targets_python_3_12(pyproject: dict[str, Any]) -> None:
    supported = SpecifierSet(pyproject["project"]["requires-python"])
    assert supported.contains("3.12.0")
    assert not supported.contains("3.11.9")


def test_every_binding_that_needs_packages_names_an_extra_that_installs_them(
    extras: dict[str, list[str]],
) -> None:
    # Otherwise "uv sync --extra <extra>" in the error message would not help.
    broken = [
        f"{b.layer}/{b.name}: extra={b.extra}"
        for b in discover_bindings()
        if (b.modules or b.extra) and not extras.get(b.extra or "")
    ]
    assert broken == []


def has_distributions(requirements: set[str]) -> bool:
    try:
        for line in requirements:
            distribution(Requirement(line).name)
    except PackageNotFoundError:
        return False
    return True


def test_binding_is_installed_once_its_extra_is(extras: dict[str, list[str]]) -> None:
    # Catches a wrong import name in `modules`. Covers whatever this environment has.
    broken = [
        f"{b.layer}/{b.name}: {b.modules}"
        for b in discover_bindings()
        if b.extra and has_distributions(expand(extras, b.extra)) and not is_installed(b)
    ]
    assert broken == []


def test_core_may_not_import_what_an_extra_installs(
    extras: dict[str, list[str]], pyproject: dict[str, Any]
) -> None:
    contracts = pyproject["tool"]["importlinter"]["contracts"]
    forbidden = next(set(c["forbidden_modules"]) for c in contracts if c["id"] == "neutral-core")
    installed = {canonicalize_name(d) for dists in packages_distributions().values() for d in dists}
    wanted = {canonicalize_name(Requirement(line).name) for line in expand(extras, "dev-all")}
    covered = {
        canonicalize_name(name)
        for module, names in packages_distributions().items()
        if module in forbidden
        for name in names
    }
    # apache-airflow 3 is a meta package; its code ships in apache-airflow-core.
    assert (wanted & installed) - covered == set()


def ci_commands(root: Path) -> str:
    workflow = YAML(typ="safe").load(root / ".github" / "workflows" / "ci.yml")
    steps = [step for job in workflow["jobs"].values() for step in job["steps"]]
    return "\n".join(step["run"] for step in steps if "run" in step)


@pytest.mark.parametrize(
    "command",
    [
        r"uv sync .*--extra dev-all",
        r"ruff check \.",
        r"ruff format --check \.",
        r"mypy",
        r"lint-imports",
        r"pytest",
    ],
)
def test_ci_runs_the_quality_gates(repo_root: Path, command: str) -> None:
    assert re.search(command, ci_commands(repo_root))


def test_ci_runs_every_test_file_once(repo_root: Path) -> None:
    """The tests are split over jobs. A new file must not fall between them."""
    path = repo_root / ".github" / "workflows" / "ci.yml"
    jobs = YAML(typ="safe").load(path.read_text(encoding="utf-8"))["jobs"]
    files = {p.relative_to(repo_root).as_posix() for p in (repo_root / "tests").rglob("test_*.py")}
    seen: list[str] = []
    for part in jobs["tests"]["strategy"]["matrix"]["part"]:
        options = [word for word in part.split() if word.startswith("--")]
        folders = [word for word in part.split() if not word.startswith("--")] or ["tests"]
        ignored = [word.removeprefix("--ignore=") for word in options if "--ignore=" in word]
        globs = [word.removeprefix("--ignore-glob=") for word in options if "-glob=" in word]
        seen += [
            file
            for file in files
            if any(file == folder or file.startswith(f"{folder}/") for folder in folders)
            and not any(file == path or file.startswith(f"{path}/") for path in ignored)
            and not any(fnmatch(file, glob) for glob in globs)
        ]
    # The job with SQL Server names its files (SPEC 22.1).
    for step in jobs["legacy-live"]["steps"]:
        words = str(step.get("run", "")).split()
        if words[:3] == ["uv", "run", "pytest"]:
            seen += [word for word in words[3:] if word in files]
    assert sorted(seen) == sorted(files)
    # The ruleset of `main` requires `checks`, so it has to wait for all the others.
    assert sorted(jobs["checks"]["needs"]) == sorted(jobs.keys() - {"checks"})


def test_pre_commit_scans_for_secrets(repo_root: Path) -> None:
    config = YAML(typ="safe").load(repo_root / ".pre-commit-config.yaml")
    hooks = [hook["id"] for repo in config["repos"] for hook in repo["hooks"]]
    assert "detect-secrets" in hooks
