"""The visitor of the web analytics stays in landing and staging (`marketing-pack`, SPEC 15.6).

It joins orders with touchpoints, and no report needs it. These tests read the contracts, the SQL
and the committed files; `tests/parity/test_verify_root_mkt00*.py` look at the relations that verify
built.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "catalog" / "contracts"
# The source, landing and staging, each for orders and for touchpoints.
ALLOWED = {
    "sys.marketing.conversion",
    "sys.marketing.touchpoint",
    "land.marketing.conversion",
    "land.marketing.touchpoint",
    "in.marketing.conversions_raw",
    "in.marketing.touchpoints",
}
# The only SQL after staging that may read it: the join of orders and touchpoints.
JOIN = "transforms/intermediate/marketing/int_order_touches.sql"


def load(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def visitors() -> dict[str, dict[str, Any]]:
    """The visitor column of every marketing contract that has one."""
    found = {}
    for path in sorted(CONTRACTS.rglob("*.odcs.yaml")):
        contract = load(path)
        if ".marketing." in str(contract["id"]):
            for table in contract["schema"]:
                for column in table["properties"]:
                    if "visitor" in str(column["name"]).lower():
                        found[str(contract["id"])] = column
    return found


def test_only_source_landing_and_staging_have_the_visitor() -> None:
    assert set(visitors()) == ALLOWED


def test_the_visitor_is_confidential_where_a_transform_reads_it() -> None:
    for name, column in visitors().items():
        if name.startswith("in."):
            assert column.get("classification") == "confidential", name


def test_only_the_join_reads_the_visitor_after_staging() -> None:
    found = {
        path.relative_to(ROOT).as_posix()
        for layer in ("intermediate", "mart")
        for path in (ROOT / "transforms" / layer / "marketing").glob("*.sql")
        if "visitor" in without_comments(path.read_text(encoding="utf-8")).lower()
    }
    assert found == {JOIN}


def test_no_committed_file_of_a_migration_shows_a_visitor_of_the_demo() -> None:
    """The legacy SQL names the column; evidence and analysis hold no list of visitors."""
    for path in sorted((ROOT / "migrations").glob("MKT-*/evidence/**/*")):
        if path.is_file():
            assert "visitor" not in path.read_text(encoding="utf-8").lower(), path


def without_comments(sql: str) -> str:
    return "\n".join(line.partition("--")[0] for line in sql.splitlines())
