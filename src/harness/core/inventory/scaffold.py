"""Create the folders of planned migrations (SPEC 5.3, 6.1)."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from harness.core.inventory.plan import FIRST_STATE, migrations_of, missing_in
from harness.core.lint import check_artifact
from harness.core.loading import parse_yaml
from harness.core.project import Artifact, Project
from harness.core.writing import to_yaml, write_text
from harness.errors import CheckFailedError

HEADER = "created by harness inventory plan --create; only `harness state set` changes the status"
TOOL = "sqlserver_object"


class Scaffold(NamedTuple):
    """What `--create` did with each entry of the plan."""

    created: list[dict[str, str]]
    skipped: list[dict[str, Any]]
    existing: list[str]


def slug(title: str) -> str:
    """Return a title as a folder name: `Doanh thu tháng` gives `doanh-thu-thang`."""
    plain = title.replace("đ", "d").replace("Đ", "D")
    letters = unicodedata.normalize("NFKD", plain).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", letters.lower())[:60].strip("-") or "report"


def manifest_of(entry: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Return the first manifest of a migration."""
    legacy: dict[str, Any] = {
        "system": entry["system"],
        "tool": TOOL,
        "object": entry["object"],
        "dataset": entry["dataset"],
    }
    if entry["upstream"]:
        legacy["upstream"] = [
            {"object": name, "decision": "transform"} for name in entry["upstream"]
        ]
    history = {
        "from": None,
        "to": FIRST_STATE,
        "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "by": "harness",
        "note": "inventory plan --create",
    }
    names = ("id", "title", "pack", "owner", "reviewers", "priority", "regulatory")
    return {
        **{name: entry[name] for name in names},
        "status": FIRST_STATE,
        "history": [history],
        "legacy": legacy,
    }


def create(project: Project, plan: dict[str, Any], now: datetime) -> Scaffold:
    """Create every complete entry that has no migration yet. All of them, or none."""
    known, ids = migrations_of(project), project.ids("manifest")
    # A folder without a manifest that can be read still belongs to its migration.
    folders = {
        match[1]
        for path in project.root.glob("migrations/*")
        if (match := re.match(r"([A-Z]+-\d+)(-|$)", path.name))
    }
    result = Scaffold([], [], [])
    files: dict[str, str] = {}
    for entry in plan["migrations"]:
        key = (entry["object"].lower(), entry["dataset"])
        if key in known:
            result.existing.append(known[key])
            continue
        missing = missing_in(entry)
        reason = f"fill {', '.join(missing)}" if missing else ""
        if not missing and entry["id"] in (ids | folders):
            missing, reason = ["id"], f"{entry['id']} belongs to another migration, choose an id"
        if missing:
            named = {"object": entry["object"], "dataset": entry["dataset"]}
            result.skipped.append({**named, "missing": missing, "reason": reason})
            continue
        ids = {*ids, entry["id"]}
        path = f"migrations/{entry['id']}-{slug(entry['title'])}/migration.yaml"
        files[path] = to_yaml(manifest_of(entry, now), HEADER)
        result.created.append({"id": entry["id"], "path": path.rpartition("/")[0]})
    _check(project, files)
    for path, text in files.items():
        write_text(project.root / path, text)
    return result


def _check(project: Project, files: dict[str, str]) -> None:
    """Refuse a manifest that lint would refuse, before anything is written."""
    added = {
        path: Artifact(path, "manifest", text, parse_yaml(text)) for path, text in files.items()
    }
    after = Project(
        Path(project.root),
        {**project.artifacts, **added},
        project.unchecked,
        project.unknown,
        tuple(sorted((*project.files, *files))),
    )
    problems = [
        f"{artifact.data['id']}: {found.message}"
        for artifact in added.values()
        for found in check_artifact(after, artifact)
        if found.severity == "error"
    ]
    if problems:
        raise CheckFailedError(
            "Nothing was created. The plan needs a fix:\n- " + "\n- ".join(problems)
        )
