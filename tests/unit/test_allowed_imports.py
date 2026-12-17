"""Core and interfaces import only the packages listed in SPEC 4.2.

import-linter knows a list of forbidden tools. This test is the other half: anything that is
not explicitly allowed fails, including a tool nobody thought of.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# jinja2 is left out on purpose: SPEC 4.2 allows it for renderers only, and those live in bindings.
ALLOWED = ("pydantic", "ruamel.yaml", "jsonschema", "typer", "rich")
SQL_ONLY = "sqlglot"  # allowed behind harness.core.sql only
FORBIDDEN_INTERNAL = ("harness.agent", "harness.bindings", "harness.cli", "harness.extractors")


def within(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


def resolve(node: ast.ImportFrom, importer: str) -> str:
    """Return the absolute module of a `from` import written in the module `importer`."""
    if not node.level:
        return node.module or ""
    base = importer.split(".")[: -node.level]
    return ".".join([*base, node.module] if node.module else base)


def imported_modules(tree: ast.AST, importer: str) -> Iterator[str]:
    """Yield absolute names of imports, at any depth, including import_module("literal")."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = resolve(node, importer)
            # `from ruamel import yaml` and `from harness import bindings` name a submodule.
            if module in {"ruamel", "harness"}:
                yield from (f"{module}.{alias.name}" for alias in node.names)
            else:
                yield module
        elif isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            target = node.args[0]
            if (
                name in {"import_module", "__import__"}
                and isinstance(target, ast.Constant)
                and isinstance(target.value, str)
            ):
                yield target.value


def is_allowed(module: str, importer: str) -> bool:
    top = module.partition(".")[0]
    if top == "harness":
        return not any(within(module, package) for package in FORBIDDEN_INTERNAL)
    if top in sys.stdlib_module_names:
        return True
    if within(module, SQL_ONLY):
        return within(importer, "harness.core.sql")
    return any(within(module, package) for package in ALLOWED)


def violations(source: str, importer: str) -> list[str]:
    found = imported_modules(ast.parse(source), importer)
    return sorted({module for module in found if not is_allowed(module, importer)})


def module_name(path: Path, src: Path) -> str:
    parts = path.relative_to(src).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


@pytest.mark.parametrize("package", ["core", "interfaces"])
def test_package_imports_only_allowed_third_party_modules(repo_root: Path, package: str) -> None:
    src = repo_root / "src"
    files = sorted((src / "harness" / package).rglob("*.py"))
    assert files, f"no source files found for harness.{package}"
    broken = {
        module_name(path, src): found
        for path in files
        if (found := violations(path.read_text(encoding="utf-8"), module_name(path, src)))
    }
    assert broken == {}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import duckdb", ["duckdb"]),
        ("import duckdb as d", ["duckdb"]),
        ("from dbt.cli.main import dbtRunner", ["dbt.cli.main"]),
        ("import requests", ["requests"]),  # no tool, but not on the list either
        ("def f():\n    import dlt", ["dlt"]),  # hidden inside a function
        ("try:\n    import sqlmesh\nexcept ImportError:\n    pass", ["sqlmesh"]),
        ("import importlib\nimportlib.import_module('duckdb')", ["duckdb"]),
        ("__import__('duckdb')", ["duckdb"]),
        ("from ruamel import other", ["ruamel.other"]),
        ("import pydantic_settings", ["pydantic_settings"]),  # a prefix is not a package
        ("import sqlglot", ["sqlglot"]),
        ("import harness.bindings.transform.dbt", ["harness.bindings.transform.dbt"]),
        ("from harness import bindings", ["harness.bindings"]),
        ("from harness.cli import app", ["harness.cli"]),
        ("from ..cli import app", ["harness.cli"]),  # relative to harness.core.config
        ("from .. import agent", ["harness.agent"]),
        ("import mcp", ["mcp"]),
        ("import jinja2", ["jinja2"]),
    ],
)
def test_checker_reports_a_forbidden_import(source: str, expected: list[str]) -> None:
    assert violations(source, "harness.core.config") == expected


@pytest.mark.parametrize(
    "source",
    [
        "import json, pathlib",
        "from ruamel.yaml import YAML",
        "from ruamel import yaml",
        "import pydantic\nfrom rich.table import Table",
        "from harness.interfaces import BindingInfo",
        "from . import registry",
    ],
)
def test_checker_accepts_an_allowed_import(source: str) -> None:
    assert violations(source, "harness.core.config") == []


@pytest.mark.parametrize(
    ("importer", "allowed"),
    [
        ("harness.core.sql", True),
        ("harness.core.sql.parser", True),
        ("harness.core.sqlish", False),
        ("harness.interfaces", False),
    ],
)
def test_checker_allows_sqlglot_only_behind_core_sql(importer: str, allowed: bool) -> None:
    assert (violations("import sqlglot.expressions", importer) == []) is allowed
