"""Reference data rules: RDM-001 (SPEC 14, 33)."""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.artifacts.knowledge import Rule
from harness.core.refdata.data import read_table
from harness.core.standards.registry import Context, Hit, at, rule
from harness.core.standards.rules.common import documents
from harness.errors import ConfigError


@rule("RDM-001")
def reference_data(context: Context, item: Rule) -> Iterator[Hit]:
    """The data fits its contract, its key is unique and no two ranges of a key overlap.

    `harness guard` reports the same id for a change that its steward did not approve.
    """
    for artifact in documents(context, "refdata"):
        name = artifact.data.get("id")
        if not isinstance(name, str):
            continue  # `harness lint` reports it
        try:
            problems = read_table(context.project, name).problems
        except ConfigError as error:
            problems = [str(error)]
        where = at(artifact, ("data_file",))
        for problem in problems:
            yield Hit(where, {"detail": f"`{name}`: {problem}."}, artifact.path)
