"""A table as an agent sees it, and a query that reads such tables only."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from harness.core.agent.classification import Shown
from harness.core.agent.masking import masked_query
from harness.core.sql.reading import TableName, masked_select, names_in
from harness.errors import RefusedError


@dataclass(frozen=True, slots=True)
class Table:
    """A table that an agent may read, as it is shown."""

    name: str
    columns: tuple[Shown, ...]
    relation: str  # quoted

    @property
    def refused(self) -> list[str]:
        """Return the columns that are not shown at all."""
        return [item.name for item in self.columns if item.treatment == "refuse"]

    @property
    def masked(self) -> list[str]:
        """Return the columns that are shown masked."""
        return [item.name for item in self.columns if item.treatment not in ("plain", "refuse")]

    @property
    def keyed(self) -> bool:
        """Tell whether the masked query needs the key of the session."""
        return any(item.treatment == "hash" for item in self.columns)


@dataclass(frozen=True, slots=True)
class Prepared:
    """A query that reads masked tables only, with the columns it gets masked or not at all."""

    sql: str
    masked: tuple[str, ...]
    omitted: tuple[str, ...]
    keyed: bool  # a masked query uses the key of the session


def prepare(sql: str, dialect: str, find_table: Callable[[TableName], Table]) -> Prepared:
    """Check a SELECT and put the masked query in the place of every table."""
    used: dict[str, Table] = {}

    def replace(name: TableName) -> str:
        found = find_table(name)
        used[found.name] = found
        return masked_query(found.relation, found.columns, dialect)

    rewritten = masked_select(sql, dialect, replace)
    named = names_in(sql, dialect)
    for table in used.values():
        for column in table.refused:
            if column.lower() in named.columns:
                raise RefusedError(
                    f"The column `{column}` of `{table.name}` is not shown to agents: its "
                    "classification is unknown on the base branch, or above the ceiling without "
                    "a way to mask it."
                )
    masked = {name for table in used.values() for name in table.masked}
    omitted = {name for table in used.values() for name in table.refused if named.star}
    seen = {name for name in masked if named.star or name.lower() in named.columns}
    keyed = any(table.keyed for table in used.values())
    return Prepared(rewritten, tuple(sorted(seen)), tuple(sorted(omitted)), keyed)
