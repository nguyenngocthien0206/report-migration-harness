"""Follow the statements of one object: temp tables, variables, result sets and effects."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from harness.core.sql.tsql.facts import NO_NAME, REMOTE_FUNCTIONS, Name, Output, Used, name_of
from harness.core.sql.tsql.functions import UNKNOWN, Value
from harness.core.sql.tsql.parser import (
    find_word,
    parse,
    split_commas,
    text_of,
    word,
)
from harness.core.sql.tsql.scopes import (
    Ctes,
    Objects,
    Outputs,
    Reader,
    Scope,
    Source,
    is_assignment,
)
from harness.core.sql.tsql.script import Script, read_name, read_variable, table_columns
from harness.core.sql.tsql.statements import Statement, nest, split_tokens
from harness.core.sql.tsql.types import read_type

LIST_FEATURES = (
    "temp_tables", "table_variables", "cursors", "loops", "dynamic_sql", "transactions",
    "writes", "return_codes", "error_handling", "linked_servers",
)  # fmt: skip
BLOCKS = frozenset({"BEGIN", "END", "ELSE", "BEGIN TRY", "END TRY", "BEGIN CATCH", "END CATCH"})
# Nothing in these adds to what the object reads, writes or returns.
QUIET = frozenset(
    {
        "BREAK", "CHECKPOINT", "CLOSE", "CONTINUE", "DEALLOCATE", "FETCH", "GOTO", "OPEN",
        "PRINT", "THROW", "RAISERROR", "WAITFOR", "BEGIN TRANSACTION", "COMMIT", "ROLLBACK", "SAVE",
    }
)  # fmt: skip
TRANSACTIONS = frozenset({"BEGIN TRANSACTION", "COMMIT", "ROLLBACK", "SAVE"})
ERRORS = frozenset({"BEGIN TRY", "THROW", "RAISERROR"})
EQUALS = TokenType.EQ


class UnreadableError(Exception):
    """A statement has a form that the reader does not know."""


@dataclass(frozen=True, slots=True)
class Result:
    """A query whose rows go to the caller."""

    outputs: Outputs
    arms: tuple[tuple[int, int], ...] = ()


@dataclass
class Body:
    """What the reader knows while it goes through the statements of one object."""

    script: Script
    outside: Objects
    called: Callable[[Name, Used], Sequence[Result] | None]
    used: Used = field(default_factory=Used)
    tables: dict[str, Outputs] = field(default_factory=dict)  # temp tables and table variables
    variables: dict[str, Value] = field(default_factory=dict)
    results: list[Result] = field(default_factory=list)
    features: dict[str, dict[str, None]] = field(
        default_factory=lambda: {name: {} for name in LIST_FEATURES}
    )
    seen: set[str] = field(default_factory=set)
    count: int = 0
    joins: int = 0
    statement: Statement = field(default_factory=lambda: Statement("", "", 1))

    @property
    def inline(self) -> bool:
        """Tell whether this is a function that is one query."""
        script = self.script
        return script.kind == "function" and script.returns is None and not script.table_variable

    def __post_init__(self) -> None:
        """Make the parameters and the returned table known."""
        self.reader = Reader(self, self.used)
        self.variables |= {name: Value(kind) for name, kind in self.script.types.items()}
        if self.script.table_variable:
            self.tables[self.script.table_variable.lower()] = self.script.columns

    # --- names that queries use -------------------------------------------------------------------

    def relation(self, name: Name, used: Used) -> tuple[str | None, Outputs]:
        """Return the label and columns of a table, view, temp table or table variable."""
        if name.is_local:
            if name.name.lower() not in self.tables:
                used.note(f"`{name.name}` is not created in this object, so its columns are open.")
            return None, self.tables.get(name.name.lower())
        if name.server:
            self.remote(name.server)
            used.note(f"`{name.full}` is on the linked server {name.server}.")
            used.reads.add(name.full)
            return name.full, None
        label, outputs = self.outside.relation(name, used)
        return label, self.tables.get((label or "").lower(), outputs)

    def table_function(self, name: Name, used: Used) -> Outputs:
        """Return the columns of a table-valued function."""
        if name.name.lower() in REMOTE_FUNCTIONS:
            server = name.name.upper()
            for token, following in zip(
                self.statement.tokens, self.statement.tokens[2:], strict=False
            ):
                if word(token) == "OPENQUERY":
                    server = following.text
            self.remote(server)
            secret = "" if server != name.name.upper() else " Its text may hold a password."
            used.note(f"{name.name.upper()} reads from another server ({server}).{secret}")
            return None
        if name.name.lower() == "nodes":  # a method of an xml value
            return (Output(NO_NAME, UNKNOWN),)
        return self.outside.table_function(name, used)

    def scalar_function(self, name: Name, used: Used) -> Value:
        """Return the result of a scalar function."""
        return self.outside.scalar_function(name, used)

    def variable(self, name: str) -> Value:
        """Return a parameter or variable."""
        return self.variables.get(name.lower(), UNKNOWN)

    # --- notes ------------------------------------------------------------------------------------

    def feature(self, name: str, what: str) -> None:
        """Note a procedural feature at the line of the statement."""
        self.features[name].setdefault(f"{what} (line {self.statement.line})")

    def once(self, name: str, what: str) -> None:
        """Note a feature at the first place only."""
        if what.lower() not in self.seen:
            self.seen.add(what.lower())
            self.feature(name, what)

    def remote(self, server: str) -> None:
        """Note the use of a linked server."""
        self.feature("linked_servers", server)

    def unread(self, why: str) -> None:
        """Note a statement that the harness cannot follow."""
        self.used.note(f"Line {self.statement.line}: {why}", partial=True)

    def create(self, name: Name, outputs: Outputs) -> None:
        """Add a temp table or a table that this object creates."""
        key = name.name if name.is_local else self.outside.relation(name, Used())[0] or name.full
        self.tables[key.lower()] = outputs
        if name.name.startswith("#"):
            self.once("temp_tables", name.name)

    def write(self, name: Name, verb: str) -> None:
        """Note a write. Temp tables and table variables do not count."""
        if name.is_local:
            return
        if name.server:
            self.remote(name.server)
        label = name.full if name.server else self.outside.relation(name, Used())[0]
        if label is None:
            label = name.full  # a view or a system table
        self.used.writes.add(label)
        self.feature("writes", f"{verb} {label}")

    # --- queries ----------------------------------------------------------------------------------

    def text(self, tokens: Sequence[Token]) -> str:
        """Return the source of some tokens, with `+=` and the like written as `=`."""
        if not tokens:
            return ""
        text, start = text_of(tokens, self.script.text), tokens[0].start
        for token, following in pairwise(tokens):
            joined = token.end + 1 == following.start and following.token_type is EQUALS
            if joined and token.text in ("+", "-", "*", "/", "%", "&", "|", "^"):
                at = token.start - start
                text = f"{text[:at]} {text[at + 1 :]}"
        return text

    def tree(self, text: str) -> exp.Expr:
        """Parse a query, and count its joins."""
        tree = parse(text)
        if tree is None:
            raise UnreadableError
        self.joins += sum(1 for _ in tree.find_all(exp.Join))
        return tree

    def visit(self, tokens: Sequence[Token], ctes: Ctes | None = None) -> None:
        """Note what an expression uses."""
        if tokens:
            self.reader.query(self.tree(f"SELECT {self.text(tokens)}"), ctes or {})

    def rows(
        self, values: Sequence[str], rest: str, ctes: Ctes, target: Source | None = None
    ) -> Outputs:
        """Read `SELECT <values> <rest>`, where the target of a write is a name too."""
        tree = self.tree(f"SELECT {', '.join(values) or '1'} {rest}")
        outer = [] if target is None else [Scope(self.reader, ctes, sources=[target])]
        return self.reader.query(tree, ctes, outer)

    def select(self, tokens: Sequence[Token]) -> None:
        """Follow a SELECT statement."""
        tree = self.tree(self.text(tokens))
        outputs = self.reader.query(tree, {})
        query = tree
        while isinstance(query, exp.SetOperation | exp.Subquery):
            query = query.this
        into = query.args.get("into")
        if into is not None:
            name = name_of(into.this)
            self.create(name, outputs)
            self.write(name, "SELECT INTO")
        elif any(is_assignment(item) for item in query.expressions):
            return
        elif (tree.args.get("for_") or exp.ForClause()).args.get("kind") in ("XML", "JSON"):
            self.used.note(f"Line {self.statement.line}: the rows are returned as one text.")
            self.result((Output(NO_NAME, UNKNOWN),))
        else:
            self.result(outputs)

    def result(self, outputs: Outputs) -> None:
        """Add a result set. The same columns in two branches of an IF are one result set."""
        item = Result(outputs, self.statement.arms)
        if self.statement.in_loop:
            self.used.note(f"Line {self.statement.line}: a loop returns rows more than once.")
        for other in self.results:
            if _exclusive(other.arms, item.arms):
                if other.outputs is not None and _shape(other.outputs) == _shape(outputs):
                    return
                self.used.note("The columns of the result depend on a condition.")
        self.results.append(item)

    # --- statements -------------------------------------------------------------------------------

    def run(self) -> None:
        """Follow every statement."""
        if self.script.is_cut:
            self.used.note("A quote or a comment never ends.", partial=True)
        statements = nest(
            list(split_tokens(self.script.tokens, self.script.text, returns_query=self.inline))
        )
        if not _is_balanced(statements):
            self.used.note("BEGIN and END do not match.", partial=True)
        for statement in statements:
            self.statement = statement
            if statement.kind in ERRORS:
                self.feature("error_handling", statement.kind)
            if statement.kind in BLOCKS:
                continue
            self.count += 1
            try:
                self._follow(statement)
            except (UnreadableError, RecursionError):
                self.unread(f"the {statement.kind} statement cannot be read.")

    def _follow(self, statement: Statement) -> None:
        from harness.core.sql.tsql import effects

        kind, tokens = statement.kind, statement.tokens
        if kind in TRANSACTIONS:
            self.feature("transactions", kind)
        if any(
            word(token) == "ERROR" and _is_server_variable(tokens, i)
            for i, token in enumerate(tokens)
        ):
            self.once("error_handling", "@@ERROR")
        if kind == "SELECT":
            self.select(tokens)
        elif kind in effects.WRITES:
            effects.WRITES[kind](self, tokens)
        elif kind in ("IF", "WHILE"):
            if kind == "WHILE":
                self.feature("loops", "WHILE")
            self.rows([f"CASE WHEN {self.text(tokens[1:])} THEN 1 END"], "", {})
        elif kind == "DECLARE":
            self._declare(tokens)
        elif kind == "SET":
            self._set(tokens)
        elif kind == "RETURN":
            self._return(tokens)
        elif kind == "EXEC":
            effects.execute(self, tokens[1:])
        elif kind in ("CREATE", "ALTER", "DROP"):
            self._definition(kind, tokens)
        elif kind not in QUIET and not _is_label(tokens):
            raise UnreadableError

    def _declare(self, tokens: Sequence[Token]) -> None:
        cursor = find_word(tokens, ("CURSOR",))
        if cursor < len(tokens):
            self._cursor("".join(read_name(tokens, 1)[0]), tokens[cursor:])
            return
        for item in split_commas(tokens[1:]):
            position = 3 if len(item) > 2 and word(item[2]) == "AS" else 2
            if len(item) > position and word(item[position]) == "TABLE":
                name = f"@{item[1].text}"
                self.tables[name.lower()] = table_columns(
                    f"CREATE TABLE x {self.text(item[position + 1 :])}"
                )
                self.once("table_variables", name)
                continue
            declared = read_variable(item, self.script.text)
            if declared is None:
                raise UnreadableError
            variable, written, rest = declared
            self.variables[variable.lower()] = Value(read_type(written))
            self.visit(rest[1:])

    def _cursor(self, name: str, tokens: Sequence[Token]) -> None:
        """Follow the query of a cursor. What the loop does with the rows is not followed."""
        self.once("cursors", name)
        self.unread(f"the cursor `{name}` handles rows one by one.")
        start = find_word(tokens, ("FOR",)) + 1
        end = find_word(tokens, ("FOR",), start)  # FOR UPDATE OF
        if tokens[start:end]:
            self.reader.query(self.tree(self.text(tokens[start:end])), {})

    def _set(self, tokens: Sequence[Token]) -> None:
        if len(tokens) < 3 or tokens[1].token_type is not TokenType.PARAMETER:
            return  # an option of the session
        equals = next((i for i, t in enumerate(tokens) if t.token_type is EQUALS), None)
        if equals is None:
            return  # a method of a value
        if len(tokens) > equals + 1 and word(tokens[equals + 1]) == "CURSOR":
            self._cursor(f"@{tokens[2].text}", tokens[equals + 1 :])
        else:
            self.visit(tokens[equals + 1 :])

    def _return(self, tokens: Sequence[Token]) -> None:
        if len(tokens) == 1:
            return
        if self.script.kind == "procedure":
            self.feature("return_codes", " ".join(self.text(tokens).split()))
            self.visit(tokens[1:])
        elif self.script.returns is not None:
            self.visit(tokens[1:])
        else:
            self.result(self.reader.query(self.tree(self.text(tokens[1:])), {}))

    def _definition(self, kind: str, tokens: Sequence[Token]) -> None:
        """Follow CREATE, ALTER and DROP. Only tables matter for the columns."""
        if len(tokens) < 3 or word(tokens[1]) != "TABLE":
            what = word(tokens[1]) if len(tokens) > 1 else ""
            if what not in ("INDEX", "CLUSTERED", "NONCLUSTERED", "UNIQUE", "STATISTICS"):
                self.used.note(f"Line {self.statement.line}: {kind} {what} changes the database.")
            return
        start = 4 if word(tokens[2]) == "IF" else 2  # DROP TABLE IF EXISTS
        parts, position = read_name(tokens, start)
        name = Name.of(parts)
        if not name.is_local:
            self.used.note(f"Line {self.statement.line}: {kind} TABLE {name.full} in the database.")
        if kind == "CREATE":
            self.create(name, table_columns(self.text(tokens)))
        elif kind == "ALTER" and name.is_local:
            self._alter(name, tokens[position:])

    def _alter(self, name: Name, tokens: Sequence[Token]) -> None:
        """Add the new columns of a temp table. After any other change its columns are open."""
        known = self.tables.get(name.name.lower())
        if word(tokens[0]) == "ADD" and len(tokens) > 1:
            more = table_columns(f"CREATE TABLE x ({self.text(tokens[1:])})")
            if known is not None and more is not None:
                self.tables[name.name.lower()] = (*known, *more)
                return
        self.tables[name.name.lower()] = None


def _exclusive(one: Sequence[tuple[int, int]], two: Sequence[tuple[int, int]]) -> bool:
    """Tell whether two places are in different branches of one IF."""
    other = dict(two)
    return any(other.get(block, branch) != branch for block, branch in one)


def _shape(outputs: Outputs) -> list[tuple[str, object]] | None:
    return None if outputs is None else [(item.name.lower(), item.value.type) for item in outputs]


def _is_balanced(statements: Sequence[Statement]) -> bool:
    """Tell whether every BEGIN has its END."""
    open_blocks: list[str] = []
    for statement in statements:
        if statement.kind in ("BEGIN", "BEGIN TRY", "BEGIN CATCH"):
            open_blocks.append(statement.kind.replace("BEGIN", "END"))
        elif statement.kind in ("END", "END TRY", "END CATCH") and (
            not open_blocks or open_blocks.pop() != statement.kind
        ):
            return False
    return not open_blocks


def _is_label(tokens: Sequence[Token]) -> bool:
    return len(tokens) == 2 and tokens[1].token_type is TokenType.COLON


def _is_server_variable(tokens: Sequence[Token], index: int) -> bool:
    return index > 1 and all(t.token_type is TokenType.PARAMETER for t in tokens[index - 2 : index])
