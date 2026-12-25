"""The parity spec of a migration, merged with the parity profile it names (SPEC 5.8, 15.1)."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.legacy import Bundle
from harness.core.artifacts.migration import Parity
from harness.core.artifacts.pack_content import ParityProfile
from harness.core.legacy_oracle.sources import inside
from harness.core.loading import DocumentError, load_document
from harness.core.project import Artifact, Project
from harness.errors import ConfigError

MEASURE_DEFAULTS = ("abs_tolerance", "rel_tolerance")


def profile_of(project: Project, name: str) -> ParityProfile:
    """Read `packs/<pack>/parity-profiles/<name>.yaml` for `<pack>/<name>`."""
    pack, _, profile = name.partition("/")
    path = f"packs/{pack}/parity-profiles/{profile}.yaml"
    artifact = project.artifacts.get(path)
    if artifact is None or not artifact.document:
        known = sorted(
            f"{a.path.split('/')[1]}/{a.path.rsplit('/', 1)[1].removesuffix('.yaml')}"
            for a in project.of("parity_profile")
        )
        raise ConfigError(
            f"The parity profile `{name}` does not exist ({path}). Known: "
            f"{', '.join(known) or 'none'}."
        )
    try:
        return ParityProfile.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not a valid parity profile: {error}") from error


def merged(data: Mapping[str, Any], profile: ParityProfile) -> dict[str, Any]:
    """Fill what the manifest leaves out with the profile's values; the manifest wins."""
    result = copy.deepcopy(dict(data))
    normalize = dict(result.get("normalize") or {})
    for name, value in profile.normalize.model_dump().items():
        normalize.setdefault(name, value)
    result["normalize"] = normalize
    measures = {}
    for name, given in (result.get("measures") or {}).items():
        measure = dict(given or {})
        if not any(key in measure for key in MEASURE_DEFAULTS):
            # The tolerance and its reason come together (PAR-001).
            measure["abs_tolerance"] = profile.measures.abs_tolerance
            measure["rel_tolerance"] = profile.measures.rel_tolerance
            if profile.measures.reason and "reason" not in measure:
                measure["reason"] = profile.measures.reason
        measures[name] = measure
    result["measures"] = measures
    result.setdefault("max_key_mismatch", profile.max_key_mismatch)
    result.setdefault("fail_on_total", profile.fail_on_total)
    return result


def resolve(project: Project, manifest: Artifact) -> Parity:
    """Return the parity spec of a manifest with its profile applied (exit 2 when wrong)."""
    label = str(manifest.data.get("id") or manifest.path)
    data = manifest.data.get("parity")
    if not isinstance(data, Mapping):
        raise ConfigError(f"{label} has no `parity` block (SPEC 5.8).")
    name = data.get("profile")
    if not isinstance(name, str):
        raise ConfigError(f"{label}: `parity.profile` names no profile.")
    try:
        parity = Parity.model_validate(merged(data, profile_of(project, name)))
    except ValidationError as error:
        raise ConfigError(f"{label}: the `parity` block is not valid: {error}") from error
    target = (manifest.data.get("target") or {}).get("contract")
    known = isinstance(target, str) and target in project.by_id("contract")
    check_columns(
        label,
        parity,
        oracle_columns(project, manifest),
        contract_columns(project, target) if known and isinstance(target, str) else None,
        workbook_columns(project, manifest),
    )
    return parity


def check_columns(
    label: str,
    parity: Parity,
    oracle: Iterable[str] | None,
    target: Iterable[str] | None,
    workbook: Iterable[str] = (),
) -> None:
    """Every key, measure and attribute must be an oracle column and a target column.

    A side given as None is not known yet (no bundle, no target contract) and is not checked.
    A measure with a `legacy_expr` may also name a column that a formula of the workbook adds
    (Q-123). Any other name is a mistake, even with an expression.
    """
    added = {name.lower() for name in workbook}
    computed = {
        name.lower()
        for name, rule in parity.measures.items()
        if rule.legacy_expr and name.lower() in added
    }
    pairs = [(pair, False) for pair in (*parity.keys.items(), *parity.attributes.items())]
    pairs += [((name, rule.column), True) for name, rule in parity.measures.items()]
    for side, columns, at in (("oracle result set", oracle, 0), ("target contract", target, 1)):
        if columns is None:
            continue
        names = sorted(columns)
        have = {column.lower() for column in names}
        for pair, is_measure in pairs:
            allowed = have | computed if is_measure and at == 0 else have
            if pair[at].lower() not in allowed:
                raise ConfigError(
                    f"{label}: `{pair[at]}` of `parity` is not a column of the {side}. "
                    f"Columns: {', '.join(names)}."
                )


def workbook_columns(project: Project, manifest: Artifact) -> list[str]:
    """The columns that formulas add to the export, from the workbook bundles of a migration."""
    return sorted(
        {
            str(item["added_column"])
            for bundle in project.of("workbook_bundle")
            if bundle.path.startswith(f"{manifest.folder}/")
            for item in bundle.data.get("formulas") or []
            if isinstance(item, Mapping) and item.get("added_column")
        }
    )


def oracle_columns(project: Project, manifest: Artifact) -> list[str] | None:
    """The columns of the compared result set of `legacy.bundle`, or None without a bundle."""
    legacy = manifest.data.get("legacy") or {}
    relative = legacy.get("bundle") if isinstance(legacy, Mapping) else None
    if not isinstance(relative, str):
        return None
    path = inside(project.root / manifest.folder, relative, "legacy.bundle")
    try:
        bundle = Bundle.model_validate(load_document(path).data)
    except (DocumentError, ValidationError) as error:
        raise ConfigError(f"{manifest.folder}/{relative}: {error}") from error
    wanted = legacy.get("dataset", 0)
    for item in bundle.result_sets:
        if item.index == wanted or item.name == wanted:
            return [column.name for column in item.columns]
    raise ConfigError(f"{manifest.folder}/{relative}: no result set `{wanted}`.")


def contract_columns(project: Project, name: str) -> list[str]:
    """The property names of a contract, in order."""
    found = project.by_id("contract").get(name)
    if found is None:
        raise ConfigError(f"The target contract `{name}` does not exist.")
    columns = []
    for item in found.data.get("schema") or []:
        for prop in (item or {}).get("properties") or []:
            if isinstance(prop, Mapping) and isinstance(prop.get("name"), str):
                columns.append(prop["name"])
    return columns
