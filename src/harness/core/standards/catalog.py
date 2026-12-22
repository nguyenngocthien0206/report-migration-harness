"""The core layer of the standards: every rule of SPEC 14, shipped with the harness."""

from __future__ import annotations

from functools import cache
from importlib.resources import files

from harness.core.artifacts.knowledge import Rule, RuleFile
from harness.core.loading import parse_yaml

PACKAGE = "harness.core.standards"
FOLDER = "catalog"


@cache
def core_rules() -> dict[str, Rule]:
    """Return the core rules by id."""
    found: dict[str, Rule] = {}
    for entry in sorted(files(PACKAGE).joinpath(FOLDER).iterdir(), key=lambda item: item.name):
        if not entry.name.endswith(".yaml"):
            continue
        rules = RuleFile.model_validate(parse_yaml(entry.read_text("utf-8")).data).rules
        for item in rules:
            if item.id in found:
                raise ValueError(f"{item.id} is defined twice in the core catalog")
            found[item.id] = item
    return dict(sorted(found.items()))


def source_of(rule_id: str) -> str:
    """Return where a core rule is defined, for `standards list`."""
    for entry in sorted(files(PACKAGE).joinpath(FOLDER).iterdir(), key=lambda item: item.name):
        if entry.name.endswith(".yaml") and f"id: {rule_id}\n" in entry.read_text("utf-8"):
            return f"harness:standards/catalog/{entry.name}"
    return "harness:standards/catalog"
