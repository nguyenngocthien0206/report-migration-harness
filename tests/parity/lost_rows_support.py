"""Transforms that lose or double rows: what the telco and marketing `test_lost_rows_*.py` share.

The whole statement of a transform is wrapped, so a fault does not depend on how it is written.
"""

from __future__ import annotations

import textwrap
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import root_migrations  # noqa: F401 - puts the folder of `verify_support` on the path
from estate_project import Project, Results, parallel
from verify_support import copy, evidence, statuses, verify

from harness.core.project import Project as HarnessProject


@dataclass(frozen=True, slots=True)
class Fault:
    """What goes wrong with the rows of one transform. `rows` is canonical SQL over `kept`."""

    migration: str
    transform: str
    recon: str  # the reconciliation that has to fail
    rows: str
    doubled: bool = False  # the rows are there twice, instead of not at all
    reported: bool = False  # the old workbook shows the rows, so V14 has to fail as well


WIDTH = 100  # the longest line of canonical SQL
# A row that is there twice breaks the grain too: dbt tests it (V5b), and so do V6 and V7.
DOUBLED = ["V5b", "V6", "V7", "V13"]


def broken(sql: str, columns: list[str], fault: Fault) -> str:
    """A canonical statement around the original one that loses or doubles some of its rows.

    The body is indented, so that the style rule SQL-001 does not stop the run at V1.
    """
    lines = [line for line in sql.strip().splitlines() if not line.strip().startswith("--")]
    body = "\n".join(short(line) for line in textwrap.indent("\n".join(lines), "    ").splitlines())
    picked = ",\n    ".join(f"kept.{name}" for name in columns)
    whole = f"select\n    {picked}\nfrom (\n{body}\n) as kept\n"
    if fault.doubled:
        return f"{whole}union all\n{whole}where {fault.rows}\n"
    return f"{whole}where not ({fault.rows})\n"


def short(line: str) -> str:
    """The alias goes to a line of its own when the indent made a line too long (SQL-001)."""
    if len(line) <= WIDTH:
        return line
    value, found, alias = line.rpartition(" as ")
    assert found, f"cannot shorten: {line}"
    indent = " " * (len(line) - len(line.lstrip()) + 4)
    return f"{value}\n{indent}as {alias}"


def apply(project: Project, fault: Fault) -> None:
    """Break one transform of a copy. The columns are those of the contract that it writes."""
    loaded = HarnessProject.load(project.root)
    specs = loaded.named("transform", fault.transform)
    assert len(specs) == 1, f"{fault.transform} is missing"
    (spec,) = specs
    (contract,) = loaded.named("contract", str(spec.data["output"]["contract"]))
    names = [str(item["name"]) for item in contract.data["schema"][0]["properties"]]
    file = (project.root / spec.path).parent / str(spec.data["sql"])
    text = file.read_text(encoding="utf-8")
    file.write_text(broken(text, names, fault), encoding="utf-8")


def run_faults(
    pristine: Project, faults: Mapping[str, Fault], workers: int = 3
) -> Results[str, dict[str, Any]]:
    """The evidence of a verify on a copy for each fault."""

    def run(name: str) -> dict[str, Any]:
        fault = faults[name]
        project = copy(pristine, name.replace(" ", "-"))
        apply(project, fault)
        done = verify(project, migration=fault.migration)
        return evidence(project, done, fault.migration)

    return parallel({name: (lambda name=name: run(name)) for name in faults}, workers=workers)


def assert_v13_notices(found: dict[str, Any], fault: Fault) -> None:
    """Parity (V9) and the metrics (V8) stay green, so V13 is what stops a lost row.

    V14 sees it too when the report reads the broken mart and the old workbook has the rows.
    """
    failed = [step for step, status in statuses(found).items() if status == "fail"]
    errors = [f for step in found["steps"] for f in step["findings"] if f["severity"] == "error"]
    expected = [*(DOUBLED if fault.doubled else ["V13"]), *(["V14"] if fault.reported else [])]
    assert failed == expected, (failed, errors[:5])
    v14 = {item["rule"] for item in errors if item["rule"].startswith("V14/")}
    assert v14 == ({"V14/workbook"} if fault.reported else set())
    recons = {item["id"]: item for item in found["reconciliation"]["recons"]}
    assert recons[fault.recon]["passed"] is False, recons[fault.recon]
