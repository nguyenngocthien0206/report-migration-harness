"""Translate canonical SQL to one platform through the AST (SPEC 5.6, 7.2, D-047)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import ParseError, TokenError

from harness.core.artifacts.platform import Typemap
from harness.core.sql.check import BUSINESS_TIMEZONE
from harness.core.sql.functions import BUILDERS, name_of
from harness.core.sql.parse import parse
from harness.core.sql.types import double_division, physical_types, zone_free
from harness.errors import CheckFailedError, ConfigError


def render_sql(
    text: str,
    platform: str,
    *,
    relations: Mapping[str, str] | None = None,
    business_timezone: str | None = None,
    overrides: Mapping[str, str] | None = None,
    typemap: Typemap | None = None,
    parameters: Mapping[str, tuple[str, Any]] | None = None,
) -> str:
    """Return the SQL of one dialect. `platform` is the sqlglot dialect name.

    With a typemap, casts to logical types use its physical types (SPEC 8). `parameters` gives the
    logical type and the value of other parameters, which are written as literals.
    """
    try:
        Dialect.get_or_raise(platform)
    except ValueError as error:
        raise ConfigError(f"`{platform}` is not a SQL dialect the transpiler knows.") from error
    parsed = parse(text)
    if len(parsed.statements) != 1:
        raise CheckFailedError("Only one statement can be rendered.")
    tree = parsed.statements[0].copy()
    tree = zone_free(tree)
    tree = _rewrite_aliases(tree, relations or {})
    tree = _bind_timezone(tree, business_timezone)
    tree = _bind_parameters(tree, parameters or {})
    target = _Target(platform, overrides or {}, typemap)
    tree = _translate(target.typed(tree), target)
    return tree.sql(dialect=platform, pretty=True)


def _rewrite_aliases(tree: exp.Expr, relations: Mapping[str, str]) -> exp.Expr:
    """Point every input alias to its relation. CTE names and columns stay as they are."""
    ctes = {cte.alias_or_name for cte in tree.find_all(exp.CTE)}
    for table in list(tree.find_all(exp.Table)):
        relation = relations.get(table.name)
        if relation is None or table.name in ctes or table.args.get("db"):
            continue
        replacement = exp.to_table(relation)
        replacement.set("alias", table.args.get("alias") or exp.TableAlias(this=table.this.copy()))
        table.replace(replacement)
    return tree


def _bind_timezone(tree: exp.Expr, zone: str | None) -> exp.Expr:
    """Write the business timezone as a literal, so that no binding hides it."""
    for placeholder in list(tree.find_all(exp.Placeholder)):
        if placeholder.name != BUSINESS_TIMEZONE:
            continue
        if not zone:
            raise CheckFailedError(
                "`:business_timezone` is used, but no business timezone is declared (D-047)."
            )
        placeholder.replace(exp.Literal.string(zone))
    return tree


def _bind_parameters(tree: exp.Expr, parameters: Mapping[str, tuple[str, Any]]) -> exp.Expr:
    """Write the value of each parameter as a literal of its logical type."""
    for placeholder in list(tree.find_all(exp.Placeholder)):
        if placeholder.name in parameters:
            kind, value = parameters[placeholder.name]
            placeholder.replace(_literal(kind, value))
    return tree


def _literal(kind: str, value: Any) -> exp.Expr:
    if value is None:
        return exp.Null()
    if isinstance(value, bool):
        return exp.Boolean(this=value)
    if isinstance(value, int | float):
        return exp.Literal.number(value)
    if kind in ("date", "timestamp", "time"):
        # A logical type: the typemap writes the physical one later.
        return exp.cast(exp.Literal.string(str(value)), kind)
    return exp.Literal.string(str(value))


@dataclass(frozen=True, slots=True)
class _Target:
    platform: str
    overrides: Mapping[str, str]
    typemap: Typemap | None

    def typed(self, tree: exp.Expr) -> exp.Expr:
        """Divide doubles and write physical types before any override prints its arguments."""
        tree = double_division(tree)
        if self.typemap is None:
            return tree
        return physical_types(tree, self.typemap, self.platform)


def _translate(tree: exp.Expr, target: _Target) -> exp.Expr:
    """Apply overrides, else the canonical definitions, from the innermost call outwards."""
    # A reversed pre-order walk meets every child before its parent.
    for node in reversed(list(tree.walk(bfs=False))):
        if isinstance(node, exp.Func):
            replacement = _function(node, target)
            if replacement is not node:
                node.replace(replacement)
    return tree


def _function(node: exp.Func, target: _Target) -> exp.Expr:
    name = name_of(node)
    if name in target.overrides:
        return _override(node, target.overrides[name], target.platform)
    builder = BUILDERS.get(name)
    if builder is None or not isinstance(node, exp.Anonymous):
        return node
    # A definition may call another harness function, which a platform may override.
    built = builder([arg.copy() for arg in node.expressions])
    holder = exp.Paren(this=built)
    _translate(target.typed(holder), target)
    translated: exp.Expr = holder.this
    return translated


def _override(node: exp.Func, template: str, platform: str) -> exp.Expr:
    """Fill a template of the platform with the arguments, already written in its dialect."""
    args = [arg.sql(dialect=platform) for arg in _arguments(node)]
    try:
        # `{0}`, `{1}` name one argument; `{args}` all of them, for functions with any number.
        filled = template.format(*args, args=", ".join(args))
    except (IndexError, KeyError) as error:
        raise CheckFailedError(
            f"The override `{template}` does not fit {len(args)} arguments."
        ) from error
    try:
        parsed = sqlglot.parse_one(filled, read=platform)
    except (ParseError, TokenError) as error:
        raise ConfigError(f"The override `{template}` is not {platform} SQL: {error}") from error
    # Kept as written: the transpiler would translate it again, which the override corrects.
    kept = exp.Var(this=filled.strip())
    atomic = isinstance(parsed, exp.Func | exp.Paren | exp.Column | exp.Literal | exp.Cast)
    return kept if atomic else exp.Paren(this=kept)


def _arguments(node: exp.Func) -> list[exp.Expr]:
    """Return the arguments in the order they were written."""
    if isinstance(node, exp.Anonymous):
        return list(node.expressions)
    values = [node.args.get(key) for key in node.arg_types]
    flat: list[exp.Expr] = []
    for value in values:
        if isinstance(value, list):
            flat.extend(value)
        elif isinstance(value, exp.Expr):
            flat.append(value)
    return flat
