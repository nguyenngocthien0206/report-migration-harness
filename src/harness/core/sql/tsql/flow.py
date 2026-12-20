"""Small questions about the statements of one object: branches, blocks and labels."""

from __future__ import annotations

from collections.abc import Sequence

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from harness.core.sql.tsql.facts import written
from harness.core.sql.tsql.scopes import Outputs
from harness.core.sql.tsql.statements import Statement


def exclusive(one: Sequence[tuple[int, int]], two: Sequence[tuple[int, int]]) -> bool:
    """Tell whether two places are in different branches of one IF."""
    other = dict(two)
    return any(other.get(block, branch) != branch for block, branch in one)


def shape(outputs: Outputs) -> list[tuple[str, object]] | None:
    """Return names and types, which tell whether two result sets are the same."""
    return None if outputs is None else [(item.name.lower(), item.value.type) for item in outputs]


def left_out(tree: exp.Expr) -> list[str]:
    """Return the tables of a query that the reader did not come across."""
    found = []
    for table in tree.find_all(exp.Table):
        if not table.meta.get("followed") and not isinstance(table.parent, exp.Into):
            found.append(written(table))
    return found


def is_balanced(statements: Sequence[Statement]) -> bool:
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


def is_label(tokens: Sequence[Token]) -> bool:
    """Tell whether this is the target of a GOTO."""
    return len(tokens) == 2 and tokens[1].token_type is TokenType.COLON


def is_server_variable(tokens: Sequence[Token], index: int) -> bool:
    """Tell whether `@@` stands before a word."""
    return index > 1 and all(t.token_type is TokenType.PARAMETER for t in tokens[index - 2 : index])
