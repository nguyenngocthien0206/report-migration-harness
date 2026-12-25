"""`evals/reference/<ID>` is the answer of each root migration, byte by byte (`industry-packs`,
`telco-pack`, `marketing-pack`).

Graders read these files and agents must not (SPEC Appendix C), so a copy that stays behind would
mark a right answer wrong. The folder holds, in the layout of the project root, every transform
spec of the manifest with its SQL and the contract it writes. `test_transform_content.py` checks
what the files of RET-001 say.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "evals" / "reference"
MIGRATIONS = (
    *("RET-001", "RET-002", "RET-003"),
    *("TEL-001", "TEL-002", "TEL-003"),
    *("MKT-001", "MKT-002"),
)
NOTES = {"README.md"}  # about the answer, not a part of it


def load(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def answer_files(migration: str) -> list[str]:
    """What the reference folder holds, relative to it."""
    home = REFERENCE / migration
    files = [path.relative_to(home).as_posix() for path in home.rglob("*") if path.is_file()]
    return sorted(set(files) - NOTES)


def solution_files(migration: str) -> list[str]:
    """What a solution writes: the transforms of the manifest, their SQL and their contracts."""
    (path,) = (ROOT / "migrations").glob(f"{migration}-*/migration.yaml")
    specs = load(path).get("transforms") or []
    assert specs, f"{migration} lists no transform"
    contracts = {
        load(file)["id"]: file.relative_to(ROOT).as_posix()
        for file in (ROOT / "catalog" / "contracts").rglob("*.odcs.yaml")
    }
    found = set()
    for name in specs:
        spec = load(ROOT / name)
        found.add(name)
        found.add((Path(name).parent / spec["sql"]).as_posix())
        found.add(contracts[spec["output"]["contract"]])
    return sorted(found)


@pytest.mark.parametrize("migration", MIGRATIONS)
def test_the_reference_holds_the_whole_solution(migration: str) -> None:
    assert answer_files(migration), f"evals/reference/{migration} is missing"
    missing = set(solution_files(migration)) - set(answer_files(migration))
    assert not missing, sorted(missing)


@pytest.mark.parametrize("migration", MIGRATIONS)
def test_every_reference_file_is_a_copy_of_the_root_file(migration: str) -> None:
    names = answer_files(migration)
    assert names, f"evals/reference/{migration} is missing"
    different = [
        name
        for name in names
        if not (ROOT / name).is_file()
        or (ROOT / name).read_bytes() != (REFERENCE / migration / name).read_bytes()
    ]
    assert different == []


def test_no_other_migration_has_an_answer_that_nobody_checks() -> None:
    assert {path.name for path in REFERENCE.iterdir() if path.is_dir()} <= set(MIGRATIONS)
