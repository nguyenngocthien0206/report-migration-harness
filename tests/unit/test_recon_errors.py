"""A recon that cannot run: the others still run, and no message shows data (SPEC 23.2, 25.5)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "recon"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from breaks_support import (  # noqa: E402
    GROSS,
    RECON,
    RECON_FILE,
    january,
    records,
    spec_with,
    staging,
    tiny_project,
    write,
)
from estate_project import Project as Folder  # noqa: E402
from recon_support import (  # noqa: E402
    BY_HAND,
    L0_SALES,
    L1,
    L2,
    L4,
    RESULTS,
    execute,
    ids,
    with_migration,
)
from signoff_support import Run, harness  # noqa: E402

from harness.core.config import load_config  # noqa: E402
from harness.core.oracle import find_migration  # noqa: E402
from harness.core.project import Project  # noqa: E402
from harness.core.recon.relations import Schemas  # noqa: E402
from harness.core.verify.recon import recon_step  # noqa: E402

BAD = "rec.l2.retail.aaa_bad"  # it sorts before the good ones, so it runs first
BAD_FILE = "reconciliations/retail/bad.recon.yaml"
BAD_COLUMN = GROSS.replace("gross_amount", "no_such_column")
BAD_CAST = GROSS.replace("sum(gross_amount)", "sum(cast(order_status as integer))")
SECRET = "SECRET-0815"  # noqa: S105 - synthetic data of a test
MANIFEST = "migrations/RET-001-monthly-net-revenue/migration.yaml"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tiny_project(tmp_path_factory.mktemp("errors") / "base")


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


def ran_with_errors(root: Path, args: tuple[str, ...], failed: set[str]) -> dict[str, Any]:
    """Run some recons of which some cannot run. The exit code is the worst single one."""
    any_code = run_any(root, *args)
    data: dict[str, Any] = any_code.data
    assert {item["id"] for item in data["errors"]} == failed
    assert all(set(item) == {"id", "message"} and item["message"] for item in data["errors"])
    assert data["status"] != "ok"
    assert not failed & set(ids(data))
    codes = [run_any(root, "--id", name).code for name in [*ids(data), *sorted(failed)]]
    assert any_code.code == max(codes), codes
    return data


def run_any(root: Path, *args: str) -> Run:
    """Run `recon run`, whatever its exit code is."""
    for code in (0, 1, 2, 3):
        try:
            return harness(root, "recon", "run", *args, code=code)
        except AssertionError as error:
            if f" gave {code}, " in str(error) or " raised " in str(error):
                raise
            last = error
    raise last


# --- the others still run -------------------------------------------------------------------------


def test_one_bad_recon_does_not_stop_the_others(root: Path) -> None:
    january(root, 0)
    write(root, BAD_FILE, spec_with((GROSS, BAD_COLUMN), name=BAD))
    execute(
        Folder(root),
        "update dev_marts.mart_monthly_net_revenue set net_revenue = 310"
        " where report_month = '2026-01'",
    )
    run = harness(root, "recon", "run", "--level", "L2", code=2)
    assert ids(run.data) == sorted([L2, BY_HAND, RECON])
    assert [item["id"] for item in run.data["errors"]] == [BAD]
    assert "no_such_column" in run.data["errors"][0]["message"]
    kept = {record["recon_id"] for record in records(root)}
    assert RECON in kept, "the break of a recon that finished is recorded"
    assert BAD not in kept
    results = {path.stem for path in (root / RESULTS).glob("*.json")}
    assert results == {L2, BY_HAND, RECON}


def test_an_invalid_file_does_not_stop_the_others(root: Path) -> None:
    """A break that nobody records because of a typing error elsewhere would be lost."""
    january(root, 10)
    (root / BAD_FILE).write_text(spec_with(("counts: false", "counts: maybe"), name=BAD), "utf-8")
    run = harness(root, "recon", "run", "--level", "L2", code=2)
    assert {item["id"]: BAD_FILE in item["message"] for item in run.data["errors"]} == {BAD: True}
    assert RECON in ids(run.data)
    january(root, 10)  # one that is named runs as well
    assert BAD_FILE in harness(root, "recon", "run", "--id", BAD, code=2).message


def test_an_invalid_override_is_never_replaced_by_the_generated_one(root: Path) -> None:
    text = spec_with(("counts: false", "counts: maybe"), name=L2)
    (root / BAD_FILE).write_text(text, "utf-8")
    run = harness(root, "recon", "run", "--level", "L2", code=2)
    assert [item["id"] for item in run.data["errors"]] == [L2]
    assert L2 not in ids(run.data)


def test_the_named_recon_stays_one_plain_error(root: Path) -> None:
    write(root, BAD_FILE, spec_with((GROSS, BAD_COLUMN), name=BAD))
    run = harness(root, "recon", "run", "--id", BAD, code=2)
    assert set(run.data) == {"error"}
    assert "no_such_column" in run.message


def test_a_migration_with_missing_data_runs_what_it_can(root: Path) -> None:
    """Nothing is loaded here, so L0 and L1 have no landing. L2 has both sides."""
    with_migration(Folder(root), l4=False)
    data = ran_with_errors(root, ("--migration", "RET-001"), {L0_SALES, L1})
    assert ids(data) == [L2]
    assert L2 in {record["recon_id"] for record in records(root)}


def test_an_unsigned_figure_does_not_stop_the_other_l4(root: Path) -> None:
    with_migration(Folder(root), l4=True)
    other = RECON.replace("l2", "l4")
    write(root, RECON_FILE, spec_with(("level: L2", "level: L4"), name=other))
    data = ran_with_errors(root, ("--level", "L4"), {L4})
    assert ids(data) == [other]
    assert data["recons"][0]["passed"]


def test_an_unreachable_source_is_the_worst_of_all(root: Path) -> None:
    """Landing is there, the source is not: exit 3, whatever else was red or wrong."""
    execute(
        Folder(root),
        "create schema dev_landing_salesdb",
        "create table dev_landing_salesdb.sales_order (order_id integer)",
    )
    write(root, BAD_FILE, spec_with((GROSS, BAD_COLUMN), name=BAD))
    run = harness(root, "recon", "run", code=3)
    failed = {item["id"] for item in run.data["errors"]}
    assert {L0_SALES, BAD} <= failed
    assert RECON in ids(run.data)


# --- no data in a message -------------------------------------------------------------------------


@pytest.fixture
def secret(root: Path) -> Path:
    staging(root, f"select * replace ('{SECRET}' as order_status) from {{old}}")  # noqa: S608
    write(root, BAD_FILE, spec_with((GROSS, BAD_CAST), name=BAD))
    return root


@pytest.mark.parametrize("args", [("--id", BAD), ("--level", "L2")], ids=["one", "all"])
def test_an_engine_error_does_not_repeat_the_data(secret: Path, args: tuple[str, ...]) -> None:
    run = run_any(secret, *args)
    assert run.code in (1, 2)
    assert "SECRET" not in run.stdout + run.stderr
    assert BAD in run.stdout + run.stderr, "it still says which recon"
    for path in (secret / RESULTS).glob("*.json"):
        assert "SECRET" not in path.read_text(encoding="utf-8")


def v13(root: Path) -> tuple[Any, list[dict[str, Any]], str]:
    """Run V13 on `dev`, which has the same tables as a sandbox. Return also `recon.md`."""
    project = Project.load(root)
    manifest = find_migration(project, "RET-001")
    config = load_config(root, os.environ)
    step, recons = recon_step(project, config, manifest, Schemas(), os.environ)
    path = root / Path(MANIFEST).parent / "evidence/recon.md"
    return step, recons, path.read_text(encoding="utf-8") if path.is_file() else ""


def only(root: Path, *names: str) -> None:
    """Leave the example migration with these recons, and no ingestion or transform."""
    with_migration(Folder(root), l4=False)
    path = root / MANIFEST
    text = path.read_text(encoding="utf-8")
    start, end = text.index("\ningestion:"), text.index("\nreconciliations:")
    rest = text[end + 1 :].split("\n\n", 1)[1]
    listed = "".join(f"\n  - {name}" for name in names) or " []"
    text = f"{text[:start]}\ningestion: []\n\ntransforms: []\n\nreconciliations:{listed}\n\n{rest}"
    path.write_text(text, encoding="utf-8")


def test_v13_does_not_repeat_the_data(secret: Path) -> None:
    only(secret, BAD, RECON)
    step, recons, report = v13(secret)
    assert step.status == "fail"
    assert {finding.rule for finding in step.findings} == {f"V13/{BAD}"}
    shown = " ".join(f"{finding.message} {finding.hint}" for finding in step.findings)
    assert "SECRET" not in shown + report + json.dumps(recons)
    assert [item["id"] for item in recons] == [RECON]


# --- V13 without a recon --------------------------------------------------------------------------


def test_v13_that_compared_nothing_is_skipped_not_passed(root: Path) -> None:
    only(root)
    step, recons, _ = v13(root)
    assert (step.status, step.findings, recons) == ("skipped", [], [])
    assert step.notes, "it says why"


def test_a_recon_of_the_migration_that_does_not_exist_fails_v13(root: Path) -> None:
    """Skipped is for a migration that asks for nothing. This one asks."""
    only(root, "rec.l2.retail.not_there")
    step, _, _ = v13(root)
    assert step.status == "fail"
