"""Read a scripted definition: which objects a file creates, its parameters and its body."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from harness.core.sql.tsql.facts import ModuleType, Name, Output, Parameter, ScriptType
from harness.core.sql.tsql.functions import Value
from harness.core.sql.tsql.parser import (
    closing,
    open_quote,
    parse,
    split_commas,
    text_of,
    tokenize,
    word,
)
from harness.core.sql.tsql.types import SqlType, read_type, type_of_node

KINDS: dict[str, ModuleType] = {
    "VIEW": "view",
    "PROC": "procedure",
    "PROCEDURE": "procedure",
    "FUNCTION": "function",
}


MARKS = (TokenType.HASH, TokenType.PARAMETER)


@dataclass(frozen=True, slots=True)
class Definition:
    """One scripted object. The text may hold `GO`, SET options and comments around it."""

    database: str
    text: str


@dataclass(frozen=True)
class Script:
    """The parts of a definition. `tokens` is the body, whose positions refer to `text`."""

    database: str
    schema: str
    name: str
    kind: ScriptType
    text: str
    tokens: tuple[Token, ...] = field(repr=False, default=())
    parameters: tuple[Parameter, ...] = ()
    types: dict[str, SqlType | None] = field(default_factory=dict)
    returns: Value | None = None  # scalar functions
    columns: tuple[Output, ...] | None = None  # tables, and functions with a table variable
    table_variable: str = ""
    is_cut: bool = False  # a quote or comment never ends, so the rest is not read

    @property
    def full_name(self) -> str:
        """Return database, schema and name."""
        return f"{self.database}.{self.schema}.{self.name}"


def read_scripts(definition: Definition) -> dict[str, tuple[Script, str]]:
    """Return the objects that a definition creates by full name in lower case, with their texts.

    A file may hold several objects. Then the text of each is its batch, the part between two
    `GO`. If one is created twice, for example as a stub and then with ALTER, the last one counts.
    """
    cut = open_quote(definition.text)
    text = definition.text if cut is None else definition.text[:cut]
    found: dict[str, tuple[Script, str]] = {}
    for batch, part in _batches(tokenize(text) or [], text):
        module = _module(batch)
        scripts = (
            _tables(definition.database, batch, text)
            if module is None
            else [_read_module(definition.database, batch, module, text, cut is not None)]
        )
        for script in scripts:
            if script is not None:
                found[script.full_name.lower()] = (script, part.strip() + "\n")
    if len(found) == 1:
        return {name: (script, definition.text) for name, (script, _) in found.items()}
    return found


def _read_module(
    database: str, batch: Sequence[Token], start: int, text: str, is_cut: bool
) -> Script | None:
    """Read a view, procedure or function. `start` is the position of its kind."""
    kind = KINDS[word(batch[start])]
    parts, position = read_name(batch, start + 1)
    if not parts:
        return None
    schema = parts[-2] if len(parts) > 1 and parts[-2] else "dbo"
    script = Script(database, schema, parts[-1], kind, text, is_cut=is_cut)
    if kind == "function":
        return _function(script, batch, position)
    if kind == "procedure":
        parameters, types, position = _parameters(batch, position, text)
        script = replace(script, parameters=parameters, types=types)
    names, position = _column_names(batch, position) if kind == "view" else ([], position)
    body = _after_as(batch, position)
    if kind == "view":
        batch = _without_check_option(batch)
    columns = tuple(Output(name, Value(None)) for name in names) if names else None
    return replace(script, tokens=tuple(batch[body:]), columns=columns)


def _without_check_option(tokens: Sequence[Token]) -> Sequence[Token]:
    """Drop `WITH CHECK OPTION` at the end of a view. It only limits writes."""
    end = len(tokens)
    while end and tokens[end - 1].token_type is TokenType.SEMICOLON:
        end -= 1
    words = " ".join(token.text.upper() for token in tokens[max(0, end - 3) : end])
    return tokens[: end - 3] if words == "WITH CHECK OPTION" else tokens


def other_objects(definition: Definition) -> list[str]:
    """Return the triggers and synonyms that a definition creates. They are not read."""
    if not re.search(r"\b(trigger|synonym)\b", definition.text, re.IGNORECASE):
        return []
    found = []
    for batch, _ in _batches(tokenize(definition.text) or [], definition.text):
        for index, token in enumerate(batch[:-2]):
            following = [word(item) for item in batch[index + 1 : index + 3]]
            start = index + (3 if following == ["OR", "ALTER"] else 1)
            kind = word(batch[start]) if start < len(batch) else ""
            if word(token) == "CREATE" and kind in ("TRIGGER", "SYNONYM"):
                name = Name.of(read_name(batch, start + 1)[0])
                full = f"{definition.database}.{name.schema or 'dbo'}.{name.name}"
                found.append(f"{kind.lower()} `{full}`")
                break
    return found


def _tables(database: str, batch: Sequence[Token], text: str) -> Iterator[Script]:
    """Yield every table that a batch creates."""
    for index, token in enumerate(batch[:-2]):
        if word(token) != "CREATE" or word(batch[index + 1]) != "TABLE":
            continue
        parts, position = read_name(batch, index + 2)
        if not parts or parts[-1].startswith("#"):
            continue
        schema = parts[-2] if len(parts) > 1 and parts[-2] else "dbo"
        end = closing(batch, position) if position < len(batch) else len(batch) - 1
        columns = table_columns(text_of(batch[index : end + 1], text))
        yield Script(database, schema, parts[-1], "table", text, columns=columns)


def _batches(tokens: Sequence[Token], text: str) -> Iterator[tuple[list[Token], str]]:
    """Split at `GO`, a command of the client that stands alone on its line."""
    batch: list[Token] = []
    begin, skip = 0, None
    for token in tokens:
        line_start = text.rfind("\n", 0, token.start) + 1
        if word(token) == "GO" and not text[line_start : token.start].strip():
            yield batch, text[begin:line_start]
            end = text.find("\n", token.start)
            batch, skip, begin = [], line_start, len(text) if end < 0 else end + 1
        elif skip is None or line_start != skip:  # `GO 5` repeats the batch before it
            batch.append(token)
            skip = None
    yield batch, text[begin:]


def _module(tokens: Sequence[Token]) -> int | None:
    """Return the position of the kind in `CREATE [OR ALTER] <kind>` or `ALTER <kind>`."""
    for index, token in enumerate(tokens):
        if word(token) not in ("CREATE", "ALTER"):
            continue
        following = [word(item) for item in tokens[index + 1 : index + 4]]
        offset = 3 if following[:2] == ["OR", "ALTER"] else 1
        if len(following) >= offset and following[offset - 1] in KINDS:
            return index + offset
        if following[:1] == ["TABLE"]:
            return None
    return None


def read_name(tokens: Sequence[Token], position: int = 0) -> tuple[list[str], int]:
    """Read a name of several parts and return the position after it."""
    parts = [""]
    while position < len(tokens):
        token = tokens[position]
        if token.token_type is TokenType.DOT:
            parts.append("")
        elif not parts[-1] and token.token_type is not TokenType.L_PAREN:
            mark = ""
            while position < len(tokens) - 1 and tokens[position].token_type in MARKS:
                mark, position = mark + tokens[position].text, position + 1
            parts[-1] = mark + tokens[position].text
        else:
            break
        position += 1
    return ([] if parts == [""] else parts), position


def _parameters(
    tokens: Sequence[Token], position: int, text: str
) -> tuple[tuple[Parameter, ...], dict[str, SqlType | None], int]:
    """Read `@a int = 1 OUTPUT, ...`, in parentheses or not."""
    start = position
    if position < len(tokens) and tokens[position].token_type is TokenType.SEMICOLON:
        start = position = position + 2  # `;1`, the number of a procedure
    if position < len(tokens) and tokens[position].token_type is TokenType.L_PAREN:
        end = closing(tokens, position)
        start, position = position + 1, end + 1
    else:
        depth = 0
        while position < len(tokens):
            token = tokens[position]
            depth += {TokenType.L_PAREN: 1, TokenType.R_PAREN: -1}.get(token.token_type, 0)
            named = tokens[position - 2].token_type is TokenType.PARAMETER
            if depth == 0 and (
                word(token) in ("WITH", "FOR") or (word(token) == "AS" and not named)
            ):
                break
            position += 1
        end = position
    found: list[Parameter] = []
    types: dict[str, SqlType | None] = {}
    for item in split_commas(tokens[start:end]):
        declared = read_variable(item, text)
        if declared is None:
            continue
        name, written, rest = declared
        types[name.lower()] = read_type(written)
        words = [word(token) for token in rest]
        default = _default(rest) if rest and rest[0].token_type is TokenType.EQ else None
        found.append(
            Parameter(f"@{name}", _spelled(written), default, bool({"OUT", "OUTPUT"} & set(words)))
        )
    return tuple(found), types, position


def read_variable(tokens: Sequence[Token], text: str) -> tuple[str, str, Sequence[Token]] | None:
    """Read `@name [AS] type ...` and return name, type as written, and the rest."""
    if len(tokens) < 3 or tokens[0].token_type is not TokenType.PARAMETER:
        return None
    start = 3 if word(tokens[2]) == "AS" else 2
    end = start + 1
    while end < len(tokens) - 1 and tokens[end].token_type is TokenType.DOT:
        end += 2
    if end < len(tokens) and tokens[end].token_type is TokenType.L_PAREN:
        end = closing(tokens, end) + 1
    return tokens[1].text, text_of(tokens[start:end], text), tokens[end:]


def _spelled(written: str) -> str:
    """Return a type in one spelling. An alias type keeps its name."""
    found = read_type(written)
    return str(found) if found else " ".join(written.split())


def _default(tokens: Sequence[Token]) -> str | int | float | None:
    """Return the default after `=`. It is a constant in T-SQL."""
    values = [t for t in tokens[1:] if word(t) not in ("OUT", "OUTPUT", "READONLY")]
    if not values:
        return None
    sign = "-" if values[0].token_type is TokenType.DASH else ""
    token = values[-1] if sign else values[0]
    if token.token_type is TokenType.NUMBER:
        number = f"{sign}{token.text}"
        return int(number) if number.lstrip("-").isdigit() else float(number)
    return None if word(token) == "NULL" else token.text


def _column_names(tokens: Sequence[Token], position: int) -> tuple[list[str], int]:
    """Read the column list of `CREATE VIEW v (a, b)`."""
    if position >= len(tokens) or tokens[position].token_type is not TokenType.L_PAREN:
        return [], position
    end = closing(tokens, position)
    return [item[0].text for item in split_commas(tokens[position + 1 : end])], end + 1


def _after_as(tokens: Sequence[Token], position: int) -> int:
    """Return the start of the body. `EXECUTE AS OWNER` is an option, not the start."""
    for index in range(position, len(tokens)):
        if word(tokens[index]) == "AS" and word(tokens[index - 1]) not in ("EXECUTE", "EXEC"):
            return index + 1
    return len(tokens)


def _function(script: Script, tokens: Sequence[Token], position: int) -> Script:
    """Read `(...) RETURNS <type | TABLE | @t TABLE (...)> [WITH ...] [AS] BEGIN | RETURN`."""
    text = script.text
    parameters, types, position = _parameters(tokens, position, text)
    script = replace(script, parameters=parameters, types=types)
    if position < len(tokens) and word(tokens[position]) == "RETURNS":
        position += 1
    rest = tokens[position:]
    if rest and rest[0].token_type is TokenType.PARAMETER and len(rest) > 3:
        end = closing(rest, 3)
        columns = table_columns(f"CREATE TABLE x {text_of(rest[3 : end + 1], text)}")
        script = replace(script, columns=columns, table_variable=f"@{rest[1].text}")
        position += end + 1
    elif rest and word(rest[0]) != "TABLE":
        size = closing(rest, 1) if len(rest) > 1 and rest[1].token_type is TokenType.L_PAREN else 0
        script = replace(script, returns=Value(read_type(text_of(rest[: size + 1], text))))
        position += size + 1
    body = next(
        (i for i in range(position, len(tokens)) if word(tokens[i]) in ("BEGIN", "RETURN")),
        len(tokens),
    )
    return replace(script, tokens=tuple(tokens[body:]))


def table_columns(sql: str) -> tuple[Output, ...] | None:
    """Return the columns of a `CREATE TABLE`, or None when it cannot be read."""
    tree = parse(sql)
    schema = tree.this if isinstance(tree, exp.Create) else None
    if not isinstance(schema, exp.Schema):
        return None
    keys = {
        column.name.lower()
        for key in schema.find_all(exp.PrimaryKey)
        for column in key.find_all(exp.Column, exp.Identifier)
    }
    found = []
    for item in schema.expressions:
        if not isinstance(item, exp.ColumnDef):
            continue
        kinds = [constraint.args.get("kind") for constraint in item.args.get("constraints") or ()]
        required = item.name.lower() in keys or any(
            isinstance(kind, exp.PrimaryKeyColumnConstraint)
            or (isinstance(kind, exp.NotNullColumnConstraint) and not kind.args.get("allow_null"))
            for kind in kinds
        )
        found.append(Output(item.name, Value(type_of_node(item.args.get("kind")), not required)))
    return tuple(found)
