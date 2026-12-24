"""PCK-001 and PCK-002 (SPEC 14): a pack is what it says it provides, and metrics have fixtures.

PCK-003, a formula change without a major bump, needs the base branch, so the guard checks it.
The currency of a metric (PCK-001 too) is in `currency.py`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from harness.core.lint.currency import check_currency
from harness.core.lint.findings import finding
from harness.core.project import Artifact, Project, find
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of
from harness.errors import ConfigError
from harness.interfaces import Finding

VALID = "PCK-001"
FIXTURES = "PCK-002"
MIN_FIXTURES = 3  # SPEC 15.3: normal, boundary, edge case
REFERENCE = "V2/reference"

# Families of the rule ids of SPEC 14 and later sections. A migration id with such a prefix,
# such as CON-001, would read as a rule id in findings and waivers (D-053).
RULE_FAMILIES = frozenset(
    {
        "CON", "DLV", "DOC", "GOV", "ING", "LGC", "MOD", "NAM", "NEU", "PAR", "PCK", "PHY",
        "PRD", "PRS", "PRV", "RDM", "REC", "RPT", "SEC", "SGN", "SQL", "TRF",
    }
)  # fmt: skip

# A list of `provides` and where its files are, relative to the pack folder.
PROVIDED = {
    "metrics": ("metrics/", ".yaml"),
    "checks": ("checks/", ".yaml"),
    "parity_profiles": ("parity-profiles/", ".yaml"),
    "reference_contracts": ("reference-contracts/", ".odcs.yaml"),
}


def check_pack(project: Project, pack: Artifact) -> Iterator[Finding]:
    """Compare `provides` with the files of the pack, both ways."""
    folder = pack.folder
    provides = _mapping(pack.data.get("provides"))
    for key, (sub, suffix) in PROVIDED.items():
        value = provides.get(key)
        listed: list[Any] = value if isinstance(value, list) else []
        prefix = f"{folder}/{sub}"
        present = {
            path.removeprefix(prefix).removesuffix(suffix)
            for path in project.files
            if path.startswith(prefix) and path.endswith(suffix) and "/" not in path[len(prefix) :]
        }
        for index, name in enumerate(listed):
            if isinstance(name, str) and name not in present:
                yield finding(
                    pack,
                    ("provides", key, index),
                    VALID,
                    f"`{name}` is listed under `provides.{key}`, but `{sub}{name}{suffix}` "
                    "does not exist.",
                    "Add the file or remove the name.",
                )
        for name in sorted(present - {name for name in listed if isinstance(name, str)}):
            yield finding(
                pack,
                ("provides", key),
                VALID,
                f"`{sub}{name}{suffix}` is not listed under `provides.{key}`.",
                "List every file the pack ships, so users can find it.",
            )
    yield from _glossary_count(project, pack, provides)
    yield from _id_prefix(project, pack, provides)


def _id_prefix(project: Project, pack: Artifact, provides: dict[str, Any]) -> Iterator[Finding]:
    """A pack with migrations has an id prefix, and no other pack has the same (D-053)."""
    prefix = pack.data.get("id_prefix")
    if prefix is None and provides.get("evals"):
        yield finding(
            pack,
            ("provides", "evals"),
            VALID,
            "The pack has evals but no `id_prefix`; its migrations need one (SPEC 15.1).",
            "Add `id_prefix`: 2 to 5 capital letters that no other pack uses.",
        )
    if not isinstance(prefix, str):
        return
    families = RULE_FAMILIES | _project_families(project)
    if prefix in families:
        yield finding(
            pack,
            ("id_prefix",),
            VALID,
            f"`id_prefix` {prefix} is a family of rule ids; `{prefix}-001` would read as a rule.",
            "Choose another prefix.",
        )
    for path, value in find(pack.data, "provides.evals.*"):
        if isinstance(value, str) and not value.startswith(f"{prefix}-"):
            yield finding(
                pack, path, VALID, f"Eval `{value}` does not use the pack's prefix `{prefix}-`."
            )
    others = sorted(
        str(other.data.get("name"))
        for other in project.of("pack")
        if other.path != pack.path and other.data.get("id_prefix") == prefix
    )
    if others:
        yield finding(
            pack,
            ("id_prefix",),
            VALID,
            f"`id_prefix` {prefix} is also used by {', '.join(others)}.",
            "Every pack needs its own prefix, so migration ids never clash.",
        )


def _glossary_count(
    project: Project, pack: Artifact, provides: dict[str, Any]
) -> Iterator[Finding]:
    glossary = project.artifacts.get(f"{pack.folder}/glossary/terms.yaml")
    terms = glossary.data.get("terms") if glossary and isinstance(glossary.data, dict) else None
    count = len(terms) if isinstance(terms, list) else 0
    declared = provides.get("glossary_terms", 0)
    if declared != count:
        yield finding(
            pack,
            ("provides", "glossary_terms") if "glossary_terms" in provides else ("provides",),
            VALID,
            f"`provides.glossary_terms` is {declared}, but glossary/terms.yaml has {count} terms.",
            f"Write {count}.",
        )


def check_glossary(project: Project, glossary: Artifact) -> Iterator[Finding]:
    """Term ids are unique, and `related` names terms of the same file."""
    ids: dict[str, int] = {}
    for path, value in find(glossary.data, "terms.*.id"):
        if isinstance(value, str):
            if value in ids:
                yield finding(glossary, path, VALID, f"Term `{value}` is defined twice.")
            ids.setdefault(value, 0)
    for path, value in find(glossary.data, "terms.*.related.*"):
        if isinstance(value, str) and value not in ids:
            yield finding(
                glossary, path, VALID, f"`related` names `{value}`, which is no term here."
            )


def check_pack_check(project: Project, check: Artifact) -> Iterator[Finding]:
    """The id is the file name, the SQL is canonical, and the examples pass and fail."""
    data = check.data
    name = check.path.rsplit("/", 1)[-1].removesuffix(".yaml")
    if data.get("id") != name:
        yield finding(
            check, ("id",), VALID, f"The id `{data.get('id')}` is not the file name `{name}`."
        )
    aliases = set(_mapping(data.get("inputs")))
    params = set(_mapping(data.get("params")))
    yield from _sql(project, check, aliases, params)
    counts = [
        item.get("violations") for item in data.get("examples") or [] if isinstance(item, dict)
    ]
    if 0 not in counts or not any(isinstance(n, int) and n > 0 for n in counts):
        yield finding(
            check,
            ("examples",),
            VALID,
            "The examples need one case without violations and one with violations.",
        )
    for path, value in find(data, "examples.*.inputs"):
        for alias in sorted(set(_mapping(value)) - aliases):
            yield finding(check, (*path, alias), VALID, f"`{alias}` is no input of the check.")
    for path, value in find(data, "examples.*.params"):
        for param in sorted(set(_mapping(value)) - params):
            yield finding(check, (*path, param), VALID, f"`{param}` is no parameter of the check.")


def _sql(
    project: Project, check: Artifact, aliases: set[str], params: set[str]
) -> Iterator[Finding]:
    text = check.data.get("sql")
    if not isinstance(text, str):
        return
    try:
        functions = catalog_of(project)
    except ConfigError as error:
        yield finding(check, ("sql",), VALID, str(error))
        return
    context = SqlContext(
        path=check.path,
        layer="check",
        aliases=frozenset(aliases),
        parameters=frozenset(params),
        functions=functions,
    )
    for item in check_sql(text, context):
        line = item.location.rpartition(":")[2]
        where = f" (line {line} of the SQL)" if line.isdigit() else ""
        yield finding(check, ("sql",), VALID, f"{item.message}{where}", item.hint)


def check_profile(project: Project, profile: Artifact) -> Iterator[Finding]:
    """The name is the file name."""
    name = profile.path.rsplit("/", 1)[-1].removesuffix(".yaml")
    if profile.data.get("name") != name:
        message = f"The name `{profile.data.get('name')}` is not the file name `{name}`."
        yield finding(profile, ("name",), VALID, message)


def check_metric_fixtures(project: Project, metric: Artifact) -> Iterator[Finding]:
    """At least three fixtures, all listed, and the edge cases written down (Q-050)."""
    listed = [value for _, value in find(metric.data, "fixtures.*") if isinstance(value, str)]
    own = f"fixtures/{metric.data.get('id')}/"
    yield from _fixture_entries(metric, own)
    # Each file counts once, and only the metric's own fixtures count.
    existing = sorted(
        {
            path
            for path in listed
            if path.startswith(own) and project.has_file(f"{metric.folder}/{path}")
        }
    )
    if len(existing) < MIN_FIXTURES:
        absent = [path for path in listed if path.startswith(own) and path not in existing]
        detail = f" Listed but missing: {', '.join(absent)}." if absent else ""
        yield finding(
            metric,
            ("fixtures",),
            FIXTURES,
            f"`{metric.data.get('id')}` has {len(existing)} fixture files; it needs at least "
            f"{MIN_FIXTURES}: a normal case, a boundary and an edge case (SPEC 15.3).{detail}",
        )
    if not metric.data.get("edge_cases"):
        yield finding(
            metric,
            ("edge_cases",),
            FIXTURES,
            "`edge_cases` is empty; write the edge cases that a fixture covers (Q-050).",
        )
    folder = f"{metric.folder}/fixtures/{metric.data.get('id')}/"
    named = {f"{metric.folder}/{path}" for path in listed}
    for path in sorted(p for p in project.files if p.startswith(folder) and p.endswith(".yaml")):
        if path not in named:
            relative = path.removeprefix(f"{metric.folder}/")
            yield finding(
                metric,
                ("fixtures",),
                FIXTURES,
                f"Fixture `{relative}` is not listed in `fixtures`.",
            )


def check_metric(project: Project, metric: Artifact) -> Iterator[Finding]:
    """PCK-002, and PCK-001 for the currency."""
    yield from check_metric_fixtures(project, metric)
    yield from check_currency(project, metric)


def _project_families(project: Project) -> set[str]:
    """Return the families of the rule ids the project's rule files define."""
    return {
        value.partition("-")[0]
        for rules in project.of("rules")
        for _, value in find(rules.data, "rules.*.id")
        if isinstance(value, str)
    }


def check_manifest_prefix(project: Project, manifest: Artifact) -> Iterator[Finding]:
    """The id of a migration uses the `id_prefix` of its pack (D-053)."""
    name, pack_name = manifest.data.get("id"), manifest.data.get("pack")
    pack = next((item for item in project.of("pack") if item.data.get("name") == pack_name), None)
    prefix = pack.data.get("id_prefix") if pack else None
    if pack is not None and prefix is None:
        yield finding(
            manifest,
            ("pack",),
            REFERENCE,
            f"Pack `{pack_name}` has no `id_prefix`, so its migrations have no ids (D-053).",
            "Add `id_prefix` to the pack.",
        )
    if isinstance(name, str) and isinstance(prefix, str) and not name.startswith(f"{prefix}-"):
        yield finding(
            manifest,
            ("id",),
            REFERENCE,
            f"`{name}` belongs to pack `{pack_name}`, whose migrations start with `{prefix}-`.",
            "Use the pack's prefix, or name the pack the migration belongs to.",
        )


def _fixture_entries(metric: Artifact, own: str) -> Iterator[Finding]:
    """A fixture is listed once, and lives in the folder of its own metric."""
    seen: set[str] = set()
    for path, value in find(metric.data, "fixtures.*"):
        if not isinstance(value, str):
            continue
        if not value.startswith(own):
            yield finding(
                metric,
                path,
                FIXTURES,
                f"Fixture `{value}` is not in `{own}`; it does not count for this metric.",
                "Write a fixture of this metric in its own folder.",
            )
        elif value in seen:
            yield finding(metric, path, FIXTURES, f"Fixture `{value}` is listed twice.")
        seen.add(value)


def _mapping(value: object) -> dict[str, Any]:
    """Return a mapping, or an empty one when the schema check already reports a wrong type."""
    return value if isinstance(value, dict) else {}


PACK_CHECKS: dict[str, Callable[[Project, Artifact], Iterator[Finding]]] = {
    "glossary": check_glossary,
    "manifest": check_manifest_prefix,
    "metric": check_metric,
    "pack": check_pack,
    "pack_check": check_pack_check,
    "parity_profile": check_profile,
}
