"""NEU-002: canonical SQL uses only catalog functions and input aliases (SPEC 7.1, 7.3)."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

from pydantic import TypeAdapter, ValidationError
from sqlglot import exp
from sqlglot.tokens import TokenType

from harness.core.artifacts.base import TimeZone
from harness.core.artifacts.platform import CanonicalFunction
from harness.core.naming import snake
from harness.core.sql.functions import BUILDERS, name_of
from harness.core.sql.parse import Parsed, calls, cast_types, line_of, parse, typed_literals
from harness.core.sql.syntax import syntax_problems
from harness.errors import CheckFailedError
from harness.interfaces import Finding

RULE = "NEU-002"
BUSINESS_TIMEZONE = "business_timezone"  # reserved parameter (D-047)
UNKNOWN_MEMBER = "unknown_member"  # reserved parameter: the key of a missing member (Q-095)
TYPES = ("string", "integer", "number", "boolean", "date", "timestamp")
NAME = re.compile(r"[a-z_][a-z0-9_]*\Z")
# A type as `cast_types` writes it: a logical type, `number` with precision and scale.
CAST_TYPE = re.compile(rf"(?:{'|'.join(TYPES)}|number\(\d+(?:,\d+)?\))")
TEMPLATING = re.compile(r"\{\{|\{%|\$\{")
CLOCKS = (
    TokenType.CURRENT_DATE,
    TokenType.CURRENT_DATETIME,
    TokenType.CURRENT_TIME,
    TokenType.CURRENT_TIMESTAMP,
    TokenType.LOCALTIME,
    TokenType.LOCALTIMESTAMP,
)
# Argument counts of catalog functions that the harness does not build itself.
MANY = 1000
ARITY = {
    **dict.fromkeys(("abs", "trim", "lower", "upper"), (1, 1)),
    **dict.fromkeys(("round", "round_half_even", "nullif"), (2, 2)),
    **dict.fromkeys(("coalesce", "concat"), (1, MANY)),
    **dict.fromkeys(("greatest", "least"), (2, MANY)),
    "substring": (3, 3),
}
ZONED = frozenset({"to_local", "to_utc"})
ZONE: TypeAdapter[str] = TypeAdapter(TimeZone)
PARAMETER_HINT = "Pass the value as a `:parameter` of the transform."
# Vendor functions -> what to write instead.
HINTS = {
    **dict.fromkeys(("ifnull", "nvl", "isnull", "nvl2"), "Use `coalesce`."),
    **dict.fromkeys(
        ("getdate", "now", "current_timestamp", "current_date", "sysdatetime", "today"),
        PARAMETER_HINT,
    ),
    **dict.fromkeys(("rand", "random", "uuid", "newid"), "Canonical SQL is deterministic."),
    **dict.fromkeys(("date_add_days", "add_months"), "Use `date_add`."),
    **dict.fromkeys(
        ("dateadd", "timestampadd"), "Use `date_add`, or `timestamp_add` to keep the time."
    ),
    **dict.fromkeys(("datediff", "timestampdiff", "months_between"), "Use `date_diff`."),
    **dict.fromkeys(
        ("date_format", "strftime", "to_char", "format", "format_date", "formatdatetime"),
        "Use `format_year_month`, or ask for a canonical function.",
    ),
    **dict.fromkeys(
        ("convert_timezone", "from_utc_timestamp", "totimezone", "switchoffset"),
        "Use `to_local` or `to_utc`.",
    ),
    "to_utc_timestamp": "Use `to_utc`.",
    "iif": "Use `case when ... then ... else ... end`.",
    "iff": "Use `case when ... then ... else ... end`.",
    "if": "Use `case when ... then ... else ... end`.",
    "len": "Ask for a canonical function: none measures text yet.",
    "ref": "Use the input alias of the transform.",
    "source": "Use the input alias of the transform.",
    "try_divide": "Use `safe_divide`.",
    "div0": "Use `safe_divide`.",
    "weekofyear": "Use `week_of_year`.",
    "isoweek": "Use `week_of_year`.",
    "round_even": "Use `round_half_even`.",
    "bround": "Use `round_half_even`.",
    "sha2": "Use `surrogate_key`.",
    "sha256": "Use `surrogate_key`.",
    "md5": "Use `surrogate_key`.",
}


@dataclass(frozen=True, slots=True)
class SqlContext:
    """What a canonical SQL file may use: the transform around it and the project."""

    path: str
    layer: str
    aliases: frozenset[str]
    parameters: frozenset[str]
    functions: Mapping[str, CanonicalFunction]
    enabled: tuple[str, ...] = ()
    business_timezone: str | None = None
    unknown_member: bool = False
    # Logical type of each input column by name, from the input contracts.
    columns: Mapping[str, str] = field(default_factory=dict)


def check_sql(text: str, context: SqlContext) -> list[Finding]:
    """Return every NEU-002 finding of one canonical SQL text, in line order."""
    found = [*_templating(text, context), *_reserved(context)]
    try:
        parsed = parse(text)
    except CheckFailedError as error:
        found.append(_finding(context, None, str(error), "Fix the syntax first."))
    else:
        found.extend([*_text_findings(parsed, context), *_tree_findings(parsed, context)])
    unique = {(f.location, f.message): f for f in found}
    return sorted(unique.values(), key=lambda f: (_line(f.location), f.message))


def _line(location: str) -> int:
    tail = location.rpartition(":")[2]
    return int(tail) if tail.isdigit() else 0


def _finding(context: SqlContext, line: int | None, message: str, hint: str) -> Finding:
    location = f"{context.path}:{line}" if line else context.path
    return Finding(rule=RULE, severity="error", message=message, hint=hint, location=location)


def _templating(text: str, context: SqlContext) -> Iterator[Finding]:
    """Templating breaks parsing, so it is found on the text, line by line."""
    for number, text_line in enumerate(text.splitlines(), 1):
        if TEMPLATING.search(text_line):
            message = "Tool templating is not canonical SQL."
            yield _finding(context, number, message, "Use input aliases and `:parameters`.")


def _text_findings(parsed: Parsed, context: SqlContext) -> Iterator[Finding]:
    """Checks on what was written: function names, types, clocks."""
    for call in calls(parsed.tokens):
        known = context.functions.get(call.name)
        if known is None:
            hint = HINTS.get(call.name, "Use a function of `platforms/_canonical/functions.yaml`.")
            message = f"`{call.name}` is not a canonical function."
            yield _finding(context, call.line, message, hint)
            continue
        blocked = sorted(set(known.unsupported_on) & set(context.enabled))
        if blocked:
            message = f"`{call.name}` does not work on {', '.join(blocked)}, which is enabled."
            hint = "Use another function, or disable that platform in `harness.yaml`."
            yield _finding(context, call.line, message, hint)
    for cast in [*cast_types(parsed.tokens), *typed_literals(parsed.tokens)]:
        if not CAST_TYPE.fullmatch(cast.name):
            message = f"`{cast.name}` is not an ODCS logical type."
            hint = f"Use one of: {', '.join(TYPES)}; only `number(p, s)` takes a size."
            yield _finding(context, cast.line, message, hint)
    for token in parsed.tokens:
        if token.token_type in CLOCKS:
            message = f"`{token.text.lower()}` makes the result depend on the clock."
            yield _finding(context, token.line, message, PARAMETER_HINT)
        elif token.token_type == TokenType.DCOLON:
            message = "`::` is not canonical SQL."
            yield _finding(context, token.line, message, "Write `cast(x as type)`.")


def _tree_findings(parsed: Parsed, context: SqlContext) -> Iterator[Finding]:
    """Checks on the statement: one query, its tables, identifiers, stars, limits, parameters."""
    if len(parsed.statements) != 1:
        message = f"A file holds one statement, not {len(parsed.statements)}."
        yield _finding(context, None, message, "Use CTEs to combine steps.")
    for statement in parsed.statements:
        if not isinstance(statement, exp.Query):
            message = "Only a SELECT is canonical SQL. DDL and DML are written by bindings."
            yield _finding(context, line_of(statement), message, "Write a single SELECT.")
            continue
        yield from _tables(statement, context)
        yield from _identifiers(statement, context)
        yield from _stars(statement, context)
        yield from _limits(statement, context)
        yield from _parameters(statement, context)
        yield from _arguments(statement, context)
        known = {*context.functions, *(call.name for call in calls(parsed.tokens))}
        for line, message, hint in syntax_problems(statement, context.columns, known):
            yield _finding(context, line, message, hint)


def _tables(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    ctes = {cte.alias_or_name for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        name = table.name
        if not name:
            continue
        known = ", ".join(sorted(context.aliases)) or "none"
        if table.args.get("db") or table.args.get("catalog"):
            message = f"`{table.sql()}` names a physical table."
            yield _finding(context, line_of(table), message, f"Use an input alias: {known}.")
        elif name not in ctes and name not in context.aliases:
            message = f"`{name}` is neither an input alias nor a CTE."
            yield _finding(context, line_of(table), message, f"Use an input alias: {known}.")


def _identifiers(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    for identifier in query.find_all(exp.Identifier):
        name, line = identifier.name, identifier.meta.get("line")
        if identifier.quoted:
            message = f"`{name}` is quoted."
            yield _finding(context, line, message, "Identifiers are unquoted snake_case.")
        elif not NAME.match(name):
            message = f"`{name}` is not lowercase snake_case."
            yield _finding(context, line, message, f"Write `{snake(name)}`.")


def _stars(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    if context.layer == "staging":
        return
    for select in query.find_all(exp.Select):
        for item in select.expressions:
            if isinstance(item, exp.Star) or (
                isinstance(item, exp.Column) and isinstance(item.this, exp.Star)
            ):
                message = "`select *` is allowed in staging only."
                yield _finding(context, line_of(select), message, "List the columns.")


def _limits(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    """`order by` and `limit` belong to the final select (SPEC 7.1); windows order their rows."""
    for limit in query.find_all(exp.Limit):
        if limit.parent is not query:
            message = "`limit` is allowed in the final select only."
            hint = "Use `row_number()` in a CTE and filter on it."
            yield _finding(context, line_of(limit.parent or limit), message, hint)
    for order in query.find_all(exp.Order):
        if order.parent is not query and not isinstance(order.parent, exp.Window):
            message = "`order by` is allowed in the final select only."
            hint = "Rows of a CTE or subquery have no order; order the final select."
            yield _finding(context, line_of(order), message, hint)


def _arguments(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    """Catalog functions check their arguments: count, units, time zones."""
    hint = "See its signature in `platforms/_canonical/functions.yaml`."
    for call in query.find_all(exp.Func):
        name = name_of(call)
        if name not in context.functions:
            continue
        builder = BUILDERS.get(name)
        if builder is not None and isinstance(call, exp.Anonymous):
            try:
                builder([arg.copy() for arg in call.expressions])
            except CheckFailedError as error:
                yield _finding(context, line_of(call), str(error), hint)
            if name in ZONED and len(call.expressions) == 2:
                yield from _zone(call.expressions[1], context)
        elif name in ARITY:
            count = _count(call)
            low, high = ARITY[name]
            if not low <= count <= high:
                message = f"`{name}` takes {_counted(low, high)} arguments, not {count}."
                yield _finding(context, line_of(call), message, hint)
        if isinstance(call, exp.Substring) and not _positions(call):
            message = "`substring` starts at 1 or later and takes a length of 0 or more."
            yield _finding(context, line_of(call), message, hint)


def _positions(call: exp.Substring) -> bool:
    """Platforms disagree about a start before the text and a negative length (Q-035)."""
    for argument, lowest in ((call.args.get("start"), 1), (call.args.get("length"), 0)):
        if isinstance(argument, exp.Paren):
            argument = argument.unnest()
        if isinstance(argument, exp.Neg):
            return False
        if isinstance(argument, exp.Literal) and argument.is_int and int(argument.name) < lowest:
            return False
    return True


def _count(call: exp.Func) -> int:
    """Number of arguments of a call; an anonymous call keeps its name in `this`."""
    if isinstance(call, exp.Anonymous):
        return len(call.expressions)
    return sum(len(v) if isinstance(v, list) else 1 for v in call.args.values() if v)


def _counted(low: int, high: int) -> str:
    return str(low) if low == high else f"at least {low}" if high > 99 else f"{low} to {high}"


def _zone(argument: exp.Expr, context: SqlContext) -> Iterator[Finding]:
    if isinstance(argument, exp.Literal) and argument.is_string:
        try:
            ZONE.validate_python(argument.name)
        except ValidationError:
            message = f"'{argument.name}' is not an IANA time zone."
            yield _finding(
                context, line_of(argument), message, "Write a name such as 'Asia/Ho_Chi_Minh'."
            )


def _reserved(context: SqlContext) -> Iterator[Finding]:
    if BUSINESS_TIMEZONE in context.parameters:
        message = "`business_timezone` is reserved, so the transform may not declare it."
        hint = (
            "Remove it from `parameters`; `harness.businessTimezone` of the output contract"
            " sets it (D-047)."
        )
        yield _finding(context, None, message, hint)
    if UNKNOWN_MEMBER in context.parameters:
        message = "`unknown_member` is reserved, so the transform may not declare it."
        hint = "Remove it from `parameters`; the field `unknown_member` of the spec sets it."
        yield _finding(context, None, message, hint)


def _parameters(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    for placeholder in query.find_all(exp.Placeholder):
        name = placeholder.name
        line = line_of(placeholder.parent or placeholder)
        if not name:
            message = "Parameters have names."
            yield _finding(context, line, message, "Write `:name` and declare it.")
        elif name == BUSINESS_TIMEZONE:
            if not context.business_timezone:
                message = "`:business_timezone` is used, but the output contract declares none."
                hint = (
                    "Add `harness.businessTimezone` to the output contract (D-047)."
                    if context.layer == "mart"
                    else "Only marts declare a business timezone (D-047); write the zone as text."
                )
                yield _finding(context, line, message, hint)
        elif name == UNKNOWN_MEMBER:
            if not context.unknown_member:
                message = "`:unknown_member` is used, but the transform declares none."
                hint = "Set the field `unknown_member` of the transform spec (TRF-007)."
                yield _finding(context, line, message, hint)
        elif name not in context.parameters:
            message = f"`:{name}` is not a parameter of the transform."
            yield _finding(context, line, message, "Declare it under `parameters`.")
