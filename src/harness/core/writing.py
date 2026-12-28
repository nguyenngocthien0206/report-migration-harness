"""Write files of the project: whole or not at all, and always the same for the same content."""

from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.nodes import ScalarNode
from ruamel.yaml.representer import SafeRepresenter
from ruamel.yaml.scalarstring import SingleQuotedScalarString

from harness.core.loading import DocumentError, parse_yaml


class _Representer(SafeRepresenter):
    """Writes a `SingleQuotedScalarString` with its quotes."""


def _quoted(representer: SafeRepresenter, text: SingleQuotedScalarString) -> ScalarNode:
    return representer.represent_scalar("tag:yaml.org,2002:str", str(text), style="'")


_Representer.add_representer(SingleQuotedScalarString, _quoted)


def to_yaml(data: Any, header: str) -> str:
    """Return YAML below a comment line. Keys keep their order, and a short list stays short."""
    yaml = YAML(typ="safe", pure=True)
    yaml.Representer = _Representer
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.sort_base_mapping_type_on_output = False  # type: ignore[assignment]
    yaml.width = 10**6
    stream = io.StringIO()
    yaml.dump(data, stream)
    return f"# {header}\n{stream.getvalue()}"


def parsed(text: str) -> Any:
    """Return the data of a YAML text, or None when it cannot be read."""
    try:
        return parse_yaml(text.replace("\r\n", "\n")).data
    except DocumentError:
        return None


def write_bytes(path: Path, content: bytes) -> bool:
    """Write the whole file or nothing. Return whether the content changed."""
    if path.is_file() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(content)
    temporary = Path(file.name)
    umask = os.umask(0)
    os.umask(umask)
    temporary.chmod(path.stat().st_mode if path.exists() else 0o666 & ~umask)
    temporary.replace(path)
    return True


def write_text(path: Path, text: str) -> bool:
    """Write UTF-8 text with LF line endings. Return whether the content changed."""
    return write_bytes(path, text.encode("utf-8"))
