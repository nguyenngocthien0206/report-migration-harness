"""PCK-001 for money: every amount a metric adds has a known currency (SPEC 15.4, D-038, Q-051).

A metric that adds money names the column that holds its currency, or one fixed code. Nothing
converts amounts yet, so the rows of one fixture have one currency.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

from harness.core.lint.findings import finding
from harness.core.project import Artifact, Project, find
from harness.core.sql.expressions import column_names
from harness.errors import HarnessError
from harness.interfaces import Finding

RULE = "PCK-001"
MONEY = "currency"
ADDS = ("simple", "cumulative")
HINT = "Add `currency: {column: <column of the entity>}` or `currency: {const: VND}`."


def check_currency(project: Project, metric: Artifact) -> Iterator[Finding]:
    """The currency of a metric is named where money is added, and only there."""
    data = metric.data
    name, declared = data.get("id"), data.get("currency")
    if re.fullmatch(r"[A-Z]{3}", str(data.get("unit"))):
        message = f"`{name}` has the unit `{data.get('unit')}`, which looks like a currency code."
        yield finding(metric, ("unit",), RULE, message, f"Write `unit: {MONEY}`. {HINT}")
        return
    if data.get("type") in ADDS:
        if data.get("unit") != MONEY:
            if declared is not None:
                message = f"`{name}` names a currency, but its unit is `{data.get('unit')}`."
                yield finding(metric, ("currency",), RULE, message, "Remove `currency`.")
        elif declared is None:
            yield finding(
                metric, ("unit",), RULE, f"`{name}` adds money but names no `currency`.", HINT
            )
        elif isinstance(declared, Mapping) and isinstance(declared.get("column"), str):
            yield from _column(project, metric, declared["column"])
        return
    if declared is not None:
        message = f"`{name}` is a {data.get('type')} metric: the metrics it is built from name it."
        yield finding(metric, ("currency",), RULE, message, "Remove `currency`.")
    else:
        yield from _parts(project, metric)


def _column(project: Project, metric: Artifact, column: str) -> Iterator[Finding]:
    """The column is a text column of the entity, and no fixture mixes currencies."""
    entity = str(metric.data.get("entity"))
    pack = metric.path.split("/")[1]
    contract = project.artifacts.get(f"packs/{pack}/reference-contracts/{entity}.odcs.yaml")
    if contract is not None:
        kinds = {
            prop.get("name"): prop.get("logicalType")
            for _, prop in find(contract.data, "schema.*.properties.*")
            if isinstance(prop, dict)
        }
        if kinds.get(column) != "string":
            problem = f"is a {kinds[column]}, not a string" if column in kinds else "does not exist"
            message = f"The currency column `{column}` of `{entity}` {problem}."
            yield finding(metric, ("currency", "column"), RULE, message)
            return
    for path, relative in find(metric.data, "fixtures.*"):
        fixture = project.artifacts.get(f"{metric.folder}/{relative}")
        if fixture is None:
            continue
        found = {
            row.get(column)
            for _, row in find(fixture.data, f"inputs.{entity}.*")
            if isinstance(row, dict)
        }
        if None in found or len(found) > 1:
            held = ", ".join(sorted("no value" if item is None else str(item) for item in found))
            message = (
                f"The rows of fixture `{relative}` have {held} in `{column}`, not one currency."
            )
            yield finding(
                metric, path, RULE, message, "Nothing converts amounts between currencies."
            )


def _parts(project: Project, metric: Artifact) -> Iterator[Finding]:
    """An amount per something takes its currency from the money metrics below it.

    Whatever the unit of the result is, two currencies below it are never divided or added.
    """
    money = list(_money(project, metric, {metric.path}))
    if not money and metric.data.get("unit") == MONEY:
        message = f"`{metric.data.get('id')}` is an amount, but no metric it uses names a currency."
        yield finding(metric, ("unit",), RULE, message, HINT)
    fixed = sorted({str(item["const"]) for item in money if item.get("const")})
    if len(fixed) > 1:
        message = f"`{metric.data.get('id')}` mixes amounts in {' and '.join(fixed)}."
        yield finding(metric, ("unit",), RULE, message, "Convert them to one currency first.")


def _money(project: Project, metric: Artifact, seen: set[str]) -> Iterator[Mapping[str, Any]]:
    """Yield the currency of every metric below this one that names one."""
    data = metric.data
    names = [data.get("numerator"), data.get("denominator")]
    if isinstance(data.get("expression"), str):
        try:
            names += column_names(data["expression"])
        except HarnessError:
            return  # no SQL: `harness metrics test` says where
    for name in names:
        path = f"{metric.folder}/{name}.yaml"
        part = project.artifacts.get(path)
        if part is None or path in seen or not isinstance(part.data, dict):
            continue
        seen.add(path)
        if isinstance(part.data.get("currency"), Mapping):
            yield part.data["currency"]
        yield from _money(project, part, seen)
