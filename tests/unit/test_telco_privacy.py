"""The full phone number stays in the source system and in landing (`telco-pack`, D-053).

The telco reports need the operator prefix only, so staging keeps six digits and drops the rest.
The number is personal data; the prefix is not. These tests read the contracts, the SQL and every
committed file of the migrations. `tests/parity/test_verify_root_tel00*.py` look for full numbers
in the relations that verify built.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_support import built
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "catalog" / "contracts"
STAGING = "transforms/staging/telco/stg_bssdb__subscriber.sql"
ALLOWED = {"sys.telco.subscriber", "land.telco.subscriber"}
# A prefix of the demo estate and five digits, such as 84001000001, not inside a longer number.
FULL_NUMBER = re.compile(r"(?<![0-9])840(?:010|011|020|098|099)[0-9]{5}(?![0-9])")
MSISDN = re.compile(r"\bmsisdn\b", re.IGNORECASE)
# Everything that the problem writes. The migrations, with their evidence, have a test below.
WRITTEN = (
    "catalog/contracts",
    "transforms",
    "ingestion/bssdb",
    "packs/telco",
    "reconciliations",
    "reference_data",
    "evals/reference",
    "tests/golden/wrong_transforms",
)


def load(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def telco_columns() -> Iterator[tuple[str, dict[str, Any]]]:
    """Every column of every telco contract, legacy ones included."""
    for path in sorted(CONTRACTS.rglob("*.odcs.yaml")):
        contract = load(path)
        if ".telco." in str(contract["id"]):
            for table in contract["schema"]:
                for column in table["properties"]:
                    yield str(contract["id"]), column


def personal(column: dict[str, Any]) -> bool:
    tags = column.get("customProperties") or []
    return any(tag["property"] == "harness.personalData" for tag in tags)


def without_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def files_with_numbers(paths: list[Path]) -> list[str]:
    return [
        path.relative_to(ROOT).as_posix()
        for path in paths
        if path.is_file() and FULL_NUMBER.search(path.read_text(encoding="utf-8", errors="replace"))
    ]


def test_the_pattern_finds_the_numbers_of_the_demo_estate() -> None:
    """The control: a pattern that fits nothing would make every test here pass."""
    numbers = [str(row["Msisdn"]) for row in built().rows("BssDB", "Subscriber")]
    assert numbers
    assert [number for number in numbers if not FULL_NUMBER.fullmatch(number)] == []
    assert FULL_NUMBER.search("msisdn,84001000001,PREPAID")
    assert not FULL_NUMBER.search("840010")
    assert not FULL_NUMBER.search("9984001000001")


def test_only_the_system_and_landing_contracts_have_the_full_number() -> None:
    """There it is tagged as personal data and confidential."""
    found = {
        name: column for name, column in telco_columns() if MSISDN.fullmatch(str(column["name"]))
    }
    assert set(found) == ALLOWED
    for name, column in found.items():
        assert personal(column), name
        assert column["classification"] in ("confidential", "restricted"), name


def test_no_other_telco_contract_has_personal_data() -> None:
    contracts = {name for name, _ in telco_columns()}
    assert {name.partition(".")[0] for name in contracts} >= {"sys", "land", "in", "mart", "legacy"}
    assert {name for name, column in telco_columns() if personal(column)} == ALLOWED


def test_staging_keeps_the_prefix_and_nothing_else_reads_the_number() -> None:
    """The one place that reads it, and what it puts out has another name."""
    readers = {
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "transforms").rglob("*.sql"))
        if MSISDN.search(without_comments(path.read_text(encoding="utf-8")))
    }
    assert readers == {STAGING}
    outputs = [str(column["name"]) for name, column in telco_columns() if name.startswith("in.")]
    assert "msisdn_prefix" in outputs
    assert "msisdn" not in outputs


def test_no_written_file_holds_a_full_number() -> None:
    """Fixtures, examples and wrong transforms included."""
    folders = [ROOT / name for name in WRITTEN]
    assert [folder.name for folder in folders if not folder.is_dir()] == []
    paths = [path for folder in folders for path in sorted(folder.rglob("*"))]
    assert files_with_numbers(paths) == []


@pytest.mark.parametrize("migration", ["TEL-001", "TEL-002", "TEL-003"])
def test_no_committed_file_of_a_migration_holds_a_full_number(migration: str) -> None:
    """The evidence above all: people read it in a pull request."""
    (folder,) = (ROOT / "migrations").glob(f"{migration}-*")
    evidence = folder / "evidence"
    wanted = {evidence / name for name in ("summary.json", "parity.md", "recon.md")}
    paths = [path for path in sorted(folder.rglob("*")) if path.is_file()]
    assert files_with_numbers(paths) == []
    assert wanted <= set(paths), "no evidence: run `harness verify`"
    assert [path for path in paths if path.parent == evidence / "diffs"], "no diffs"
