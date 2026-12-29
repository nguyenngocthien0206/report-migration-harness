"""The masked query that stands in for a table, so that nothing can see a raw value (SPEC 16.3).

`hash` gives the same text for the same value within one session, so joins and counts still work.
The key is made for the session and reaches the engine as a parameter, never as text of the query.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence

from harness.core.agent.classification import Shown
from harness.errors import ConfigError, RefusedError

KEY = "harness_key"
REDACTED = "[redacted]"
PREFIX = "masked_"
SHOWN, LONGER_THAN = 2, 4  # `partial` shows the last characters of a text that is long enough


def new_key() -> str:
    """Return the key of one session."""
    return secrets.token_hex(32)


def masked_query(relation: str, columns: Sequence[Shown], dialect: str) -> str:
    """Return the SELECT of a table with every column masked as its treatment says.

    A column that is refused is left out. `relation` is already quoted.
    """
    listed = [
        f"{_shown(item, dialect)} as {_quote(item.name, dialect)}"
        for item in columns
        if item.treatment != "refuse"
    ]
    if not listed:
        raise RefusedError(
            "No column of this table may be shown: none has a known classification on the base "
            "branch that is below the ceiling or can be masked."
        )
    query = f"select {', '.join(listed)} from {relation}"  # noqa: S608 - quoted names only
    if dialect != "duckdb":
        return query
    # Tables are often stored in the order of their key, so the place of a row can be its key.
    return f"{query} as harness_row order by hash(harness_row, ${KEY})"


def is_keyed(columns: Sequence[Shown], dialect: str) -> bool:
    """Tell whether the masked query of a table needs the key of the session."""
    return dialect == "duckdb" or any(item.treatment == "hash" for item in columns)


def _shown(item: Shown, dialect: str) -> str:
    column = _quote(item.name, dialect)
    if item.treatment == "plain":
        return column
    if dialect == "duckdb":
        text = f"cast({column} as varchar)"
        digest = f"sha256(concat(${KEY}, {text}, ${KEY}))"
        partial = f"concat('***', right({text}, {SHOWN}))"
        length = f"length({text})"
        joined = f"concat('{PREFIX}', left({digest}, 16))"
    elif dialect == "tsql":
        text = f"cast({column} as nvarchar(max))"
        raw = f"hashbytes('SHA2_256', concat(:{KEY}, {text}, :{KEY}))"
        digest = f"lower(convert(varchar(64), {raw}, 2))"
        partial = f"concat('***', right({text}, {SHOWN}))"
        length = f"len({text})"
        joined = f"concat('{PREFIX}', left({digest}, 16))"
    else:
        raise ConfigError(f"Values of a `{dialect}` source cannot be masked yet.")
    if item.treatment == "hash":
        value = joined
    elif item.treatment == "redact":
        value = f"'{REDACTED}'"
    else:
        value = f"case when {length} > {LONGER_THAN} then {partial} else '***' end"
    return f"case when {column} is null then null else {value} end"


def _quote(name: str, dialect: str) -> str:
    if dialect == "tsql":
        return "[" + name.replace("]", "]]") + "]"
    return '"' + name.replace('"', '""') + '"'
