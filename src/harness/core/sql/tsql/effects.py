"""Statements that change rows or run other code: INSERT, UPDATE, DELETE, MERGE, EXEC.

They are read token by token, because their T-SQL forms (two `FROM`, a CTE as the target,
`INSERT ... EXEC`) are not in the grammar of the parser. The expressions go to the parser as a
plain `SELECT`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from harness.core.sql.tsql.body import Body, Result, UnreadableError
from harness.core.sql.tsql.facts import REMOTE_FUNCTIONS, Name, Used, name_of
from harness.core.sql.tsql.parser import closing, find_word, parse, split_commas, word
from harness.core.sql.tsql.scopes import Ctes, Outputs, Reader, Source
from harness.core.sql.tsql.script import read_name

SOURCES = ("SELECT", "VALUES", "EXEC", "EXECUTE", "DEFAULT")


def _open(body: Body, tokens: Sequence[Token], verb: str) -> tuple[exp.Expr | None, int]:
    """Read the CTEs before a verb and return them with the position after the verb."""
    if word(tokens[0]) != "WITH":
        return None, 1
    start = find_word(tokens, (verb,))
    return body.tree(f"{body.text(tokens[:start])} SELECT 1 AS one"), start + 1


def _ctes(body: Body, tree: exp.Expr | None) -> Ctes:
    return {} if tree is None else body.reader.common(tree, {})


def _target(tokens: Sequence[Token], position: int) -> tuple[Name, int]:
    """Read `[TOP (n) [PERCENT]] [INTO | FROM] name [WITH (hints)]`."""
    if position < len(tokens) and word(tokens[position]) == "TOP":
        position += 1
        if tokens[position].token_type is TokenType.L_PAREN:
            position = closing(tokens, position)
        position += 1
        if position < len(tokens) and word(tokens[position]) == "PERCENT":
            position += 1
    if position < len(tokens) and word(tokens[position]) in ("INTO", "FROM"):
        position += 1
    remote = word(tokens[position]) if position < len(tokens) else ""
    if remote.lower() in REMOTE_FUNCTIONS and position + 1 < len(tokens):
        end = closing(tokens, position + 1)
        parts, after = read_name(tokens, end + 1)
        if remote == "OPENDATASOURCE" and parts:  # `.db.dbo.t` follows
            return Name.of([remote, *parts[1:]]), after
        server = tokens[position + 2].text if remote == "OPENQUERY" else remote
        return Name(server, "", "", remote), end + 1
    parts, position = read_name(tokens, position)
    if not parts:
        raise UnreadableError
    following = tokens[position : position + 2]
    if (
        len(following) == 2
        and word(following[0]) == "WITH"
        and following[1].token_type is TokenType.L_PAREN
    ):
        position = closing(tokens, position + 1) + 1
    return Name.of(parts), position


def _columns(body: Body, name: Name) -> Source:
    """Return the target as a source, without noting that it is read."""
    label, outputs = body.relation(name, Used())
    return Source(name.name, outputs, label)


def _output(body: Body, tokens: Sequence[Token], target: Source) -> None:
    """Follow `OUTPUT inserted.ID [INTO t (ID)]`. Without INTO the rows go to the caller."""
    if not tokens:
        return
    end = find_word(tokens, ("INTO",))
    # `$action` of a MERGE is an nvarchar(10).
    text = body.text(tokens[1:end]).replace("$action", "CAST('' AS nvarchar(10))")
    tables: dict[str, Outputs] = {"inserted": target.outputs, "deleted": target.outputs}
    used = [name for name in tables if f"{name}." in text.lower()]
    outputs = body.rows([text], f"FROM {', '.join(used)}" if used else "", tables)
    if end < len(tokens):
        name, _ = _target(tokens, end)
        body.write(name, "OUTPUT INTO")
    else:
        body.result(outputs)


def _insert(body: Body, tokens: Sequence[Token]) -> None:
    with_, position = _open(body, tokens, "INSERT")
    name, position = _target(tokens, position)
    start = find_word(tokens, SOURCES, position)
    if start == len(tokens):  # a query in parentheses
        start = next(
            (
                i
                for i in range(position, len(tokens) - 1)
                if tokens[i].token_type is TokenType.L_PAREN
                and word(tokens[i + 1]) in ("SELECT", "WITH")
            ),
            start,
        )
    if start == len(tokens):
        raise UnreadableError
    body.write(name, "INSERT")
    output = find_word(tokens[:start], ("OUTPUT",), position)
    _output(body, tokens[output:start], _columns(body, name))
    kind = word(tokens[start])
    if kind in ("EXEC", "EXECUTE"):
        execute(body, tokens[start + 1 :], captured=True)
    elif kind != "DEFAULT":
        if with_ is None and word(tokens[start - 1]) == "WITH":
            raise UnreadableError
        body.reader.query(_values(body, tokens[start:]), _ctes(body, with_))


def _values(body: Body, tokens: Sequence[Token]) -> exp.Expr:
    text = body.text(tokens)
    # This text is parsed, never sent to a database.
    return body.tree(f"SELECT * FROM ({text}) v" if word(tokens[0]) == "VALUES" else text)  # noqa: S608


def _changed(
    body: Body, name: Name, ctes: Ctes, with_: exp.Expr | None, source: str, column: str
) -> Name | None:
    """Return the table behind the target of an UPDATE or DELETE: an alias or a CTE may name it.

    None: it is a query over several tables, and nothing says which of them changes.
    """
    if name.schema or name.name.startswith("@"):
        return name
    tree = parse(f"SELECT 1 {source}") if source else None
    wanted = name.name.lower()
    for item in tree.find_all(exp.Table, exp.Subquery) if tree is not None else ():
        if item.alias_or_name.lower() != wanted or item.find_ancestor(exp.Select) is not tree:
            continue
        if isinstance(item, exp.Table):
            name = name_of(item)
            break
        return _origin(body, item.this, ctes, column)
    if not name.schema and name.name.lower() in ctes and with_ is not None:
        for cte in with_.args["with_"].expressions:
            if cte.alias.lower() == name.name.lower():
                return _origin(body, cte.this, ctes, column)
    return name


def _origin(body: Body, query: exp.Expr, ctes: Ctes, column: str) -> Name | None:
    """Return the base table that a column of a query comes from."""
    if not isinstance(query, exp.Select):
        return None
    used = Used()
    scope = Reader(body, used).scope(query, ctes)
    used.columns.clear()
    for item in query.expressions:
        if item.alias_or_name.lower() == column.lower():
            scope.visit(item)
    labels = {label for label, _ in used.columns} or used.reads
    return Name.of(sorted(labels)[0].split(".")) if len(labels) == 1 else None


def _assignments(body: Body, tokens: Sequence[Token]) -> tuple[list[str], str]:
    """Return the values of a SET list, and the first column that it changes."""
    values, first = [], ""
    for item in split_commas(tokens):
        equals = next((i for i, t in enumerate(item) if t.token_type is TokenType.EQ), None)
        if equals is None:
            raise UnreadableError
        left = [token for token in item[:equals] if token.text not in "+-*/%&|^"]
        if left and left[0].token_type is not TokenType.PARAMETER:
            first = first or left[-1].text
        values.append(body.text(item[equals + 1 :]))
    return values, first


def _write(body: Body, name: Name, table: Name | None, verb: str) -> Name:
    """Note the write to a target, and return the table."""
    if table is None:
        body.unread(f"the table behind `{name.full}` is not certain.")
        return name
    body.write(table, verb)
    return table


def _seen(name: Name, ctes: Ctes, target: Source) -> Source:
    """Return what the conditions of a write see. A CTE has columns that its table has not."""
    if name.schema or name.name.lower() not in ctes:
        return target
    return Source(name.name, ctes[name.name.lower()])


def _update(body: Body, tokens: Sequence[Token]) -> None:
    if "STATISTICS" in (tokens[0].text.upper().split()[-1], word(tokens[1])):
        return  # no row changes
    with_, position = _open(body, tokens, "UPDATE")
    name, position = _target(tokens, position)
    ctes = _ctes(body, with_)
    start = find_word(tokens, ("SET",), position) + 1
    end = find_word(tokens, ("OUTPUT", "FROM", "WHERE", "OPTION"), start)
    values, column = _assignments(body, tokens[start:end])
    _change(body, "UPDATE", name, tokens[end:], ctes, with_, values, column)


def _delete(body: Body, tokens: Sequence[Token]) -> None:
    with_, position = _open(body, tokens, "DELETE")
    name, position = _target(tokens, position)
    _change(body, "DELETE", name, tokens[position:], _ctes(body, with_), with_, [], "")


def _change(
    body: Body,
    verb: str,
    name: Name,
    tokens: Sequence[Token],
    ctes: Ctes,
    with_: exp.Expr | None,
    values: list[str],
    column: str,
) -> None:
    """Follow the common part: `[OUTPUT ...] [FROM ...] [WHERE ...] [OPTION (...)]`."""
    if tokens and word(tokens[0]) not in ("OUTPUT", "FROM", "WHERE", "OPTION"):
        raise UnreadableError
    rest = find_word(tokens, ("FROM", "WHERE", "OPTION"))
    end = find_word(tokens, ("WHERE", "OPTION"), rest)
    source = body.text(tokens[rest:end])
    table = _changed(body, name, ctes, with_, source, column)
    target = _columns(body, _write(body, name, table, verb))
    target.alias = name.name
    _output(body, tokens[:rest], target)
    after = body.text(tokens[rest:])
    if (
        word(tokens[end]) == "WHERE" and word(tokens[end + 1]) == "CURRENT"
        if end < len(tokens)
        else False
    ):
        after = source  # WHERE CURRENT OF the cursor
    body.rows(values, after, ctes, _seen(name, ctes, target))


def _merge(body: Body, tokens: Sequence[Token]) -> None:
    with_, position = _open(body, tokens, "MERGE")
    ctes = _ctes(body, with_)
    name, position = _target(tokens, position)
    using = find_word(tokens, ("USING",), position)
    when = find_word(tokens, ("WHEN",), using)
    on = max((i for i in range(using, when) if word(tokens[i]) == "ON"), default=len(tokens))
    if when == len(tokens) or on == len(tokens):
        raise UnreadableError
    table = _changed(body, name, ctes, with_, "", "")
    target = _columns(body, _write(body, name, table, "MERGE"))
    if using > position:
        target.alias = tokens[using - 1].text
    output = find_word(tokens, ("OUTPUT",), when)
    option = find_word(tokens, ("OPTION",), when)
    values, conditions = [], [f"({body.text(tokens[on + 1 : when])})"]
    while when < min(output, option):
        end = min(find_word(tokens, ("WHEN",), when + 1), output, option)
        then = find_word(tokens, ("THEN",), when)
        extra = find_word(tokens[:then], ("AND",), when)
        if extra < then:
            conditions.append(f"({body.text(tokens[extra + 1 : then])})")
        values += _action(body, tokens[then + 1 : end])
        when = end
    source = body.text(tokens[using + 1 : on])
    body.rows(values, f"FROM {source} WHERE {' AND '.join(conditions)}", ctes, target)
    body.joins += 1
    _output(body, tokens[output:option], target)


def _action(body: Body, tokens: Sequence[Token]) -> list[str]:
    """Return the values that one branch of a MERGE uses."""
    if tokens and word(tokens[0]) == "UPDATE":
        return _assignments(body, tokens[2:])[0]
    start = find_word(tokens, ("VALUES",))
    if start < len(tokens):
        return [body.text(item) for item in split_commas(tokens[start + 2 : -1])]
    return []


def _truncate(body: Body, tokens: Sequence[Token]) -> None:
    parts, _ = read_name(tokens, 2)
    body.write(Name.of(parts), "TRUNCATE")


def _bulk(body: Body, tokens: Sequence[Token]) -> None:
    parts, _ = read_name(tokens, 2)
    if not parts:
        raise UnreadableError
    body.write(Name.of(parts), "BULK INSERT")
    body.used.note(f"Line {body.statement.line}: BULK INSERT loads a file.")


WRITES: dict[str, Callable[[Body, Sequence[Token]], None]] = {
    "INSERT": _insert,
    "UPDATE": _update,
    "DELETE": _delete,
    "MERGE": _merge,
    "TRUNCATE": _truncate,
    "BULK": _bulk,
}


def execute(body: Body, tokens: Sequence[Token], *, captured: bool = False) -> None:
    """Follow EXEC: a text, a procedure, or a procedure whose name is in a variable."""
    if len(tokens) > 2 and tokens[2].token_type is TokenType.EQ:  # EXEC @rc = dbo.p
        tokens = tokens[3:]
    if not tokens:
        raise UnreadableError
    if tokens[0].token_type in (TokenType.L_PAREN, TokenType.PARAMETER):
        _dynamic(body, "EXEC of a text" if tokens[0].text == "(" else "EXEC of a variable")
        server = find_word(tokens, ("AT",))
        if server + 1 < len(tokens):
            body.remote(tokens[server + 1].text)
        return
    name = Name.of(read_name(tokens)[0])
    if name.name.lower() == "sp_executesql":
        _dynamic(body, "sp_executesql")
        return
    if name.server:
        body.remote(name.server)
        body.unread(f"`{name.full}` runs on the linked server {name.server}.")
        return
    found: Sequence[Result] | None = body.called(name, body.used)
    if found is not None and not captured:
        for item in found:
            body.result(item.outputs)


def _dynamic(body: Body, what: str) -> None:
    body.feature("dynamic_sql", what)
    body.unread("dynamic SQL is not read.")
