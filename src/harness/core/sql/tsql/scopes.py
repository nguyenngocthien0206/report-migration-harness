"""Resolve the names inside a query: which columns it returns and which ones it uses."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from sqlglot import exp

from harness.core.sql.tsql.expressions import infer
from harness.core.sql.tsql.facts import (
    NO_NAME,
    REMOTE_FUNCTIONS,
    Name,
    Output,
    Used,
    function_name,
    name_of,
    written,
)
from harness.core.sql.tsql.functions import DATE_PARTS, UNKNOWN, Value, is_null, merged
from harness.core.sql.tsql.types import INT, SqlType, read_type

type Outputs = tuple[Output, ...] | None  # None: the columns are not known
type Ctes = Mapping[str, Outputs]
QUERY = (exp.Select, exp.SetOperation)
METHODS = frozenset({"value", "query", "exist", "nodes", "modify"})  # of an xml value
FULL_TEXT = frozenset({"containstable", "freetexttable"})  # their first argument is a table


class Objects(Protocol):
    """Tables, views and functions of the server."""

    def relation(self, name: Name, used: Used) -> tuple[str | None, Outputs]:
        """Return the label of a base table, if it is one, and the columns."""
        ...

    def table_function(self, name: Name, used: Used) -> Outputs:
        """Return the columns of a table-valued function."""
        ...

    def scalar_function(self, name: Name, used: Used) -> Value:
        """Return the result of a scalar function."""
        ...


class Relations(Objects, Protocol):
    """Everything a query may name, also the variables of the object around it."""

    def variable(self, name: str) -> Value:
        """Return a parameter or variable."""
        ...


@dataclass(slots=True)
class Source:
    """A table, view or subquery in `FROM`. `label` names the base table, if it is one."""

    alias: str
    outputs: Outputs
    label: str | None = None
    nullable: bool = False

    def find(self, name: str) -> Output | None:
        """Return a column by name, in any case."""
        wanted = name.lower()
        return next((item for item in self.outputs or () if item.name.lower() == wanted), None)


@dataclass
class Scope:
    """The names that one query sees."""

    reader: Reader
    ctes: Ctes
    outer: Sequence[Scope] = ()
    sources: list[Source] = field(default_factory=list)

    def column(self, node: exp.Column) -> Value:
        """Return a column, and remember that its table is used."""
        found = self._find(node.name, node.table)
        if found is not None:
            return found
        self.reader.used.note(f"Column `{written(node)}` cannot be placed.")
        return UNKNOWN

    def _find(self, name: str, table: str) -> Value | None:
        sources = [s for s in self.sources if not table or s.alias.lower() == table.lower()]
        matches = [(source, found) for source in sources if (found := source.find(name))]
        if matches:
            source, found = matches[0]
            self._use(source, found.name)
            return Value(found.value.type, found.value.nullable or source.nullable)
        blank = [source for source in sources if source.outputs is None]
        if len(blank) == 1:
            self._use(blank[0], name)
            return UNKNOWN
        for scope in self.outer[:1]:
            return scope._find(name, table)
        return None

    def _use(self, source: Source, name: str) -> None:
        if source.label:
            self.reader.used.columns.add((source.label, name))

    def variable(self, name: str) -> Value:
        """Return a parameter or variable."""
        return self.reader.relations.variable(name)

    def function(self, node: exp.Expr) -> Value:
        """Return the result of a function that is not built in."""
        named = function_name(node)
        if named is None or not named[0].schema:
            return UNKNOWN  # a built-in function without a rule
        name, call = named
        if name.name.lower() in METHODS:
            wanted = call.expressions[-1].name if name.name.lower() == "value" else ""
            return Value(read_type(wanted))
        return self.reader.relations.scalar_function(named[0], self.reader.used)

    def query(self, node: exp.Expr) -> Value:
        """Return the first column of a subquery."""
        outputs = self.reader.query(node, self.ctes, (self, *self.outer))
        return outputs[0].value if outputs else UNKNOWN

    def visit(self, node: exp.Expr, aliases: frozenset[str] = frozenset()) -> None:
        """Note every column, function and subquery below a node."""
        if isinstance(node, (*QUERY, exp.Subquery)):
            self.query(node)
            return
        if isinstance(node, exp.Column):
            if isinstance(node.this, exp.Star):
                return
            if node.table or node.name.lower() not in aliases:
                self.column(node)
            return
        named = function_name(node)
        if named is not None:
            name, call = named
            if name.schema:
                self.function(node)
            skip = 1 if not name.schema and name.name.lower() in DATE_PARTS else 0
            for item in call.expressions[skip:]:
                self.visit(item, aliases)
            return
        for child in node.iter_expressions():
            self.visit(child, aliases)


@dataclass
class Reader:
    """Reads the queries of one object."""

    relations: Relations
    used: Used

    def query(self, node: exp.Expr, ctes: Ctes, outer: Sequence[Scope] = ()) -> Outputs:
        """Return the columns of a query, and note what it uses."""
        ctes = self.common(node, ctes, outer)
        if isinstance(node, exp.Subquery):
            return self.query(node.this, ctes, outer)
        if isinstance(node, exp.SetOperation):
            return self._set_operation(node, ctes, outer)
        if isinstance(node, exp.Select):
            return self._select(node, ctes, outer)
        if isinstance(node, exp.Values):
            return self._values(Scope(self, ctes, outer), node)
        self.used.note(f"`{written(node)}` cannot be read as a query.", partial=True)
        return None

    def common(self, node: exp.Expr, ctes: Ctes, outer: Sequence[Scope] = ()) -> Ctes:
        """Return the common table expressions that a statement sees."""
        clause = node.args.get("with_")
        if clause is None:
            return ctes
        known = dict(ctes)
        for cte in clause.expressions:
            name, body = cte.alias.lower(), cte.this
            if isinstance(body, exp.SetOperation) and any(
                table.name.lower() == name for table in body.find_all(exp.Table)
            ):
                first = self.query(body.this, known, outer)
                known[name] = _renamed(_optional(first), cte)
            known[name] = _renamed(self.query(body, known, outer), cte)
        return known

    def _set_operation(self, node: exp.SetOperation, ctes: Ctes, outer: Sequence[Scope]) -> Outputs:
        left, right = (self.query(side, ctes, outer) for side in (node.this, node.expression))
        if left is None or right is None or len(left) != len(right):
            return left
        columns = []
        for one, two in zip(left, right, strict=True):
            nodes = [item.node or exp.Column(this=item.name) for item in (one, two)]
            value = merged(nodes, [one.value, two.value])
            if isinstance(node, exp.Except):
                value = Value(value.type, one.value.nullable)
            elif isinstance(node, exp.Intersect):
                value = Value(value.type, one.value.nullable and two.value.nullable)
            columns.append(Output(one.name, value))
        return tuple(columns)

    def _select(self, node: exp.Select, ctes: Ctes, outer: Sequence[Scope]) -> Outputs:
        scope = self.scope(node, ctes, outer)
        outputs: list[Output] | None = []
        for item in node.expressions:
            star = _star(item)
            if star is not None:
                wide = self._expand(scope, star)
                outputs = None if outputs is None or wide is None else [*outputs, *wide]
                continue
            scope.visit(item)
            if outputs is not None:
                outputs.append(_project(item, scope))
        aliases = frozenset(
            item.alias.lower() for item in node.expressions if isinstance(item, exp.Alias)
        )
        for key, value in node.args.items():
            if key in ("expressions", "from_", "joins", "with_", "into", "hint", "options", "for_"):
                continue
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, exp.Expr):
                    scope.visit(child, aliases if key == "order" else frozenset())
        if _as_text(node) is not None:
            return (Output(NO_NAME, Value(_as_text(node))),)
        if outputs is None:
            return None
        return _optional(tuple(outputs)) if _has_subtotals(node) else tuple(outputs)

    def scope(self, node: exp.Expr, ctes: Ctes, outer: Sequence[Scope] = ()) -> Scope:
        """Return the scope that the `FROM` and `JOIN` of a statement open."""
        scope = Scope(self, ctes, outer)
        clause = node.args.get("from_")
        if clause is not None:
            self.add(scope, clause.this)
        for join in node.args.get("joins") or ():
            self.join(scope, join)
        return scope

    def join(self, scope: Scope, join: exp.Join) -> None:
        """Add the right side of a join, and note which side may be missing."""
        side = (join.side or "").upper()
        if side in ("RIGHT", "FULL"):
            scope.sources = [replace(source, nullable=True) for source in scope.sources]
        self.add(scope, join.this, optional=side in ("LEFT", "FULL"))
        condition = join.args.get("on")
        if condition is not None:
            scope.visit(condition)

    def add(self, scope: Scope, node: exp.Expr, *, optional: bool = False) -> None:
        """Add one source with the joins that are nested in it."""
        inside = Scope(self, scope.ctes, (scope, *scope.outer))
        if _is_group(node):
            self.add(inside, node.this)
        else:
            inside.sources.append(self._source(scope, node))
        if node.args.get("pivots"):
            inside.sources = [self._pivot(inside, node)]
        for join in node.args.get("joins") or ():
            self.join(inside, join)
        scope.sources += [
            replace(source, nullable=source.nullable or optional) for source in inside.sources
        ]

    def _source(self, scope: Scope, node: exp.Expr) -> Source:
        alias = node.alias_or_name
        if isinstance(node, exp.Lateral):  # APPLY
            optional = not node.args.get("cross_apply")
            named = function_name(node.this)
            if named is None:
                # It sees the sources on its left.
                found = self.query(node.this, scope.ctes, (scope, *scope.outer))
            else:
                for item in named[1].expressions:
                    scope.visit(item)
                found = self.relations.table_function(named[0], self.used)
            return Source(alias, _renamed(found, node), nullable=optional)
        if isinstance(node, exp.Subquery | exp.Select | exp.SetOperation | exp.Values):
            return Source(alias, _renamed(self.query(node, scope.ctes, scope.outer), node))
        if isinstance(node, exp.Table):
            return self._table(scope, node, alias)
        self.used.note(f"The source `{written(node)}` cannot be read.", partial=True)
        return Source(alias, None)

    def _table(self, scope: Scope, node: exp.Table, alias: str) -> Source:
        name = name_of(node)
        node.meta["followed"] = True
        if isinstance(node.this, exp.Anonymous):
            arguments = node.this.expressions
            if name.name.lower() in FULL_TEXT and arguments:
                parts = [part.name for part in arguments[0].parts]
                self.relations.relation(Name.of(parts), self.used)
                return Source(alias, None)  # KEY and RANK are no columns of the table
            for item in arguments:
                if name.name.lower() not in REMOTE_FUNCTIONS:
                    scope.visit(item)
            return Source(alias, _renamed(self.relations.table_function(name, self.used), node))
        if not name.name:  # OPENJSON, whose columns stand in a WITH clause
            for item in node.this.iter_expressions():
                scope.visit(item)
            self.used.note(f"The source `{written(node)}` cannot be read.")
            return Source(alias, None)
        if not name.schema and name.name.lower() in scope.ctes:
            return Source(alias, scope.ctes[name.name.lower()])
        label, outputs = self.relations.relation(name, self.used)
        return Source(alias if node.alias else name.name, outputs, label)

    def _pivot(self, inside: Scope, node: exp.Expr) -> Source:
        """The columns of a pivot come from data, so only what it reads is noted."""
        alias = node.alias_or_name
        for pivot in node.args["pivots"]:
            for item in pivot.expressions:
                inside.visit(item)
            for item in pivot.args.get("fields") or ():
                inside.visit(item.this)
            self.used.note("PIVOT or UNPIVOT: check the columns by hand.")
            alias = pivot.alias or alias
        return Source(alias, None, nullable=True)

    def _values(self, scope: Scope, node: exp.Values) -> Outputs:
        rows = [
            item.expressions if isinstance(item, exp.Tuple) else [item] for item in node.expressions
        ]
        for row in rows:
            for item in row:
                scope.visit(item)
        if not rows or len({len(row) for row in rows}) != 1:
            return None
        return tuple(
            Output("", merged(column, [infer(item, scope) for item in column]))
            for column in map(list, zip(*rows, strict=True))
        )

    def _expand(self, scope: Scope, table: str) -> Outputs:
        """Return the columns of `*` or `alias.*`."""
        found: list[Output] = []
        for source in scope.sources:
            if table and source.alias.lower() != table.lower():
                continue
            if source.outputs is None:
                self.used.note("`*` takes columns from a source that is not known.")
                return None
            for item in source.outputs:
                value = scope._find(item.name, source.alias) if item.name else item.value
                found.append(Output(item.name, value or UNKNOWN))
        return tuple(found)


def _is_group(node: exp.Expr) -> bool:
    """Tell whether this is `(a JOIN b ON ...)`, whose tables keep their names outside.

    It is no query. A query in parentheses always has an alias.
    """
    return (
        isinstance(node, exp.Subquery)
        and not node.alias
        and isinstance(node.this, exp.Table | exp.Subquery)
    )


def _star(node: exp.Expr) -> str | None:
    """Return the table in front of `*`, an empty text for a plain one, or None."""
    if isinstance(node, exp.Star):
        return ""
    return node.table if isinstance(node, exp.Column) and isinstance(node.this, exp.Star) else None


def is_assignment(node: exp.Expr) -> bool:
    """Tell whether a projection sets a variable: `SELECT @a = 1`."""
    return isinstance(node, exp.EQ) and isinstance(node.this, exp.Parameter)


def _project(node: exp.Expr, scope: Scope) -> Output:
    name = node.alias_or_name if isinstance(node, exp.Alias | exp.Column) else NO_NAME
    inner = node.this if isinstance(node, exp.Alias) else node
    if isinstance(node, exp.EQ):  # SELECT 'name' = value
        name, inner = node.this.name or NO_NAME, node.expression
    value = Value(INT) if is_null(inner) else infer(inner, scope)
    return Output(name or NO_NAME, value, inner)


def _as_text(node: exp.Select) -> SqlType | None:
    """Return the type of the one value that `FOR XML` or `FOR JSON` makes of all rows."""
    clause = node.args.get("for_")
    if clause is None or clause.args.get("kind") not in ("XML", "JSON"):
        return None
    typed = any(option.name.upper() == "TYPE" for option in clause.expressions)
    return read_type("xml" if typed else "nvarchar(max)")


def _has_subtotals(node: exp.Select) -> bool:
    """Tell whether `ROLLUP`, `CUBE` or `GROUPING SETS` adds rows with empty keys."""
    group = node.args.get("group")
    return group is not None and group.find(exp.Rollup, exp.Cube, exp.GroupingSets) is not None


def _optional(outputs: Outputs) -> Outputs:
    if outputs is None:
        return None
    return tuple(Output(item.name, Value(item.value.type), item.node) for item in outputs)


def _renamed(outputs: Outputs, node: exp.Expr) -> Outputs:
    """Apply the column list of an alias: `AS x (a, b)`."""
    alias = node.args.get("alias")
    names = [item.name for item in alias.columns] if isinstance(alias, exp.TableAlias) else []
    if outputs is None or len(names) != len(outputs):
        return outputs if not names or outputs is not None else None
    return tuple(replace(item, name=name) for name, item in zip(names, outputs, strict=True))
