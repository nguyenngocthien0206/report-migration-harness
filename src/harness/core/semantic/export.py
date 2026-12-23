"""What an export binding could not express: `unsupported.yaml` next to the export (D-004).

An export binding never drops a construct silently. It writes one entry per construct of the
canonical definition that the target format cannot hold: `{metric, construct, detail}`.
"""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

UNSUPPORTED = "unsupported.yaml"


def unsupported_of(out: Path) -> list[str]:
    """The entries of `unsupported.yaml` in `out` as text, in file order; none without the file."""
    path = out / UNSUPPORTED
    if not path.is_file():
        return []
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    return [
        f"{item.get('metric')}: {item.get('construct')} ({item.get('detail')})"
        for item in data.get("unsupported") or []
    ]
