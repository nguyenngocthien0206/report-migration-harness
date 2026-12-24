"""Reconciliation rules: REC-001 and REC-003 (SPEC 14, 25). REC-002 is in `governance`."""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.artifacts.knowledge import Rule
from harness.core.config import load_config
from harness.core.recon.figures import coverage_problem
from harness.core.recon.generate import catalog
from harness.core.standards.registry import Context, Hit, at, rule
from harness.core.standards.rules.common import documents
from harness.errors import ConfigError


@rule("REC-001")
def every_hop(context: Context, item: Rule) -> Iterator[Hit]:
    """Every ingestion spec, staging transform and metric mart has its recon, made or written."""
    try:
        found = catalog(context.project, load_config(context.root, context.env))
    except ConfigError:
        return  # a broken harness.yaml or recon spec: `harness lint` reports it
    for name, why in sorted(found.manual.items()):
        source = found.sources[name]
        detail = f"`{name}` cannot be generated: {why}"
        hint = f"Write a recon spec with the id `{name}` in reconciliations/."
        yield Hit(source, {"detail": detail}, source, hint=hint)


@rule("REC-003")
def signed_figures(context: Context, item: Rule) -> Iterator[Hit]:
    """A record of G2 or later holds the hash of the figures, approved by the data owner.

    It reads files only. `harness recon run` also judges whether the approval counts.
    """
    for figures in documents(context, "control_figure"):
        if problem := coverage_problem(context.project, figures):
            detail = f"The control figures are not signed: {problem}."
            yield Hit(at(figures, ("sign_off",)), {"detail": detail}, figures.path)
