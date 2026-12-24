"""`packs/core` (SPEC 15.4). Solved when: PCK rules pass on `packs/core`.

Besides the rules, every example of every check of every pack (`packs/*/checks/*.yaml` of the
repository and of the example project) runs on DuckDB, the reference engine, and returns the number
of violations it declares: the canonical SQL is rendered as a binding would render it.

Core is 1.3.0 since `industry-packs`, which names the currency of its money metrics (Q-051). It was
1.2.0 since `modeling-patterns`, with the reference contracts of the calendar and its holidays.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from harness.core.layout import kind_of
from harness.core.loading import parse_yaml
from harness.core.sql.render import render_sql

type RunTool = Callable[..., subprocess.CompletedProcess[str]]

CORE = "packs/core"
CHECKS = ["date_continuity", "expected_currency", "expected_timezone", "non_negative"]
PROFILES = ["counts", "default", "financial_amounts"]
# Since 1.1.0 (`semantic-layer`) core also ships metrics, their fixtures and a reference entity.
KINDS = {
    "pack",
    "glossary",
    "pack_check",
    "parity_profile",
    "metric",
    "metric_fixture",
    "reference_contract",
}
VERSION = "1.3.0"
REFERENCE_CONTRACTS = ["calendar", "holidays", "transactions"]


def load(path: Path) -> Any:
    return parse_yaml(path.read_text(encoding="utf-8")).data


@pytest.fixture(scope="module")
def core(repo_root: Path) -> Path:
    return repo_root / CORE


# --- Solved when: PCK rules pass on packs/core ----------------------------------------------------


def test_pck_rules_pass_on_packs_core(run_tool: RunTool, repo_root: Path, core: Path) -> None:
    result = run_tool("harness", "lint", CORE, "--json", cwd=repo_root, env={"AGENT_CMD": ""})
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["findings"] == []
    assert payload["not_checked"] == []
    files = [
        p.relative_to(repo_root).as_posix()
        for p in core.rglob("*.yaml")
        if not p.name.startswith(".")
    ]
    provides = load(core / "pack.yaml")["provides"]
    fixtures = list((core / "metrics" / "fixtures").glob("*/*.yaml"))
    assert sorted(str(kind_of(f)) for f in files) == sorted(
        ["pack", "glossary"]
        + ["pack_check"] * len(CHECKS)
        + ["parity_profile"] * len(PROFILES)
        + ["metric"] * len(provides["metrics"])
        + ["metric_fixture"] * len(fixtures)
        + ["reference_contract"] * len(provides["reference_contracts"])
    )
    assert {str(kind_of(f)) for f in files} == KINDS
    assert payload["checked"] == len(files)


def test_core_is_stable_1_3_0_and_provides_its_content(core: Path) -> None:
    pack = load(core / "pack.yaml")
    assert pack["version"] == VERSION
    assert pack["status"] == "stable"
    assert pack["depends_on"] == []
    provides = pack["provides"]
    assert provides["checks"] == CHECKS
    assert provides["parity_profiles"] == PROFILES
    assert provides["reference_contracts"] == REFERENCE_CONTRACTS
    terms = load(core / "glossary" / "terms.yaml")["terms"]
    assert provides["glossary_terms"] == len(terms) > 0


def test_files_match_what_core_provides(core: Path) -> None:
    assert sorted(p.stem for p in (core / "checks").glob("*.yaml")) == CHECKS
    assert sorted(p.stem for p in (core / "parity-profiles").glob("*.yaml")) == PROFILES
    provides = load(core / "pack.yaml")["provides"]
    assert sorted(p.stem for p in (core / "metrics").glob("*.yaml")) == sorted(provides["metrics"])
    contracts = (core / "reference-contracts").glob("*.odcs.yaml")
    assert sorted(p.name.removesuffix(".odcs.yaml") for p in contracts) == sorted(
        provides["reference_contracts"]
    )


def test_glossary_has_both_languages_and_known_relations(core: Path) -> None:
    terms = load(core / "glossary" / "terms.yaml")["terms"]
    ids = [term["id"] for term in terms]
    assert len(ids) == len(set(ids))
    for term in terms:
        for key in ("term_en", "term_vi", "definition_en", "definition_vi"):
            assert str(term[key]).strip(), (term["id"], key)
        assert set(term.get("related") or []) <= set(ids), term["id"]


def test_root_pins_core_1(repo_root: Path) -> None:
    pins = {item["name"]: item["version"] for item in load(repo_root / "harness.yaml")["packs"]}
    assert pins["core"] == "^1.0"


def test_packs_list_shows_core_stable_and_locked(run_tool: RunTool, repo_root: Path) -> None:
    result = run_tool("harness", "packs", "list", "--json", cwd=repo_root)
    assert result.returncode == 0, result.stdout + result.stderr
    rows = {row["name"]: row for row in json.loads(result.stdout)["packs"]}
    core = rows["core"]
    assert (core["version"], core["status"], core["pinned"]) == (VERSION, "stable", "^1.0")
    assert core["locked"] is True
    assert core["provides"]["checks"] == len(CHECKS)
    assert core["provides"]["parity_profiles"] == len(PROFILES)


# --- the checks of every pack run on DuckDB -------------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = "tests/fixtures/examples"
# Projects whose pack checks run: the repository and the example project. Each check renders with
# the DuckDB platform and the business timezone of its own project.
PROJECTS = ("", EXAMPLES)


def physical(typemap: dict[str, Any], logical: str) -> str:
    """Return the DuckDB type of a logical type, from `platforms/duckdb/typemap.yaml`."""
    rule = typemap["types"][logical]
    return str(rule["render"]).format(**(rule.get("default") or {}))


def project_of(check_path: Path) -> Path:
    """The project folder of a check file: the folder that holds `packs/`."""
    return check_path.parents[3]


def run_example(project: Path, check: dict[str, Any], example: dict[str, Any]) -> int:
    """Return the number of rows the check returns for one example."""
    import duckdb

    from harness.core.artifacts.platform import Typemap

    typemap_data = load(project / "platforms/duckdb/typemap.yaml")
    overrides = load(project / "platforms/duckdb/functions.yaml")["functions"]
    zone = load(project / "harness.yaml")["business"]["timezone"]
    declared: dict[str, dict[str, str]] = check["inputs"]
    assert set(example["inputs"]) <= set(declared), "example uses an undeclared alias"
    connection = duckdb.connect()
    relations = {}
    try:
        for alias, columns in declared.items():
            table = f"example_{alias}"
            relations[alias] = table
            names = list(columns)
            body = ", ".join(f'"{n}" {physical(typemap_data, columns[n])}' for n in names)
            connection.execute(f"create table {table} ({body})")
            casts = ", ".join(f"cast(? as {physical(typemap_data, columns[n])})" for n in names)
            for row in example["inputs"].get(alias, []):
                assert set(row) <= set(names), f"row has undeclared columns: {row}"
                insert = f"insert into {table} values ({casts})"  # noqa: S608 - synthetic names
                connection.execute(insert, [row.get(n) for n in names])
        params = check.get("params") or {}
        values = {name: spec.get("default") for name, spec in params.items()}
        values.update(example.get("params") or {})
        assert set(values) == set(params), "example overrides an undeclared parameter"
        sql = render_sql(
            check["sql"],
            "duckdb",
            relations=relations,
            business_timezone=zone,
            overrides=overrides,
            typemap=Typemap.model_validate(typemap_data),
            parameters={name: (params[name]["type"], values[name]) for name in params},
        )
        rows = connection.execute(sql).fetchall()
    finally:
        connection.close()
    return len(rows)


def check_files(root: Path) -> list[str]:
    """Every `packs/*/checks/*.yaml` of the repository and of the example project, sorted."""
    found: list[str] = []
    for project in PROJECTS:
        folder = root / project if project else root
        found.extend(
            path.relative_to(root).as_posix()
            for path in folder.glob("packs/*/checks/*.yaml")
            if not path.name.startswith(".")
        )
    return sorted(found)


def examples_of(root: Path) -> list[tuple[str, int]]:
    """(check file, example index) for every example of every check; index 0 when it has none."""
    found: list[tuple[str, int]] = []
    for path in check_files(root):
        examples = load(root / path).get("examples") or []
        found.extend((path, index) for index in range(max(len(examples), 1)))
    return found


def test_runner_finds_the_checks_of_core_and_of_the_example_project() -> None:
    files = check_files(ROOT)
    assert {f"{CORE}/checks/{name}.yaml" for name in CHECKS} <= set(files)
    # `industry-packs`: the checks of the root retail pack run here as well.
    assert "packs/retail-ecommerce/checks/order_lines_sum_equals_order_total.yaml" in files
    example = f"{EXAMPLES}/packs/retail-ecommerce/checks/order_lines_sum_equals_order_total.yaml"
    assert example in files
    indexes = [index for path, index in examples_of(ROOT) if path == example]
    assert indexes == [0, 1, 2]
    counts = [item["violations"] for item in load(ROOT / example)["examples"]]
    assert counts == [0, 2, 1]


@pytest.mark.parametrize(("path", "index"), examples_of(ROOT))
def test_check_example_returns_its_declared_violations(
    repo_root: Path, path: str, index: int
) -> None:
    check = load(repo_root / path)
    examples = check.get("examples") or []
    assert len(examples) > index, f"{path} has no example {index}"
    example = examples[index]
    count = run_example(project_of(repo_root / path), check, example)
    assert count == example["violations"], example["description"]


@pytest.mark.parametrize("path", check_files(ROOT))
def test_check_has_a_passing_and_a_failing_example(repo_root: Path, path: str) -> None:
    counts = [example["violations"] for example in load(repo_root / path).get("examples") or []]
    assert 0 in counts
    assert any(count > 0 for count in counts)


def test_a_wrong_check_is_caught_by_its_examples(repo_root: Path) -> None:
    """The runner is not trivially green: a plausible wrong SQL misses a declared violation."""
    check = load(repo_root / CORE / "checks" / "expected_currency.yaml")
    wrong = dict(check, sql="select currency_code from checked where currency_code <> :currency\n")
    results = [
        run_example(repo_root, wrong, example) == example["violations"]
        for example in check["examples"]
    ]
    assert not all(results), "dropping the null case must break an example"


def test_a_wrong_example_check_is_caught_by_its_examples(repo_root: Path) -> None:
    """The same for a check of the example project: an inner join drops the orders without lines."""
    path = (
        repo_root
        / EXAMPLES
        / "packs/retail-ecommerce/checks/order_lines_sum_equals_order_total.yaml"
    )
    check = load(path)
    sql = str(check["sql"]).replace("left join", "join")
    assert sql != check["sql"]
    wrong = dict(check, sql=sql)
    results = [
        run_example(project_of(path), wrong, example) == example["violations"]
        for example in check["examples"]
    ]
    assert not all(results), "dropping the orders without lines must break an example"
