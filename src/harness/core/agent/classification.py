"""How each column of a table may be shown, from the contracts that describe it (SPEC 26.3).

The levels of the base branch count. A contract in the working copy can only raise a level, and a
column that no contract of the base classifies is not shown.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from harness.core.agent.policy import Permissions, Treatment
from harness.core.exposure import NOTHING, PERSONAL, Carried
from harness.core.project import Project, custom_property, find
from harness.interfaces import ColumnInfo


@dataclass(frozen=True, slots=True)
class Shown:
    """A column and how an agent sees it."""

    name: str
    level: str | None  # None when the base branch does not classify it
    treatment: Treatment


type Contracts = Callable[[Project], Iterable[Mapping[str, Any]]]


def columns_of(
    working: Project,
    base: Project | None,
    permissions: Permissions,
    contracts: Contracts,
    described: Sequence[ColumnInfo],
    *,
    physical: bool,
    carried: Callable[[str], Carried] = lambda _: NOTHING,
) -> tuple[Shown, ...]:
    """Return every column that a table really has, and how it is shown.

    `physical` reads the names of the source in the contracts; otherwise their own names count.
    `carried` adds the levels that a column takes from the columns it was computed from.
    """
    now = _classified(contracts(working), physical=physical)
    before = _classified(contracts(base), physical=physical) if base is not None else {}
    found = []
    for column in described:
        key = column.name.lower()
        raised, personal_now = now.get(key, ([], False))
        levels, personal = before.get(key, ([], False))
        source = carried(column.name)
        if key not in now or not levels or source.unclear:
            found.append(Shown(column.name, None, "refuse"))
            continue
        together = [*levels, *raised, *sorted(source.levels)]
        level = permissions.highest(together)
        treatment = permissions.treatment(together, personal or personal_now or source.personal)
        found.append(Shown(column.name, level, treatment))
    return tuple(found)


def _classified(
    contracts: Iterable[Mapping[str, Any]], *, physical: bool
) -> dict[str, tuple[list[str], bool]]:
    """Return the levels and `harness.personalData` of every column, by lower-case name.

    One contract without a level leaves the column to the others that describe it.
    """
    found: dict[str, tuple[list[str], bool]] = {}
    for contract in contracts:
        for _, column in find(contract, "schema.*.properties.*"):
            if not isinstance(column, Mapping) or not isinstance(column.get("name"), str):
                continue
            name = str((physical and column.get("physicalName")) or column["name"]).lower()
            levels, personal = found.get(name, ([], False))
            level = column.get("classification")
            found[name] = (
                [*levels, level] if isinstance(level, str) else levels,
                personal or custom_property(column, PERSONAL) is not None,
            )
    return found
