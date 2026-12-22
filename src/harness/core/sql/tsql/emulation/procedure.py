"""One T-SQL SELECT from a view, a simple procedure or a reviewed `emulation.sql` (SPEC 6.6).

A procedure is emulated without `emulation.sql` only when it is one result query after scalar
variables: `DECLARE`, `SET @v = ...`, `SELECT @v = ...` and `SET` options. Each variable is
replaced by its expression, cast to its declared type, so the query reads as one statement.
Anything else (temp tables, loops, writes, several results) needs a reviewed `emulation.sql`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from sqlglot import exp

from harness.core.sql.tsql import Definition, Statement, read_scripts, split_statements
from harness.core.sql.tsql.emulation.rewrite import HELP
from harness.core.sql.tsql.facts import name_of
from harness.core.sql.tsql.parser import parse, text_of
from harness.core.sql.tsql.types import read_type
from harness.errors import ConfigError

# `SET` options that do not change a result of the demo queries.
OPTIONS = frozenset({"NOCOUNT", "ANSI_NULLS", "QUOTED_IDENTIFIER", "ANSI_WARNINGS", "ARITHABORT"})
QUIET = frozenset({"BEGIN", "END", "RETURN"})


def query_of(text: str, kind: str, values: Mapping[str, exp.Expr], label: str) -> exp.Expr:
    """Return the result query of a definition, with parameters replaced by `values`.

    `kind` is `view`, `procedure` or `emulation`; `values` maps a parameter name, in lower case
    and without `@`, to its literal. `label` names the file in messages.
    """
    if kind == "emulation":
        return _emulation(text, values, label)
    scripts = read_scripts(Definition("", text))
    if len(scripts) != 1:
        raise ConfigError(f"{label} must define one object, not {len(scripts)}.")
    script, _ = next(iter(scripts.values()))
    body = text_of(list(script.tokens), script.text)
    if script.kind == "view":
        return _single(split_statements(body), label, values)
    if script.kind != "procedure":
        raise ConfigError(f"{label} is a {script.kind}; only views and procedures are emulated.")
    return _procedure(split_statements(body), values, label)


def _emulation(text: str, values: Mapping[str, exp.Expr], label: str) -> exp.Expr:
    problem = emulation_problem(text)
    if problem is not None:
        raise ConfigError(f"{label}: {problem} (LGC-001).")
    return _single(split_statements(text), label, values)


def emulation_problem(text: str) -> str | None:
    """Say why a reviewed emulation is not exactly one SELECT, or None when it is (LGC-001)."""
    statements = [item for item in split_statements(text) if item.kind not in QUIET]
    kinds = [item.kind for item in statements]
    if kinds != ["SELECT"]:
        return f"it must be exactly one SELECT, but it holds: {', '.join(kinds) or 'nothing'}"
    tree = parse(statements[0].text)
    if tree is None:
        return "its SELECT cannot be read"
    if tree.args.get("into") is not None:
        return "`SELECT ... INTO` writes a table; write a CTE instead"
    temporary = sorted(_temps(tree))
    if temporary:
        return f"it reads the temp table `{temporary[0]}`; write a CTE instead"
    return None


def _temps(tree: exp.Expr) -> set[str]:
    return {
        name_of(table).name
        for table in tree.find_all(exp.Table)
        if name_of(table).name.startswith("#")
    }


def _single(
    statements: Sequence[Statement], label: str, values: Mapping[str, exp.Expr]
) -> exp.Expr:
    queries = [item for item in statements if item.kind not in QUIET]
    if len(queries) != 1 or queries[0].kind != "SELECT":
        raise ConfigError(f"{label} does not hold one SELECT.")
    tree = _tree(queries[0], label)
    if tree.args.get("into") is not None:
        raise ConfigError(f"{label}: `SELECT ... INTO` writes a table. {HELP}")
    return _replace(tree, values, label)


def _tree(statement: Statement, label: str) -> exp.Expr:
    tree = parse(statement.text)
    if tree is None:
        raise ConfigError(f"{label}, line {statement.line}: the statement cannot be read.")
    return tree


def _procedure(
    statements: Sequence[Statement], parameters: Mapping[str, exp.Expr], label: str
) -> exp.Expr:
    known: dict[str, exp.Expr] = dict(parameters)
    declared: dict[str, exp.DataType] = {}
    result: exp.Expr | None = None
    for statement in statements:
        if statement.kind in QUIET:
            continue
        if statement.in_loop or statement.arms or statement.in_catch:
            raise ConfigError(f"{label}, line {statement.line}: control flow. {HELP}")
        if result is not None:
            raise ConfigError(
                f"{label}, line {statement.line}: a statement after the result. {HELP}"
            )
        tree = _tree(statement, label)
        if statement.kind == "DECLARE" and isinstance(tree, exp.Declare):
            _declare(tree, known, declared, label, statement.line)
        elif statement.kind == "SET" and isinstance(tree, exp.Set):
            _set(tree, known, declared, label, statement.line)
        elif statement.kind == "SELECT" and isinstance(tree, exp.Select) and _assigns(tree):
            if tree.args.get("from_") is not None:
                raise ConfigError(
                    f"{label}, line {statement.line}: a variable is set from a query. {HELP}"
                )
            for item in tree.expressions:
                _assign(item, known, declared, label, statement.line)
        elif statement.kind == "SELECT" and isinstance(tree, exp.Select | exp.SetOperation):
            if tree.args.get("into") is not None:
                raise ConfigError(f"{label}, line {statement.line}: `SELECT ... INTO`. {HELP}")
            result = _replace(tree, known, label)
        else:
            raise ConfigError(f"{label}, line {statement.line}: `{statement.kind}`. {HELP}")
    if result is None:
        raise ConfigError(f"{label} returns no result.")
    return result


def _assigns(tree: exp.Select) -> bool:
    return bool(tree.expressions) and all(
        isinstance(item, exp.EQ) and isinstance(item.this, exp.Parameter)
        for item in tree.expressions
    )


def _declare(
    tree: exp.Declare,
    known: dict[str, exp.Expr],
    declared: dict[str, exp.DataType],
    label: str,
    line: int,
) -> None:
    for item in tree.expressions:
        kind = item.args.get("kind")
        if not isinstance(kind, exp.DataType) or read_type(kind.sql(dialect="tsql")) is None:
            raise ConfigError(f"{label}, line {line}: a table variable or unknown type. {HELP}")
        for variable in item.this:
            name = variable.name.lower()
            declared[name] = kind
            default = item.args.get("default")
            known[name] = (
                exp.Cast(this=_replace(default.copy(), known, label), to=kind.copy())
                if isinstance(default, exp.Expr)
                else exp.Cast(this=exp.Null(), to=kind.copy())
            )


def _set(
    tree: exp.Set,
    known: dict[str, exp.Expr],
    declared: dict[str, exp.DataType],
    label: str,
    line: int,
) -> None:
    for item in tree.expressions:
        equal = item.this if isinstance(item, exp.SetItem) else None
        if isinstance(equal, exp.EQ) and isinstance(equal.this, exp.Column):
            if equal.this.name.upper() in OPTIONS:
                continue
            raise ConfigError(f"{label}, line {line}: `SET {equal.this.name}`. {HELP}")
        if not isinstance(equal, exp.EQ):
            raise ConfigError(f"{label}, line {line}: this `SET` cannot be read. {HELP}")
        _assign(equal, known, declared, label, line)


def _assign(
    item: exp.Expr,
    known: dict[str, exp.Expr],
    declared: dict[str, exp.DataType],
    label: str,
    line: int,
) -> None:
    if not isinstance(item, exp.EQ) or not isinstance(item.this, exp.Parameter):
        raise ConfigError(f"{label}, line {line}: this assignment cannot be read. {HELP}")
    name = item.this.name.lower()
    if name not in declared:
        raise ConfigError(f"{label}, line {line}: `@{item.this.name}` is not declared.")
    value = _replace(item.expression.copy(), known, label)
    known[name] = exp.Cast(this=exp.Paren(this=value), to=declared[name].copy())


def _replace(tree: exp.Expr, values: Mapping[str, exp.Expr], label: str) -> exp.Expr:
    """Put the value of every variable and parameter in its place."""
    for node in list(tree.find_all(exp.Parameter)):
        if isinstance(node.this, exp.Parameter) or isinstance(node.parent, exp.Parameter):
            continue  # `@@ROWCOUNT` and other server variables
        name = node.name.lower()
        if name not in values:
            raise ConfigError(f"{label}: `@{node.name}` has no value. {HELP}")
        replacement = exp.Paren(this=values[name].copy())
        if node is tree:
            return replacement
        node.replace(replacement)
    for call in tree.find_all(exp.Dot):
        if isinstance(call.expression, exp.Anonymous):
            raise ConfigError(f"{label}: `{call.sql(dialect='tsql')}` calls a function. {HELP}")
    return tree
