"""`live` and `emulated` oracle outputs are identical (SPEC 22.1, problem `legacy-oracle`).

Solved when:
- `live` and `emulated` outputs are identical for all 8 cases; `harness demo setup --no-docker`
  still works.

"All 8 cases" are the 16 cases of the 8 reports (owner decision 5). `live` runs on SQL Server 2019
in Docker, loaded with the estate, through a test-only connector that uses the `sqlcmd` of the
container (`sqlcmd_connector.py`). Without Docker or the pulled image of `demo/images.lock` those
tests skip; with `HARNESS_REQUIRE_SQLSERVER=1` (the `legacy-live` CI job) the module fails instead,
so a skip can never hide that live mode was not run.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import oracle_fixtures
import pytest
from estate_support import ROOT
from estate_support import built as built_estate
from oracle_support import (
    ALL_CASES,
    DATABASES,
    case_of,
    golden_table,
    harness,
    result_types,
    run,
)
from sqlcmd_connector import SqlcmdOracleConnector
from test_sqlserver import missing

from estate.load_sqlserver import SqlServer

built = oracle_fixtures.built
demo = oracle_fixtures.demo

REQUIRED = os.environ.get("HARNESS_REQUIRE_SQLSERVER") == "1"
if REQUIRED and (reason := missing()):
    raise RuntimeError(f"HARNESS_REQUIRE_SQLSERVER=1, but SQL Server cannot run: {reason}")


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SqlServer]:
    if reason := missing():
        if REQUIRED:
            pytest.fail(f"HARNESS_REQUIRE_SQLSERVER=1, but SQL Server cannot run: {reason}")
        pytest.skip(reason)
    root = tmp_path_factory.mktemp("oracle-sqlserver")
    shutil.copytree(ROOT / "inventory", root / "inventory")
    try:
        started = SqlServer.start(root, port=0)
        started.load(built_estate())
        yield started
    finally:
        SqlServer.at(root).stop()


@pytest.mark.parametrize(("report", "case"), ALL_CASES)
def test_live_and_emulated_outputs_are_identical(
    server: SqlServer, demo: Path, report: str, case: str
) -> None:
    connector = SqlcmdOracleConnector(server, DATABASES[report], result_types(report))
    live = run(demo, report, case, mode="live", connector=connector)
    emulated = run(demo, report, case, mode="emulated")
    assert connector.statements, "live mode did not ask the server"
    assert live.mode == "live"
    assert emulated.mode == "emulated"
    assert live.columns == emulated.columns
    assert live.rows == emulated.rows
    # Equal and both wrong would prove nothing.
    _, expected = golden_table(report, case)
    assert list(live.rows) == expected


def test_live_procedure_gets_the_parameters_of_the_case(server: SqlServer, demo: Path) -> None:
    """The EXEC carries the values of `legacy_params`, not the ones of another case."""
    connector = SqlcmdOracleConnector(server, DATABASES["RET-002"], result_types("RET-002"))
    result = run(demo, "RET-002", "mar_2026", mode="live", connector=connector)
    assert len(result.rows) == case_of("RET-002", "mar_2026")["legacy_params"]["TopN"]
    sent = "\n".join(connector.statements)
    assert "2026-03-01" in sent
    assert "2026-03-31" in sent


def test_demo_setup_without_docker_still_works(built: dict[str, Any]) -> None:
    setup = built["setup"]
    assert setup.code == 0, f"demo setup --no-docker gives {setup.code}: {setup.text}"
    root = built["root"]
    assert isinstance(root, Path)
    for name in ("salesdb", "bssdb", "mktdb"):
        assert (root / ".local" / "legacy" / f"{name}.duckdb").is_file()


def test_oracle_runs_emulated_after_demo_setup_without_docker(demo: Path) -> None:
    done = harness(demo, "oracle", "run", "TEL-002", "--case", "jun_2026", "--mode", "emulated")
    data = done.ok()
    assert data["mode"] == "emulated"
    assert [case["name"] for case in data["cases"]] == ["jun_2026"]
    assert (demo / data["cases"][0]["file"]).is_file()
