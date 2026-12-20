"""All definitions of a server, and what the harness knows about each object."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from harness.core.sql.tsql.body import Body, Result
from harness.core.sql.tsql.facts import (
    NO_NAME,
    ModuleFacts,
    Name,
    Output,
    ResultColumn,
    ResultSet,
    Used,
)
from harness.core.sql.tsql.functions import UNKNOWN, Value
from harness.core.sql.tsql.parser import tokenize
from harness.core.sql.tsql.scopes import Outputs
from harness.core.sql.tsql.script import Definition, Script, other_objects, read_name, read_scripts

SYSTEM_SCHEMAS = ("sys", "information_schema")
SYSTEM_DATABASES = ("master", "msdb")


class SchemaCatalog:
    """The tables, views, procedures and functions of one or more databases."""

    def __init__(self, definitions: Iterable[Definition]) -> None:
        """Read the headers. The bodies are read on demand."""
        self._scripts: dict[str, Script] = {}
        self._done: dict[str, tuple[Body, tuple[Result, ...]]] = {}
        self._running: list[str] = []
        self._cycle = False
        self._definitions: dict[str, Definition] = {}
        self.unread: list[Definition] = []  # texts that create no object
        self.skipped: list[str] = []  # triggers and synonyms, which are not read
        self.repeated: list[str] = []  # objects with more than one definition; the last one counts
        for definition in definitions:
            scripts = read_scripts(definition)
            self.skipped += other_objects(definition)
            if not scripts:
                self.unread.append(definition)
            for key, (script, text) in scripts.items():
                if key in self._scripts:
                    self.repeated.append(script.full_name)
                self._scripts[key] = script
                self._definitions[key] = Definition(definition.database, text)

    @property
    def modules(self) -> list[str]:
        """Return the full names of all views, procedures and functions."""
        return sorted(s.full_name for s in self._scripts.values() if s.kind != "table")

    def find(self, full_name: str) -> Script | None:
        """Return the definition of an object, in any case."""
        return self._scripts.get(full_name.lower())

    def definition(self, full_name: str) -> Definition:
        """Return the text of an object as it was given."""
        return self._definitions[full_name.lower()]

    def mentioned(self, text: str, database: str) -> list[str]:
        """Return the views, procedures and functions that a command or query names."""
        tokens = tokenize(text) or []
        found, position = set(), 0
        while position < len(tokens):
            parts, after = read_name(tokens, position)
            position = max(after, position + 1)
            if not parts:
                continue
            name = Name.of(parts)
            full = f"{name.database or database}.{name.schema or 'dbo'}.{name.name}"
            script = self.find(full) if not name.server else None
            if script is not None and script.kind != "table":
                found.add(script.full_name)
        return sorted(found)

    def analyze(self, full_name: str, described: tuple[ResultColumn, ...] = ()) -> ModuleFacts:
        """Return everything the definition of an object tells.

        `described` are the columns of the first result set as the server sees them. They win.
        """
        script = self._scripts[full_name.lower()]
        if script.kind == "table":
            raise KeyError(full_name)
        body, results = self._read(script)
        used = body.used
        review = dict(used.review)
        sets = []
        outputs = [result.outputs or () for result in results] or ([()] if described else [])
        for index, found in enumerate(outputs):
            by_server = index == 0 and bool(described)
            columns = (
                described
                if by_server
                else tuple(
                    ResultColumn(item.name, str(item.value.type or "unknown"), item.value.nullable)
                    for item in found
                )
            )
            if not columns:
                review.setdefault(f"The columns of result set {index} are not known.")
            unknown = [item.name for item in columns if item.type == "unknown"]
            if unknown:
                review.setdefault(f"No type found for: {', '.join(unknown)}.")
            if any(item.name == NO_NAME for item in columns):
                review.setdefault(f"Result set {index} has a column without a name.")
            sets.append(ResultSet(index, columns, "described" if by_server else "inferred"))
        features: dict[str, list[str] | bool] = {
            name: list(found) for name, found in body.features.items()
        }
        features["multiple_result_sets"] = len(sets) > 1
        return ModuleFacts(
            database=script.database,
            schema=script.schema,
            name=script.name,
            type=script.kind,
            parameters=script.parameters,
            result_sets=tuple(sets),
            features=features,
            reads=tuple(sorted(used.reads)),
            writes=tuple(sorted(used.writes)),
            columns=tuple(sorted({_short(*item, script.database) for item in used.columns})),
            depends_on=tuple(sorted(used.depends_on)),
            statements=body.count,
            joins=body.joins,
            parse_status="partial" if used.partial else "complete",
            review=tuple(review),
        )

    def _read(self, script: Script) -> tuple[Body, tuple[Result, ...]]:
        """Follow the statements of an object once."""
        key = script.full_name.lower()
        if key in self._done:
            return self._done[key]
        links = _Links(self, script)
        body = Body(script, links, links.called)
        if key in self._running:
            self._cycle = True
            return body, ()
        self._running.append(key)
        try:
            body.run()
        finally:
            self._running.pop()
        results = tuple(body.results)
        if script.kind == "view" or (script.kind == "function" and script.returns is None):
            results = (Result(_named(script, results)),)
        elif script.kind == "function":
            results = ()
        # What was read inside a cycle is not complete, so only the outermost object keeps it.
        if not self._cycle or not self._running:
            self._done[key] = (body, results)
        if not self._running:
            self._cycle = False
        return body, results


def _named(script: Script, results: Sequence[Result]) -> Outputs:
    """Return the columns of a view or table-valued function."""
    if script.table_variable:
        return script.columns
    outputs = results[0].outputs if results else None
    if script.columns is None:
        return outputs
    if outputs is None or len(outputs) != len(script.columns):
        return script.columns
    return tuple(
        Output(column.name, item.value)
        for column, item in zip(script.columns, outputs, strict=True)
    )


class _Links:
    """Resolves the names that one object uses."""

    def __init__(self, catalog: SchemaCatalog, script: Script) -> None:
        self.catalog = catalog
        self.script = script

    def _find(self, name: Name) -> tuple[str, Script | None]:
        """Return the full name and the definition. A name without schema may be `dbo`."""
        database = name.database or self.script.database
        schemas = [name.schema] if name.schema else [self.script.schema, "dbo"]
        for schema in schemas:
            found = self.catalog.find(f"{database}.{schema}.{name.name}")
            if found is not None:
                return found.full_name, found
        return f"{database}.{name.schema or 'dbo'}.{name.name}", None

    def _use(self, script: Script, used: Used) -> tuple[Body, tuple[Result, ...]]:
        """Read another object, and take over what it uses."""
        body, results = self.catalog._read(script)
        used.depends_on.add(script.full_name)
        used.add(body.used)
        for note in body.used.review:
            # A note of an object that this one uses in turn already names its object.
            used.note(note if note.startswith("In `") else f"In `{script.full_name}`: {note}")
        if body.used.partial:
            used.note(f"`{script.full_name}` could not be read completely.", partial=True)
        return body, results

    def relation(self, name: Name, used: Used) -> tuple[str | None, Outputs]:
        """Return the label and columns of a table, or the columns of a view."""
        if name.schema.lower() in SYSTEM_SCHEMAS:
            return None, None
        full, script = self._find(name)
        if script is None:
            used.reads.add(full)
            used.note(f"`{full}` is not among the definitions.")
            return full, None
        if script.kind == "table":
            used.reads.add(full)
            return full, script.columns
        _, results = self._use(script, used)
        return None, results[0].outputs if results else None

    def table_function(self, name: Name, used: Used) -> Outputs:
        """Return the columns of a table-valued function."""
        if not name.schema:
            return None  # built in, for example string_split
        full, script = self._find(name)
        if script is None:
            used.depends_on.add(full)
            used.note(f"`{full}` is not among the definitions.")
            return None
        _, results = self._use(script, used)
        return results[0].outputs if results else None

    def scalar_function(self, name: Name, used: Used) -> Value:
        """Return the result of a scalar function."""
        full, script = self._find(name)
        if script is None:
            used.depends_on.add(full)
            used.note(f"`{full}` is not among the definitions.")
            return UNKNOWN
        self._use(script, used)
        return script.returns or UNKNOWN

    def called(self, name: Name, used: Used) -> Sequence[Result] | None:
        """Return the result sets of a procedure, or None when it is not known."""
        full, script = self._find(name)
        if script is not None:
            return self._use(script, used)[1]
        low = name.name.lower()
        if name.schema.lower() == "sys" or (
            low.startswith(("sp_", "xp_"))
            and (not name.schema or name.database.lower() in SYSTEM_DATABASES)
        ):
            # `sp_rename` swaps tables, so nothing after it is certain.
            used.note(f"Runs the system procedure `{name.name}`.", partial=low == "sp_rename")
            return None
        used.depends_on.add(full)
        used.note(f"`{full}` is not among the definitions.", partial=True)
        return None


def _short(table: str, column: str, database: str) -> str:
    """Return `Table.Column`. Another database, or a schema that is not `dbo`, stays in front."""
    parts = table.split(".")
    if len(parts) == 3 and parts[0].lower() == database.lower():
        parts = parts[2:] if parts[1].lower() == "dbo" else parts[1:]
    return ".".join([*parts, column])
