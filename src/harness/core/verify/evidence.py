"""Evidence of one verify run: `migrations/<ID>/evidence/summary.json` (SPEC 5.10).

Secrets never reach the evidence (SEC-003): every value of a secret that the project's
connections name is replaced by `***` in every text, and the secrets themselves are never kept.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from importlib.metadata import PackageNotFoundError, packages_distributions, version
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from harness import __version__
from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.evidence import Evidence
from harness.core.git import resolve
from harness.core.oracle import file_digest, oracle_hash
from harness.core.packs.lock import read_lock
from harness.core.project import Artifact, Project
from harness.core.protection import main_state
from harness.core.registry import discover_bindings, load
from harness.core.verify.scope import EVIDENCE, SUMMARY, inputs_hash, migration_files
from harness.core.verify.steps import ORDER, StepResult
from harness.errors import ConfigError, HarnessError

REFERENCE_ENGINE = "duckdb"
# Variables that hold a secret by their name, although `harness.yaml` does not name them.
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)$", re.IGNORECASE)
URL_PASSWORD = re.compile(r"[a-z][a-z0-9+.-]*://[^\s/:@]*:([^\s/@]+)@", re.I)
LONG_ENOUGH = 8  # a shorter value would cut ordinary words out of the evidence
NO_COMMIT = "0000000"  # outside Git: the evidence names no commit


def summary_path(manifest: Artifact) -> str:
    """Where the evidence of a migration's last verify run lives."""
    return f"{manifest.folder}/{EVIDENCE}/{SUMMARY}"


def compose(
    project: Project,
    config: ProjectConfig,
    manifest: Artifact,
    steps: Mapping[str, StepResult],
    bindings: Sequence[tuple[str, str]],
    rendered: Mapping[str, str],
    started: datetime,
    finished: datetime,
    secrets: Iterable[str] = (),
    parity: Sequence[Mapping[str, Any]] = (),
    recons: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Return the evidence document, validated against its model, with secrets masked."""
    failed = any(step.status == "fail" for step in steps.values())
    state = main_state(manifest.data) or "inventoried"
    document: dict[str, Any] = {
        "harness_version": __version__,
        "run_id": uuid.uuid4().hex,
        "git_sha": _commit(project.root),
        "started_at": _stamp(started),
        "finished_at": _stamp(finished),
        "migration": str(manifest.data.get("id")),
        "platform": REFERENCE_ENGINE,
        "reference_engine": REFERENCE_ENGINE,
        "status": "fail" if failed else "pass",
        "versions": {
            "standards": _standards_version(project),
            "packs": {
                name: {"version": entry.get("version"), "sha256": entry.get("sha256")}
                for name, entry in sorted((read_lock(project.root) or {}).items())
            },
            "contracts": _contracts(project, manifest),
            "platform_profiles": {REFERENCE_ENGINE: _profile_version(project)},
            "bindings": [_binding(layer, name) for layer, name in bindings],
        },
        "hashes": {
            "oracle": oracle_hash(project, manifest, state),
            "inputs": inputs_hash(project, manifest),
            "rendered": _listing_hash(rendered),
        },
        "steps": [_step(steps[step]) for step in ORDER if step in steps],
        "parity": {"cases": [dict(case) for case in parity]},
        "reconciliation": {"recons": [dict(item) for item in recons]},
    }
    masked = mask(document, [value for value in secrets if value])
    return Evidence.model_validate(masked).model_dump(mode="json", exclude_none=True)


def write(project: Project, manifest: Artifact, document: Mapping[str, Any]) -> str:
    """Write the evidence, keys in a stable order; return its path."""
    path = summary_path(manifest)
    target = project.root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def secret_values(config: ProjectConfig, environ: Mapping[str, str]) -> list[str]:
    """The values of every secret that `harness.yaml` names, and those the environment holds.

    A `*_secret_ref` is resolved through the project's secrets binding, as the connections resolve
    it; a secret that is not set cannot leak and is skipped. A variable named like a secret counts
    too, such as the key of an agent, and so does the password inside a URL.
    """
    resolver = load("secrets", config.secrets.binding)(environ)
    found = set()
    for name in set(_secret_refs(config.model_dump(mode="json"))):
        try:
            value = resolver.resolve(name)
        except HarnessError:
            continue
        if value:
            found.add(value)
            found.update(_passwords(value))
    for name, value in environ.items():
        if SECRET_NAME.search(name) and len(value) >= LONG_ENOUGH:
            found.add(value)
        found.update(item for item in _passwords(value) if len(item) >= LONG_ENOUGH)
    return sorted(found, key=len, reverse=True)


def _passwords(text: str) -> set[str]:
    """Return the password of a URL, as it is written and as it is meant."""
    written = URL_PASSWORD.findall(text)
    return {item for one in written for item in (one, unquote(one))}


def _secret_refs(data: Any) -> Iterable[str]:
    if isinstance(data, dict):
        for key, value in data.items():
            if str(key).endswith("_secret_ref") and isinstance(value, str):
                yield value
            else:
                yield from _secret_refs(value)
    elif isinstance(data, list):
        for value in data:
            yield from _secret_refs(value)


def mask(value: Any, secrets: Sequence[str]) -> Any:
    """Replace every secret value inside texts with `***`."""
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "***")
        return value
    if isinstance(value, dict):
        return {key: mask(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [mask(item, secrets) for item in value]
    return value


def _step(step: StepResult) -> dict[str, Any]:
    found: dict[str, Any] = {
        "id": step.id,
        "name": step.name,
        "status": step.status,
        "duration_ms": step.duration_ms,
        "findings": [
            {
                "rule": item.rule,
                "severity": item.severity,
                "message": item.message,
                "hint": item.hint,
                "location": item.location,
            }
            for item in step.findings
        ],
    }
    if step.artifacts:
        found["artifacts"] = list(step.artifacts)
    if step.notes:
        found["note"] = " ".join(step.notes)
    return found


def _binding(layer: str, name: str) -> dict[str, Any]:
    info = next(item for item in discover_bindings(layer) if item.name == name)
    tools: dict[str, str] = {}
    distributions = packages_distributions()
    # A binding that runs on the reference engine itself names no module: its tool is DuckDB.
    for module in info.modules or (REFERENCE_ENGINE,):
        for dist in distributions.get(module.partition(".")[0], []):
            try:
                tools[dist] = version(dist)
            except PackageNotFoundError:
                continue
    return {
        "layer": layer,
        "name": name,
        "version": _version(getattr(load(layer, name), "version", None), f"binding `{name}`"),
        "tools": dict(sorted(tools.items())),
    }


def _contracts(project: Project, manifest: Artifact) -> dict[str, str]:
    found = {}
    for path in migration_files(project, manifest):
        artifact = project.artifacts.get(path)
        if artifact is not None and artifact.kind == "contract" and artifact.data.get("id"):
            found[str(artifact.data["id"])] = _version(artifact.data.get("version"), path)
    return dict(sorted(found.items()))


def check_versions(project: Project) -> None:
    """Fail before any step runs when the evidence could not record a version."""
    _standards_version(project)
    _profile_version(project)


def _standards_version(project: Project) -> str:
    path = "standards/standards.yaml"
    artifact = project.artifacts.get(path)
    return _version(artifact.data.get("version") if artifact else None, path)


def _profile_version(project: Project) -> str:
    path = f"platforms/{REFERENCE_ENGINE}/profile.yaml"
    artifact = project.artifacts.get(path)
    return _version(artifact.data.get("version") if artifact else None, path)


def _version(value: object, what: str) -> str:
    """A version the evidence records; none is made up when it is missing."""
    if value is None or value == "":
        raise ConfigError(f"{what} has no `version`, so the evidence cannot record it.")
    return str(value)


def tree_hash(folder: Path) -> str:
    """The hash of every file below a folder, by path, LF line endings for text."""
    files = sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
    lines = [f"{file_digest(file)}  {file.relative_to(folder).as_posix()}\n" for file in files]
    return f"sha256:{hashlib.sha256(''.join(lines).encode()).hexdigest()}"


def _listing_hash(digests: Mapping[str, str]) -> str:
    """The hash of the renders by name; each was hashed right after rendering, before a run."""
    lines = "".join(f"{digest}  {name}\n" for name, digest in sorted(digests.items()))
    return f"sha256:{hashlib.sha256(lines.encode()).hexdigest()}"


def _commit(root: Path) -> str:
    try:
        return resolve(root, "HEAD")
    except HarnessError:
        return NO_COMMIT


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
