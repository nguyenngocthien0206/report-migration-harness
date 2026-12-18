"""NEU-002: canonical SQL uses only catalog functions and input aliases (SPEC 7.1, 7.3)."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from sqlglot import exp
from sqlglot.tokens import TokenType

from harness.core.artifacts.platform import CanonicalFunction
from harness.core.sql.functions import BUILDERS, name_of
from harness.core.sql.parse import Parsed, calls, cast_types, line_of, parse
from harness.errors import CheckFailedError
from harness.interfaces import Finding

RULE = "NEU-002"
BUSINESS_TIMEZONE = "business_timezone"  # reserved parameter (D-047)
TYPES = ("string", "integer", "number", "boolean", "date", "timestamp")
NAME = re.compile(r"[a-z_][a-z0-9_]*\Z")
TEMPLATING = re.compile(r"\{\{|\{%|\$\{")
CLOCKS = (TokenType.CURRENT_DATE, TokenType.CURRENT_TIMESTAMP, TokenType.CURRENT_TIME)
PARAMETER_HINT = "Pass the value as a `:parameter` of the transform."
# Vendor functions -> what to write instead.
HINTS = {
    **dict.fromkeys(("ifnull", "nvl", "isnull", "nvl2"), "Use `coalesce`."),
    **dict.fromkeys(
        ("getdate", "now", "current_timestamp", "current_date", "sysdatetime", "today"),
        PARAMETER_HINT,
    ),
    **dict.fromkeys(("rand", "random", "uuid", "newid"), "Canonical SQL is deterministic."),
    **dict.fromkeys(("dateadd", "date_add_days", "timestampadd", "add_months"), "Use `date_add`."),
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
    for cast in cast_types(parsed.tokens):
        if cast.name not in TYPES:
            message = f"`{cast.name}` is not an ODCS logical type."
            yield _finding(context, cast.line, message, f"Use one of: {', '.join(TYPES)}.")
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
            yield _finding(context, line, message, f"Write `{_snake(name)}`.")


def _snake(name: str) -> str:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return re.sub(r"[^a-z0-9_]+", "_", spaced.lower()).strip("_") or "name"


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
    for limit in query.find_all(exp.Limit, exp.Fetch):
        if limit.parent is not query:
            message = "`limit` is allowed in the final select only."
            hint = "Use `row_number()` in a CTE and filter on it."
            yield _finding(context, line_of(limit.parent or limit), message, hint)


def _arguments(query: exp.Query, context: SqlContext) -> Iterator[Finding]:
    """Harness functions check their arguments, such as the unit of `date_trunc`."""
    for call in query.find_all(exp.Anonymous):
        builder = BUILDERS.get(name_of(call))
        if builder is None or name_of(call) not in context.functions:
            continue
        try:
            builder([arg.copy() for arg in call.expressions])
        except CheckFailedError as error:
            hint = "See its signature in `platforms/_canonical/functions.yaml`."
            yield _finding(context, line_of(call), str(error), hint)


def _reserved(context: SqlContext) -> Iterator[Finding]:
    if BUSINESS_TIMEZONE in context.parameters:
        message = "`business_timezone` is reserved, so the transform may not declare it."
        hint = (
            "Remove it from `parameters`; `harness.businessTimezone` of the output contract"
            " sets it (D-047)."
        )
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
                hint = "Add `harness.businessTimezone` to the output contract (D-047)."
                yield _finding(context, line, message, hint)
        elif name not in context.parameters:
            message = f"`:{name}` is not a parameter of the transform."
            yield _finding(context, line, message, "Declare it under `parameters`.")
