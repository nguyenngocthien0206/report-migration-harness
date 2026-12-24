"""Reconciliations in `harness guard`: a hand-written spec over a generated one (SPEC 25.2)."""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping
from pathlib import Path

from harness.core.config import load_config
from harness.core.project import Project
from harness.core.recon.generate import generated_ids
from harness.errors import ConfigError
from harness.interfaces import Finding

RULE = "guard/override"


def override_findings(
    root: Path,
    before: Project,
    after: Project,
    changed: Collection[str],
    env: Mapping[str, str],
    hint: str,
) -> Iterator[Finding]:
    """Yield an error for every new or changed spec that takes the place of a generated one.

    The base counts too: a branch cannot make a spec free by dropping what generates it.
    """
    specs = {
        path: str(artifact.data.get("id"))
        for path in changed
        if (artifact := after.artifacts.get(path)) is not None and artifact.kind == "recon"
    }
    if not specs:
        return
    try:
        config = load_config(root, env)
        generated = generated_ids(before, config) | generated_ids(after, config)
    except ConfigError as error:
        for path in specs:
            message = f"Nobody can tell whether this replaces a generated reconciliation: {error}"
            yield Finding(RULE, "error", message, hint, path)
        return
    for path, name in specs.items():
        if name in generated:
            message = f"`{name}` is generated. This hand-written spec replaces it."
            yield Finding(RULE, "error", message, hint, path)
