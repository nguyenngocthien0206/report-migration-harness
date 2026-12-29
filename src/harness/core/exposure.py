"""What a column of the target shows, whatever its own contract says (SPEC 26.3).

A contract may give a column a lower level than its source has: `msisdn_prefix` shows less than
`msisdn`. A human approves that together with the SQL that makes it true. Once the SQL differs from
the base branch, nobody has looked, so the column counts as sensitive as everything it reads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import reduce
from typing import Any

from harness.core.base import Base
from harness.core.loading import read_text
from harness.core.naming import snake
from harness.core.project import Artifact, Project, custom_property, files_of, find
from harness.core.refdata.data import refdata_named
from harness.core.sql.origins import Flow, Origin, Origins, origins
from harness.core.transform.graph import build_order
from harness.core.transform.lookup import builder_of, column_names, inputs_of
from harness.core.transform.patterns import SNAPSHOT_FROM, SNAPSHOT_TO
from harness.errors import HarnessError

PERSONAL = "harness.personalData"
MANAGED = ("valid_from", "valid_to", "is_current")  # columns that a pattern writes by itself


@dataclass(frozen=True, slots=True)
class Carried:
    """The levels that a column takes from what it reads."""

    levels: frozenset[str] = frozenset()
    personal: bool = False
    unclear: bool = False  # nobody can tell, so it is not shown

    def __or__(self, other: Carried) -> Carried:
        """Combine two columns that end up in one."""
        return Carried(
            self.levels | other.levels,
            self.personal or other.personal,
            self.unclear or other.unclear,
        )


NOTHING = Carried()
UNCLEAR = Carried(unclear=True)


def declared(contract: Mapping[str, Any], name: str) -> Carried:
    """Return what one contract says about a column. Without a level it says nothing."""
    found = NOTHING
    for _, column in find(contract, "schema.*.properties.*"):
        if isinstance(column, Mapping) and str(column.get("name")).lower() == name.lower():
            level = column.get("classification")
            found |= Carried(
                frozenset({level} if isinstance(level, str) else ()),
                custom_property(column, PERSONAL) is not None,
            )
    return found


class Exposure:
    """Follows columns through the transforms of the working copy."""

    def __init__(self, working: Project, base: Base | None) -> None:
        """Compare with `base`; without one, every transform counts as changed."""
        self._working = working
        self._approved = base
        self._base = base.project if base is not None else None
        self._found: dict[tuple[str, str], Carried] = {}
        self._origins: dict[str, Origins | None] = {}

    def of(self, target: str, column: str) -> Carried:
        """Return the levels that a column carries besides those of its own contract.

        `target` is the id of a contract or of a transform.
        """
        key = (target, column.lower())
        if key not in self._found:
            self._found[key] = UNCLEAR  # the answer for a transform that reads itself
            self._found[key] = self._follow(target, column.lower())
        return self._found[key]

    def _follow(self, target: str, column: str) -> Carried:
        builder = builder_of(self._working, target)
        if builder is None:
            # A transform that was removed leaves its table behind.
            built = self._base is not None and builder_of(self._base, target) is not None
            return UNCLEAR if built else self._landed(target, column)
        if refdata_named(self._working, builder) is not None:
            return NOTHING  # its data is a file of the project
        spec = self._working.by_id("transform")[builder]
        if spec.data.get("pattern") != "calendar" and column in _managed(spec):
            return NOTHING
        read = self._read(builder, spec, column)
        if read is None:
            return UNCLEAR
        inputs = inputs_of(spec.data)
        draft = self.changed(builder)

        def level(origin: Origin) -> Carried:
            alias, name = origin
            found = self.of(inputs[alias], name)
            return found | self._declared(inputs[alias], name) if draft else found

        found = [level(origin) for origin in sorted(read.columns)]
        for one, other in sorted(read.pairs):
            first, second = level(one), level(other)
            if first != second:  # the open column spells the sensitive one
                found += [first, second]
        return reduce(Carried.__or__, found, NOTHING)

    def _read(self, builder: str, spec: Artifact, column: str) -> Flow | None:
        """Return the input columns that an output column tells something about."""
        if spec.data.get("pattern") == "calendar":
            # It writes the days itself and takes no more than the names of holidays.
            return self._everything(spec)
        known = self._origins_of(builder, spec)
        if known is not None and column in known:
            return known[column]
        if self.changed(builder):
            return None
        # Approved SQL that is not followed: only what other changes put into its inputs counts.
        return self._everything(spec) if known is None else Flow()

    def _everything(self, spec: Artifact) -> Flow:
        inputs = inputs_of(spec.data).items()
        return Flow(frozenset((a, n) for a, target in inputs for n in self._columns(target)))

    def _origins_of(self, builder: str, spec: Artifact) -> Origins | None:
        if builder not in self._origins:
            self._origins[builder] = None  # while it is read
            text = self._sql(spec)
            inputs = {
                alias: self._columns(target) for alias, target in inputs_of(spec.data).items()
            }
            with suppress(HarnessError):  # V2 says what is wrong with the SQL
                keys = {alias: self._key(target) for alias, target in inputs_of(spec.data).items()}
                self._origins[builder] = origins(text, inputs, keys) if text is not None else None
        return self._origins[builder]

    def _key(self, target: str) -> Sequence[str]:
        """Return the primary key of an approved contract.

        A draft could name any column, and other SQL need not keep the key that the contract says.
        """
        builder = builder_of(self._working, target)
        if builder is None:
            made = self._loaded_as_approved(target)
        else:
            made = not any(self.changed(name) for name in build_order(self._working, [builder]))
        if not made:
            return ()
        contract = self._contract(self._base, target) if self._base is not None else None
        return [
            str(column["name"])
            for _, column in find((contract or {}).get("schema") or [], "*.properties.*")
            if isinstance(column, Mapping) and column.get("primaryKey") is True
        ]

    def _loaded_as_approved(self, contract: str) -> bool:
        """Tell whether the loads of a landing table are those of the base branch."""

        def loads(project: Project) -> list[Any]:
            found = sorted(project.by_id("ingest").items())
            return [i.data for _, i in found if _landing_of(i) == contract]

        return self._base is not None and loads(self._working) == loads(self._base)

    def _columns(self, target: str) -> Sequence[str]:
        contract = self._contract(self._working, target)
        if contract is not None:
            return column_names(contract)
        spec = self._working.by_id("transform").get(target)
        return list((self._origins_of(target, spec) if spec is not None else None) or ())

    def _landed(self, contract: str, column: str) -> Carried:
        """Follow a landing column to the source when the load is not the approved one."""
        found = NOTHING
        for name, spec in sorted(self._working.by_id("ingest").items()):
            if _landing_of(spec) != contract:
                continue
            before = self._base.by_id("ingest").get(name) if self._base is not None else None
            if before is not None and before.data == spec.data:
                continue
            source = str((spec.data.get("source") or {}).get("contract"))
            data = self._contract(self._working, source) or {}
            for item in column_names(data):
                if column in (item.lower(), snake(item)):
                    found |= self._declared(source, item)
        return found

    def _declared(self, target: str, column: str) -> Carried:
        """Return what the contracts of a column say, in the working copy and on the base."""
        found = NOTHING
        approved = False
        for project in (self._working, self._base):
            contract = self._contract(project, target) if project is not None else None
            if contract is not None:
                said = declared(contract, column)
                found |= said
                approved = approved or (project is not self._working and bool(said.levels))
        if approved or self._base is None:
            return found
        # The contract is a draft. That is no problem when `of` follows what is in the table, or
        # when it is reference data, which holds only what is written in the project.
        builder = builder_of(self._working, target)
        if builder is None:
            return UNCLEAR
        known = refdata_named(self._working, builder) is not None or self.changed(builder)
        return found if known else UNCLEAR

    @staticmethod
    def _contract(project: Project, target: str) -> Mapping[str, Any] | None:
        contracts = project.by_id("contract")
        if target in contracts:
            return contracts[target].data
        spec = project.by_id("transform").get(target)
        written = str((spec.data.get("output") or {}).get("contract")) if spec else ""
        return contracts[written].data if written in contracts else None

    def changed(self, builder: str) -> bool:
        """Tell whether a transform is not the one of the base branch.

        Reference data may change: it shows what its file says. Only a new table counts.
        """
        table = refdata_named(self._working, builder)
        if table is not None:
            old = refdata_named(self._base, builder) if self._base is not None else None
            return old is None or old.data.get("contract") != table.data.get("contract")
        now = self._working.by_id("transform").get(builder)
        before = self._base.by_id("transform").get(builder) if self._base is not None else None
        if self._approved is None or now is None or before is None or now.data != before.data:
            return True
        paths = files_of(before.data, "sql", before.folder)
        return [self._approved.text(path) for path in paths] != [self._sql(now) for _ in paths]

    def _sql(self, spec: Artifact) -> str | None:
        for path in files_of(spec.data, "sql", spec.folder):
            file = self._working.root / path
            return read_text(file) if file.is_file() else None
        return None


def _landing_of(spec: Artifact) -> Any:
    return (spec.data.get("landing") or {}).get("contract")


def _managed(spec: Artifact) -> set[str]:
    """Return the columns that the pattern writes, so that no SQL gives them."""
    pattern = spec.data.get("pattern")
    if pattern == "snapshot":
        return {SNAPSHOT_FROM, SNAPSHOT_TO}
    if pattern == "dimension_scd2":
        return {str(spec.data[key]).lower() for key in MANAGED if spec.data.get(key)}
    return set()
