"""Where each artifact lives (SPEC 4.1): path to artifact kind."""

from __future__ import annotations

import re

# Folders whose YAML, JSON and SQL files must all be known. A file that matches nothing is an error,
# so a misnamed artifact cannot be skipped in silence.
MANAGED = (
    "catalog",
    "deliveries",
    "governance",
    "infrastructure",
    "inventory",
    "ingestion",
    "migrations",
    "monitors",
    "ops",
    "packs",
    "pipelines",
    "platforms",
    "reconciliations",
    "reference_data",
    "reports",
    "standards",
    "transforms",
    "waves",
)
SUFFIXES = (".json", ".sql", ".yaml", ".yml")

PATTERNS: tuple[tuple[str, str], ...] = (
    ("harness.yaml", "config"),
    ("standards/standards.yaml", "standards"),
    ("standards/rules/*.yaml", "rules"),
    ("standards/waivers.yaml", "waivers"),
    ("packs/*/pack.yaml", "pack"),
    ("packs/*/metrics/*.yaml", "metric"),
    ("packs/*/metrics/fixtures/*/*.yaml", "metric_fixture"),
    ("packs/*/glossary/terms.yaml", "glossary"),
    ("packs/*/checks/*.yaml", "pack_check"),
    ("packs/*/parity-profiles/*.yaml", "parity_profile"),
    ("packs/*/reference-contracts/*.odcs.yaml", "reference_contract"),
    ("platforms/_canonical/functions.yaml", "functions"),
    ("platforms/*/functions.yaml", "function_overrides"),
    ("platforms/*/profile.yaml", "platform_profile"),
    ("platforms/*/typemap.yaml", "typemap"),
    ("catalog/contracts/*/*.odcs.yaml", "contract"),
    ("catalog/products/*/*.odps.yaml", "product"),
    ("catalog/conformed_dimensions.yaml", "conformed_dimensions"),
    ("ingestion/*/*.ingest.yaml", "ingest"),
    *(
        (f"transforms/{layer}/*/{file}", kind)
        for layer in ("staging", "intermediate", "mart")
        for file, kind in (("*.transform.yaml", "transform"), ("*.sql", "canonical_sql"))
    ),
    ("pipelines/*.pipeline.yaml", "pipeline"),
    ("reconciliations/control_figures/*/*.yaml", "control_figure"),
    ("reconciliations/*/*.recon.yaml", "recon"),
    ("monitors/*.monitor.yaml", "monitor"),
    ("governance/roles.yaml", "roles"),
    ("governance/principals.yaml", "principals"),
    ("governance/approval_matrix.yaml", "approval_matrix"),
    ("governance/legal_holds.yaml", "legal_holds"),
    ("governance/policies/access.yaml", "access_policy"),
    ("governance/policies/ai_usage.yaml", "ai_usage_policy"),
    ("governance/policies/change.yaml", "change_policy"),
    ("governance/policies/classification.yaml", "classification_policy"),
    ("governance/policies/purposes.yaml", "purposes_policy"),
    ("governance/policies/residency.yaml", "residency_policy"),
    ("governance/policies/retention.yaml", "retention_policy"),
    ("waves/*.yaml", "wave"),
    ("reference_data/*/*.refdata.yaml", "refdata"),
    ("reference_data/*/*.approval.yaml", "refdata_approval"),
    ("deliveries/*.delivery.yaml", "delivery"),
    ("reports/*/*.report.yaml", "report"),
    ("infrastructure/*/*.resources.yaml", "resources"),
    ("inventory/inventory.yaml", "inventory"),
    ("inventory/plan.yaml", "plan"),
    ("migrations/*/migration.yaml", "manifest"),
    ("migrations/*/legacy/bundle.yaml", "bundle"),
    ("migrations/*/legacy/workbooks/*.workbook.yaml", "workbook_bundle"),
    ("migrations/*/signoffs/*.yaml", "signoff"),
    ("migrations/*/evidence/summary.json", "evidence"),
)

# Known files without a check yet. The problem that owns each one adds its schema.
UNCHECKED = (
    "ops/**",  # operations
    "packs/*/source-systems/**",  # industry-packs, down to `seeds`
    "packs/*/skills/**",
    "packs/*/evals/**",
    "packs/*/seeds/**",
)

# Files that are no artifacts, so lint never reads them.
EXEMPT = (
    "inventory/sources/**",  # legacy scripts and the workbook manifest of the demo
    "inventory/usage/**",
    "packs/*/binding_templates/**",  # tool syntax on purpose (SPEC 15.1)
    "migrations/*/legacy/*.sql",  # legacy SQL keeps its dialect (SPEC 6.6)
    "migrations/*/legacy/snapshot/**",
    "migrations/*/evidence/**",
)

CONTRACT_FOLDERS = {
    "system": "sys",
    "landing": "land",
    "input": "in",
    "legacy": "legacy",
    "target": "mart",
    "reference": "ref",
}


def path_regex(pattern: str) -> re.Pattern[str]:
    """Compile a path pattern. `*` is one path part, `**` is any number of parts."""
    parts = re.split(r"(\*\*|\*)", pattern)
    replace = {"**": ".+", "*": "[^/]+"}
    return re.compile("".join(replace.get(part, re.escape(part)) for part in parts) + r"\Z")


_KINDS = [(path_regex(pattern), kind) for pattern, kind in PATTERNS]
_UNCHECKED = [path_regex(pattern) for pattern in UNCHECKED]
_EXEMPT = [path_regex(pattern) for pattern in EXEMPT]


def kind_of(path: str) -> str | None:
    """Return the artifact kind of a POSIX path relative to the project root."""
    return next((kind for regex, kind in _KINDS if regex.match(path)), None)


def is_unchecked(path: str) -> bool:
    """Tell whether the file is known but belongs to a later problem."""
    return kind_of(path) is None and any(regex.match(path) for regex in _UNCHECKED)


def is_exempt(path: str) -> bool:
    """Tell whether the file is in its place but is no artifact."""
    return kind_of(path) is None and any(regex.match(path) for regex in _EXEMPT)


def is_managed(path: str) -> bool:
    """Tell whether the harness must know this file."""
    if path == "harness.yaml":
        return True
    return path.split("/", 1)[0] in MANAGED and path.lower().endswith(SUFFIXES)


def expected_paths(path: str) -> list[str]:
    """Return the path patterns allowed in the top folder of a path, for hints."""
    top = path.split("/", 1)[0] + "/"
    return [pattern for pattern, _ in PATTERNS if pattern.startswith(top)]
