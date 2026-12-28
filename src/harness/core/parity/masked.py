"""Which columns the evidence writes as `***` (SPEC 26.3).

The evidence is committed, and an agent reads what `verify` prints. So a value that an agent may
not see in a query is not in there either, under whatever name a transform gives it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any

from harness.core.agent.policy import Permissions
from harness.core.artifacts.migration import Parity
from harness.core.base import base_of
from harness.core.exposure import NOTHING, Exposure, declared
from harness.core.parity.spec import resolve
from harness.core.project import Artifact, Project, find

ENV = "dev"


def masked_columns(project: Project, contract: Mapping[str, Any]) -> set[str]:
    """Return the columns of a contract whose values are not written."""
    base = base_of(project.root, os.environ)
    before = base.project if base is not None else None
    permissions = Permissions.of(project, before, ENV)
    name = str(contract.get("id"))
    approved = before.by_id("contract").get(name) if before is not None else None
    exposure = Exposure(project, base)
    found = set()
    for _, column in find(contract, "schema.*.properties.*.name"):
        said = declared(contract, str(column))
        if approved is not None:
            said |= declared(approved.data, str(column))
        said |= exposure.of(name, str(column)) if name in project.ids("contract") else NOTHING
        if said.personal or said.unclear or permissions.hides(said.levels):
            found.add(str(column))
    return found


def compared_masks(project: Project, manifest: Artifact, contract: Mapping[str, Any]) -> set[str]:
    """Return the masked columns of a target, also those that are only sensitive in the legacy."""
    found = masked_columns(project, contract)
    name = str((manifest.data.get("legacy") or {}).get("contract"))
    legacy = project.by_id("contract").get(name)
    if legacy is None:
        return found
    secret = {column.lower() for column in masked_columns(project, legacy.data)}
    return found | {
        target for source, target in _pairs(resolve(project, manifest)) if secret & _words(source)
    }


def _pairs(parity: Parity) -> list[tuple[str, str]]:
    """Return what is compared: a legacy column or expression, and the target column."""
    measures = parity.measures.items()
    return [
        *parity.keys.items(),
        *parity.attributes.items(),
        *((item.legacy_expr or name, item.column) for name, item in measures),
    ]


def _words(text: str) -> set[str]:
    return {word.lower() for word in re.findall(r"\w+", text)}
