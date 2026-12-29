"""Helpers of the verify suite (`verify-pipeline`, SPEC 11 and 5.10).

A workspace is a copy of this repository (the artifacts, not `src/` or `tests/`) with the demo
estate loaded, landing ingested into `dev_` and the RET-001 mart built into `dev_`, committed to a
Git repository of its own. `harness verify` must leave all of that alone and work in its sandbox.

Relations are read straight from `.local/target.duckdb`, so nothing here trusts what verify says
about itself. Every quality rule that a test adds lives in one constant here, so a change of the
ODCS shape after the docs research is made in one place.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import jsonschema
import pytest
from estate_project import FOLDERS, Done, Project, create, demo_api
from estate_support import ROOT

from harness.core.artifacts.evidence import Evidence

MIGRATION = "RET-001"
FOLDER = "migrations/RET-001-monthly-net-revenue-by-region"
EVIDENCE = f"{FOLDER}/evidence/summary.json"
MART_CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
MART_SQL_NAME = "mart_monthly_net_revenue.sql"
MART = "tr.mart.retail.monthly_net_revenue"
SALES = "ing.salesdb.sales_order"
TARGET = ".local/target.duckdb"

SANDBOX = "sbx_ret_001_"  # `sbx_{id_lower}` of harness.yaml, then `_`
# The preferred ingestion binding lands without its name; every other one carries it.
LANDING = f"{SANDBOX}landing_salesdb.sales_order"
DLT_LANDING = f"{SANDBOX}dlt_landing_salesdb.sales_order"
DEV_LANDING = "dev_landing_salesdb.sales_order"
DEV_MART = "dev_marts.mart_monthly_net_revenue"
LANDING_COLUMNS = (
    "order_id",
    "order_date",
    "region_code",
    "customer_id",
    "amount_vnd",
    "status",
    "modified_at",
    "is_deleted",
)
TRANSFORM_BINDINGS = ("plain_sql", "dbt")
INGESTION_BINDINGS = ("sql_copy", "dlt")


def mart_in(binding: str) -> str:
    """Where verify builds the RET-001 mart with one transform binding."""
    return f"{SANDBOX}{binding}_marts.mart_monthly_net_revenue"


def staging_in(binding: str) -> str:
    """Where verify builds the RET-001 staging relation with one transform binding."""
    return f"{SANDBOX}{binding}_staging.stg_salesdb__sales_order"


CANONICAL = (
    "V1",
    "V2",
    "V3",
    "V4",
    "V5",
    "V5b",
    "V6",
    "V7",
    "V8",
    "V9",
    "V10",
    "V11",
    "V12",
    "V13",
    "V14",
)
SELECTED = CANONICAL[: CANONICAL.index("V7") + 1]  # what `--steps V1-V7` runs
LATER = CANONICAL[len(SELECTED) :]
# Since `agent-runtime` every step runs (test_verify_v10_v12.py): none waits for another problem.
AGENT_STEPS = ("V10", "V11", "V12")
# Since `industry-packs` both measures of the root mart name a metric of the retail pack, so V8 runs
# and passes there; before that it was skipped with a note.
METRIC_REFS = ("retail-ecommerce/net_revenue@1", "retail-ecommerce/orders_count@1")
# The parity cases of the RET-001 manifest (SPEC 5.8), and where V9 writes its reports.
PARITY_CASES = ("h1_2026", "feb_boundary")
# The oracle mode of the manifest, then the workbook snapshot that each case is also compared
# with when `legacy.oracle.workbook_snapshot` is set (SPEC 6.6, Q-087).
PARITY_MODES = ("emulated", "workbook_snapshot")
EVIDENCE_DIR = f"{FOLDER}/evidence"
MANIFEST = f"{FOLDER}/migration.yaml"

# A pack check written as an ODCS `custom` quality rule (owner decision 2 of the plan, Q-056).
# The shape of `implementation` follows the docs research: an object is valid in ODCS 3.2.0.
PACK_CHECK: dict[str, Any] = {
    "id": "mart_rev_non_negative",
    "type": "custom",
    "engine": "harness",
    "implementation": {"check": "core/non_negative", "columns": {"value": "net_revenue"}},
    "severity": "error",
}
# A `sql` rule that fails on any mart with rows.
FAILING_SQL_RULE: dict[str, Any] = {
    "id": "mart_rev_sql_probe",
    "type": "sql",
    "query": "select count(*) from ${table}",
    "mustBe": 0,
    "severity": "error",
}
# A `library` rule that fails, but only as a warning.
WARNING_RULE: dict[str, Any] = {
    "id": "mart_rev_warn_probe",
    "type": "library",
    "metric": "rowCount",
    "mustBeGreaterThan": 1000000,
    "severity": "warning",
}

# Settings of this machine that must not reach a run.
PRIVATE = ("DLT", "RUNTIME__", "DESTINATION__", "SOURCES__", "HARNESS_", "CLAUDE", "GIT_")
SKIPPED_PARTS = {"src", "tests", ".github", ".claude", ".git"}
WRONG_TRANSFORMS = "tests/golden/wrong_transforms/"  # LGC-003 reads them in V1
TIMEOUT = 600  # one verify runs dlt and dbt; several run side by side


# --- workspace ----------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    """Run Git without the settings of this machine."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    env |= {"GIT_AUTHOR_DATE": "2026-12-22T00:00:00+00:00"}
    env |= {"GIT_COMMITTER_DATE": "2026-12-22T00:00:00+00:00"}
    options = ("commit.gpgsign=false", "user.name=Test", "user.email=test@example.com")
    config = [part for option in options for part in ("-c", option)]
    done = subprocess.run(
        ["git", *config, *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout


WAIVERS = "standards/waivers.yaml"


def copy_the_rest(target: Path) -> None:
    """Copy every file of the repository that `create` leaves out: migrations, packs.lock, ..."""
    listed = git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for name in sorted(set(listed.split("\0")) - {""}):
        parts = Path(name).parts
        rule_input = name.startswith(WRONG_TRANSFORMS)
        if parts[0] in FOLDERS or "__pycache__" in parts:
            continue
        if parts[0] in SKIPPED_PARTS and not rule_input:
            continue
        if parts[0] == "migrations" and "evidence" in parts:
            continue  # what a verify at the root left there is no part of the repository
        source = ROOT / name
        if not source.is_file():
            continue  # deleted in the working tree
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target / name)
    # `create` dropped the waivers of migrations, which are here now.
    shutil.copy2(ROOT / WAIVERS, target / WAIVERS)


def setup(target: Path, *, drafts: bool = True) -> Project:
    """A repository copy as `harness demo setup` leaves it, with `dev_` landing and mart built."""
    project = create(target)
    copy_the_rest(target)
    if drafts:
        as_drafts(target)
    else:
        before_g3(target)
    assert (target / FOLDER / "migration.yaml").is_file()
    assert (target / "packs.lock").is_file()
    harness(project, "ingest", "run", SALES).ok()
    harness(project, "transform", "build", MART).ok()
    git(target, "init", "-q", "-b", "main", "--template=")
    git(target, "add", "-A")
    git(target, "commit", "-q", "-m", "workspace")
    return project


def before_g3(target: Path) -> None:
    """Take every migration that is past G3 back to `implemented`.

    G3 approves the evidence files, and a copy has none: a new verify writes them.
    """
    for path in sorted((target / "migrations").glob("*/migration.yaml")):
        (path.parent / "signoffs" / "G3.yaml").unlink(missing_ok=True)

        def change(data: Any) -> None:
            entered = [entry["to"] for entry in data["history"]]
            if "verified" in entered:
                del data["history"][entered.index("verified") :]
                data["status"] = data["history"][-1]["to"]

        Project(target).edit(path.relative_to(target).as_posix(), change)


def as_drafts(target: Path, *, figures: bool = False) -> None:
    """Take every migration of a copy back to `inventoried`, without sign-offs and, unless
    `figures` is set, without the recons that compare control figures.

    Once the owner signed, the oracle of a migration may not change, and a figure counts only with
    a signed commit, which a copy does not have. The tests on such a copy change contracts and
    marts and expect the finding of that change alone. `tests/parity/test_signoff_rehearsal.py`
    proves the gates and L4, and `tests/parity/test_verify_root*.py` the root as it is.
    """
    for path in sorted((target / "migrations").glob("*/migration.yaml")):
        shutil.rmtree(path.parent / "signoffs", ignore_errors=True)

        def change(data: Any) -> None:
            del data["history"][1:]
            data["status"] = data["history"][0]["to"]
            if data.get("reconciliations") and not figures:
                kept = [name for name in data["reconciliations"] if not name.startswith("rec.l4.")]
                data["reconciliations"][:] = kept

        Project(target).edit(path.relative_to(target).as_posix(), change)


def workspace(
    factory: pytest.TempPathFactory, name: str, *, drafts: bool = True, api: bool = False
) -> Iterator[Project]:
    """A loaded project for one module; its folder, copies included, goes when the module ends.

    Without `drafts`, the migrations keep the states and the sign-off records of the repository,
    up to `implemented`.
    With `api`, the web analytics API of the demo runs on a free port, for the copies as well.
    """
    folder = factory.mktemp(name)
    try:
        project = setup(folder / "pristine", drafts=drafts)
        with demo_api(project) if api else nullcontext():
            yield project
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def copy(project: Project, name: str) -> Project:
    """A copy next to the pristine project."""
    return project.copy(project.root.with_name(name))


# --- running ------------------------------------------------------------------------------------


def harness(
    project: Project, *args: str, env: Mapping[str, str] | None = None, json_output: bool = True
) -> Done:
    """Run `harness` as a process of its own, like `Project.run`, with a longer timeout."""
    project.home.mkdir(exist_ok=True)
    full = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE) and "_URL" not in k}
    full.pop("WEB_ANALYTICS_TOKEN", None)
    full |= {"HOME": str(project.home), "COLUMNS": "240", "NO_COLOR": "1"}
    full |= {"NO_PROXY": "127.0.0.1,localhost"}
    full |= {"WEB_ANALYTICS_TOKEN": project.token} if project.token else {}
    command = [str(Path(sys.executable).parent / "harness"), *args, "--root", str(project.root)]
    done = subprocess.run(
        [*command, *(["--json"] if json_output else [])],
        cwd=project.root,
        env=full | dict(env or {}),
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        check=False,
    )
    return Done(done.returncode, done.stdout, done.stderr)


def verify(
    project: Project, *args: str, env: Mapping[str, str] | None = None, migration: str = MIGRATION
) -> Done:
    """Run `harness verify <migration> ... --json`."""
    return harness(project, "verify", migration, *args, env=env)


# --- the evidence document ----------------------------------------------------------------------


def steps(data: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Steps of an evidence document by id."""
    return {step["id"]: step for step in data["steps"]}


def findings(data: Mapping[str, Any], step: str, rule: str | None = None) -> list[dict[str, Any]]:
    """Findings of one step, of one rule when given."""
    found: list[dict[str, Any]] = steps(data)[step]["findings"]
    return [item for item in found if rule is None or item["rule"] == rule]


def folder_of(root: Path, migration: str) -> str:
    """`migrations/<ID>-<name>` of a migration."""
    found = [path.name for path in sorted((root / "migrations").glob(f"{migration}-*"))]
    assert len(found) == 1, f"{migration}: {found}"
    return f"migrations/{found[0]}"


def evidence(project: Project, done: Done, migration: str = MIGRATION) -> dict[str, Any]:
    """The document of a finished verify, checked for what every run must hold.

    - the exit code says the status: 0 pass, 1 fail;
    - `--json` printed exactly what `summary.json` holds;
    - it validates against the pydantic model and the generated JSON Schema;
    - every step is there once, in canonical order, and a skipped step says why;
    - the run fails when a step fails, and a failed step has an error finding.
    """
    assert "Traceback" not in done.text, done.text
    assert done.code in (0, 1), f"exit {done.code}: {done.text}"
    data = done.data
    path = project.root / folder_of(project.root, migration) / "evidence" / "summary.json"
    assert path.is_file(), f"{path} was not written: {done.text}"
    assert json.loads(path.read_text(encoding="utf-8")) == data, "--json differs from the file"
    Evidence.model_validate(data)
    jsonschema.validate(data, schema())
    assert data["migration"] == migration
    assert [step["id"] for step in data["steps"]] == list(CANONICAL)
    for step in data["steps"]:
        if step["status"] == "skipped":
            assert step.get("note"), f"{step['id']} is skipped without a note"
        if step["status"] == "fail":
            assert [f for f in step["findings"] if f["severity"] == "error"], step
        for finding in step["findings"]:
            assert set(finding) >= {"rule", "severity", "message", "hint", "location"}
            assert finding["message"]
    failed = [step["id"] for step in data["steps"] if step["status"] == "fail"]
    assert data["status"] == ("fail" if failed else "pass"), failed
    assert done.code == (1 if failed else 0), done.text
    return data


def schema() -> dict[str, Any]:
    """The generated JSON Schema of the evidence document."""
    path = ROOT / "src/harness/core/schemas/evidence.schema.json"
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return found


def assert_v8_passed(
    root: Path, data: Mapping[str, Any], refs: Iterable[str] = METRIC_REFS
) -> None:
    """V8 ran and passed: no finding, both semantic bindings, and every metric compared.

    V8 lists each fixture that it could not compare in its note. A metric whose fixtures are all in
    there would pass whatever the mart gives.
    """
    v8 = steps(data)["V8"]
    assert v8["status"] == "pass", v8
    assert v8["findings"] == [], v8
    note = v8.get("note") or ""
    for binding in ("sql_views", "metricflow"):
        assert binding in note, v8
    for ref in refs:
        pack, _, name = ref.partition("@")[0].partition("/")
        folder = root / "packs" / pack / "metrics" / "fixtures" / name
        cases = [path.stem for path in sorted(folder.glob("*.yaml"))]
        compared = [case for case in cases if f"{ref} {case}:" not in note]
        assert compared, f"V8 compared no fixture of {ref}: {note}"


def assert_v10_to_v12_passed(data: Mapping[str, Any]) -> None:
    """V10 to V12 ran and found nothing. A step that waits for another problem does not count."""
    for name in AGENT_STEPS:
        step = steps(data)[name]
        assert (step["status"], step["findings"]) == ("pass", []), step
        assert "Comes with the problem" not in (step.get("note") or ""), step


def statuses(data: Mapping[str, Any]) -> dict[str, str]:
    """Status of every step by id."""
    return {step["id"]: step["status"] for step in data["steps"]}


def parity_cases(data: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """`parity.cases[]` of an evidence document by name and oracle mode."""
    return {(case["name"], case["oracle_mode"]): case for case in data["parity"]["cases"]}


def assert_parity_green(project: Project, data: Mapping[str, Any]) -> None:
    """V9 passed: every case compared with the oracle and with the workbook snapshot (SPEC 6.6),
    every key matched, reports written."""
    v9 = steps(data)["V9"]
    assert v9["status"] == "pass", v9
    assert [f for f in v9["findings"] if f["severity"] == "error"] == [], v9
    assert [f for f in v9["findings"] if f["severity"] == "warning"] == [], v9
    cases = parity_cases(data)
    assert set(cases) == {(name, mode) for name in PARITY_CASES for mode in PARITY_MODES}, sorted(
        cases
    )
    artifacts = v9.get("artifacts") or []
    for (name, mode), case in cases.items():
        assert case["legacy_rows"] > 0, case
        assert case["legacy_rows"] == case["target_rows"] == case["matched"], case
        zero = ("missing_in_target", "missing_in_legacy", "measure_failures", "accepted_applied")
        assert {key: case[key] for key in zero} == dict.fromkeys(zero, 0), case
        file = diff_file(name, mode)
        assert (project.root / EVIDENCE_DIR / "diffs" / file).is_file(), file
        assert any(item.endswith(f"diffs/{file}") for item in artifacts), artifacts
    assert (project.root / EVIDENCE_DIR / "parity.md").is_file()
    assert any(item.endswith("parity.md") for item in artifacts), artifacts


def diff_file(case: str, mode: str) -> str:
    """`diffs/<case>.csv` for the oracle of the manifest, `<case>.<mode>.csv` for the snapshot."""
    return f"{case}.csv" if mode == PARITY_MODES[0] else f"{case}.{mode}.csv"


# --- the target file ----------------------------------------------------------------------------


def schemas(project: Project) -> set[str]:
    """Every schema of the target."""
    path = project.root / TARGET
    if not path.exists():
        return set()
    with duckdb.connect(str(path), read_only=True) as connection:
        found = connection.execute("select schema_name from information_schema.schemata").fetchall()
    return {str(row[0]) for row in found}


def tables(project: Project, prefix: str) -> list[str]:
    """`schema.table` of every relation whose schema starts with a prefix, sorted."""
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        found = connection.execute(
            "select table_schema, table_name from information_schema.tables"
            " where starts_with(table_schema, ?) order by 1, 2",
            [prefix],
        ).fetchall()
    return [f"{schema}.{table}" for schema, table in found]


def row_hashes(project: Project, name: str, names: Sequence[str] | None = None) -> list[str] | None:
    """One hash per row over all values (or some columns), sorted; None without the relation.

    Decimals compare by value, so `1.50` and `1.5` are the same.
    """
    schema, _, table = name.partition(".")
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        known = connection.execute(
            "select count(*) from information_schema.tables"
            " where table_schema = ? and table_name = ?",
            [schema, table],
        ).fetchone()
        if not known or not known[0]:
            return None
        picked = ", ".join(f'"{column}"' for column in names) if names else "*"
        rows = connection.execute(
            f'select {picked} from "{schema}"."{table}"'  # noqa: S608
        ).fetchall()
    return sorted(row_hash(row) for row in rows)


def row_hash(row: Sequence[Any]) -> str:
    """Hash of the values of one row."""

    def plain(value: Any) -> str:
        if isinstance(value, Decimal):
            return format(value.normalize(), "f") if value else "0"
        return repr(value)

    return hashlib.sha256(json.dumps([plain(value) for value in row]).encode()).hexdigest()


def columns(project: Project, name: str) -> list[str]:
    """Column names of a relation in order."""
    schema, _, table = name.partition(".")
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        found = connection.execute(
            "select column_name from information_schema.columns"
            " where table_schema = ? and table_name = ? order by ordinal_position",
            [schema, table],
        ).fetchall()
    return [str(row[0]) for row in found]


def dev_state(project: Project) -> dict[str, list[str] | None]:
    """Row hashes of every relation of the `dev_` schemas."""
    return {name: row_hashes(project, name) for name in tables(project, "dev_")}


def execute(project: Project, *statements: str) -> None:
    """Run statements on the target file."""
    with duckdb.connect(str(project.root / TARGET)) as connection:
        for statement in statements:
            connection.execute(statement)


# --- changes of the neutral files ---------------------------------------------------------------


def replace_in(project: Project, file: str, old: str, new: str) -> None:
    """Replace a text that occurs exactly once."""
    path = project.root / file
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {file}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def mart_object(data: Any) -> Any:
    """The only schema object of the mart contract."""
    (found,) = data["schema"]
    return found


def mart_property(data: Any, name: str) -> Any:
    """One property of the mart contract."""
    return next(item for item in mart_object(data)["properties"] if item["name"] == name)


def add_rule(project: Project, rule: Mapping[str, Any], prop: str | None = None) -> None:
    """Add a quality rule to the mart object, or to one property; replace one of the same id."""

    def change(data: Any) -> None:
        owner = mart_object(data) if prop is None else mart_property(data, prop)
        rules = owner.setdefault("quality", [])
        kept = [item for item in rules if item.get("id") != rule["id"]]
        rules.clear()
        rules.extend([*kept, dict(rule)])

    project.edit(MART_CONTRACT, change)


def edit_contract(project: Project, change: Callable[[Any], None]) -> None:
    """Change the mart contract."""
    project.edit(MART_CONTRACT, change)
