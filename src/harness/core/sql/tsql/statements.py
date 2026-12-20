"""Split T-SQL into statements. The semicolon is optional, so reserved words mark the starts."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

from sqlglot.tokens import Token, TokenType

from harness.core.sql.tsql.parser import tokenize, word

# Reserved words that start a statement, so they cannot be an alias that was not quoted.
STARTS = frozenset(
    {
        "ALTER", "BACKUP", "BEGIN", "BREAK", "BULK", "CHECKPOINT", "CLOSE", "COMMIT",
        "CONTINUE", "CREATE", "DBCC", "DEALLOCATE", "DECLARE", "DELETE", "DENY", "DROP", "ELSE",
        "END", "EXEC", "EXECUTE", "FETCH", "GOTO", "GRANT", "IF", "INSERT", "KILL", "MERGE",
        "OPEN", "PRINT", "RAISERROR", "RECONFIGURE", "RESTORE", "RETURN", "REVOKE", "ROLLBACK",
        "SAVE", "SELECT", "SET", "TRUNCATE", "UPDATE", "USE", "WAITFOR", "WHILE",
    }
)  # fmt: skip
VERBS = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE"})
PERMISSIONS = frozenset({"GRANT", "DENY", "REVOKE"})
SOURCES = frozenset({"SELECT", "VALUES", "DEFAULT", "EXEC"})
SPELLINGS = {"EXECUTE": "EXEC", "BEGIN TRAN": "BEGIN TRANSACTION"}


@dataclass(frozen=True, slots=True)
class Statement:
    """One statement. `arms` names the branches of an `IF` that it is in, as (block, branch).

    After a branch that ends with RETURN, the rest of the object counts as the other branch.
    """

    kind: str
    text: str
    line: int
    tokens: tuple[Token, ...] = field(repr=False, default=())
    in_loop: bool = False
    arms: tuple[tuple[int, int], ...] = ()
    in_catch: bool = False


@dataclass(slots=True)
class _Open:
    """The statement that is being read."""

    kind: str
    tokens: list[Token]
    needs_verb: bool = False  # a CTE comes before the verb
    needs_source: bool = False  # INSERT before its SELECT, VALUES or EXEC
    acted: bool = False  # UPDATE after its SET, ALTER after its action


def split_statements(sql: str) -> list[Statement]:
    """Return the statements in source order. Text that never closes a quote gives none."""
    tokens = tokenize(sql)
    return [] if tokens is None else nest(list(split_tokens(tokens, sql)))


def split_tokens(
    tokens: Sequence[Token], sql: str, *, returns_query: bool = False
) -> Iterator[Statement]:
    """Yield the statements of a token list. Positions refer to `sql`.

    `returns_query`: `RETURN SELECT ...` is one statement, as in a table-valued function.
    """
    current: _Open | None = None
    depth = cases = 0

    def close() -> Iterator[Statement]:
        nonlocal current, depth, cases
        if current is not None:
            yield _statement(current.kind, current.tokens, sql)
        current, depth, cases = None, 0, 0

    skip = 0
    for index, token in enumerate(tokens):
        if skip:
            skip -= 1
            continue
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        name = _keyword(tokens, index)
        if token.token_type is TokenType.SEMICOLON and depth <= 0:
            yield from close()
            continue
        if current is not None and (
            depth > 0
            or cases
            or not _starts(name, token, following, current)
            or (returns_query and name == "SELECT" and current.kind == "RETURN")
        ):
            if token.token_type in (TokenType.L_PAREN, TokenType.R_PAREN):
                depth += 1 if token.token_type is TokenType.L_PAREN else -1
            elif depth <= 0:
                if name == "CASE":
                    cases += 1
                elif name == "END" and cases:
                    cases -= 1
                elif not cases:
                    _note(current, name)
            current.tokens.append(token)
            continue
        yield from close()
        second = word(following)
        if name in ("BEGIN", "END") and second in ("TRY", "CATCH"):
            yield _statement(f"{name} {second}", [token, *([following] if following else [])], sql)
            skip = 1
        elif name in ("BEGIN", "END", "ELSE") and not (
            name == "BEGIN" and second in ("TRAN", "TRANSACTION", "DISTRIBUTED")
        ):
            yield _statement(name, [token], sql)
        else:
            kind = "BEGIN TRANSACTION" if name == "BEGIN" else SPELLINGS.get(name, name)
            depth = 1 if token.token_type is TokenType.L_PAREN else 0
            if depth:
                kind = "SELECT"  # a query in parentheses
            current = _Open(kind or token.text, [token])
            current.needs_verb = name == "WITH"
            current.needs_source = name == "INSERT"
    yield from close()


def _keyword(tokens: Sequence[Token], index: int) -> str:
    """Return a word in upper case, or nothing when it is a name: `@begin`, `#end`, `t.set`."""
    before = tokens[index - 1].token_type if index else None
    if before in (TokenType.PARAMETER, TokenType.HASH, TokenType.DOT):
        return ""
    return word(tokens[index])


def _starts(name: str, token: Token, following: Token | None, current: _Open) -> bool:
    """Tell whether a word outside parentheses begins a new statement."""
    previous = _keyword(current.tokens, len(current.tokens) - 1)
    kind = current.kind
    if kind == "MERGE" and not current.needs_verb:
        return False  # it has verbs of its own and must end with a semicolon
    if kind in ("IF", "WHILE") and name in ("WITH", "THROW"):
        return following is not None and following.token_type is not TokenType.L_PAREN
    if name not in STARTS:
        return False
    if len(current.tokens) == 2 and current.tokens[-1].token_type is TokenType.COLON:
        return True  # after a label
    if name in VERBS and (
        current.needs_verb or previous == "FOR" or (kind in PERMISSIONS and not current.acted)
    ):
        return False
    if name in ("SELECT", "EXEC", "EXECUTE") and current.needs_source:
        return False
    if name == "INSERT" and kind == previous == "BULK":
        return False
    if name in ("EXEC", "EXECUTE") and kind in PERMISSIONS and not current.acted:
        return False
    if name == "SELECT":
        return previous not in ("UNION", "ALL", "EXCEPT", "INTERSECT")
    if name in ("SET", "DROP", "ALTER") and kind in ("UPDATE", "ALTER"):
        return current.acted or (kind == "UPDATE" and name != "SET")
    if name == "IF":
        return kind != "DROP" or word(following) != "EXISTS"
    if name == "FETCH":
        return previous not in ("ROW", "ROWS")
    return True


def _note(current: _Open, name: str) -> None:
    """Remember how far a statement has come."""
    if current.needs_verb and name in VERBS:
        current.kind, current.needs_verb = name, False
        current.needs_source = name == "INSERT"
    elif current.needs_source and SPELLINGS.get(name, name) in SOURCES:
        current.needs_source = False
    elif current.kind in ("UPDATE", "ALTER"):
        current.acted = current.acted or name in ("SET", "DROP", "ADD", "ALTER")
    elif current.kind in PERMISSIONS:
        current.acted = current.acted or name in ("ON", "TO", "FROM")


def _statement(kind: str, tokens: Sequence[Token], sql: str) -> Statement:
    # A merged token such as `ORDER BY` reports the line where it ends.
    start, end = tokens[0].start, tokens[-1].end
    return Statement(kind, sql[start : end + 1], sql.count("\n", 0, start) + 1, tuple(tokens))


def nest(flat: list[Statement]) -> list[Statement]:
    """Add to every statement whether a loop runs it, and in which branches it is."""
    found: list[Statement] = []
    blocks = 0
    left: dict[int, int] = {}  # blocks with a branch that ends with RETURN, and the other branch

    def walk(
        index: int, in_loop: bool, arms: tuple[tuple[int, int], ...], in_catch: bool = False
    ) -> int:
        """Read one statement with everything below it and return the index after it."""
        nonlocal blocks
        item = flat[index]
        inside = {block for block, _ in arms}
        after = tuple((block, arm) for block, arm in left.items() if block not in inside)
        found.append(replace(item, in_loop=in_loop, arms=(*arms, *after), in_catch=in_catch))
        index += 1
        if item.kind == "RETURN" and not in_loop and not in_catch:
            for block, arm in reversed(arms):
                if left.get(block) != arm:
                    left[block] = 1 - arm
                    break
                del left[block]  # both branches return, so the branch around them does too
        if item.kind == "IF":
            blocks += 1
            block = blocks
            if index < len(flat):
                index = walk(index, in_loop, (*arms, (block, 0)), in_catch)
            if index < len(flat) and flat[index].kind == "ELSE":
                found.append(flat[index])
                index += 1
                if index < len(flat):
                    index = walk(index, in_loop, (*arms, (block, 1)), in_catch)
        elif item.kind == "WHILE" and index < len(flat):
            index = walk(index, True, arms, in_catch)
        elif item.kind in ("BEGIN", "BEGIN TRY", "BEGIN CATCH"):
            end = item.kind.replace("BEGIN", "END")
            in_catch = in_catch or item.kind == "BEGIN CATCH"
            while index < len(flat) and flat[index].kind != end:
                index = walk(index, in_loop, arms, in_catch)
            if index < len(flat):
                found.append(flat[index])
                index += 1
        return index

    index = 0
    while index < len(flat):
        index = walk(index, False, ())
    return found
