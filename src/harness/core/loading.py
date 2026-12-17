"""Reads YAML and JSON artifacts and remembers the line of every value."""

from __future__ import annotations

import datetime as dt
import functools
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from harness.errors import CheckFailedError

type DataPath = tuple[str | int, ...]


def step_into(data: Any, part: str | int) -> tuple[bool, Any]:
    """Tell whether a mapping or list has this key or index, and return the value."""
    if isinstance(data, dict) and part in data:
        return True, data[part]
    if isinstance(data, list) and isinstance(part, int) and 0 <= part < len(data):
        return True, data[part]
    return False, None


class DocumentError(CheckFailedError):
    """A file cannot be read as one YAML or JSON document."""

    def __init__(self, message: str, line: int | None = None) -> None:
        self.line = line
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Document:
    """Plain data (text, numbers, lists, dicts) and the line of every key and item."""

    data: Any
    lines: Mapping[DataPath, int] = field(default_factory=dict)

    def line(self, path: DataPath) -> int | None:
        """Return the line of a value, or of its closest parent that has one."""
        while path and path not in self.lines:
            path = path[:-1]
        return self.lines.get(path)


def _yaml() -> YAML:
    # The C parser rejects plain values such as `agent:claude` inside `{}` or `[]`.
    return YAML(typ="safe", pure=True)


def _collect_lines(node: Node, path: DataPath, lines: dict[DataPath, int]) -> None:
    if isinstance(node, MappingNode):
        for key, value in node.value:
            if key.tag.endswith(":merge"):
                raise DocumentError("Merge keys (`<<`) are not supported.", key.start_mark.line + 1)
            if not key.tag.endswith(":str"):
                shown = f"`{key.value}`" if isinstance(key, ScalarNode) else "with several parts"
                message = f"Key {shown} is not text. Put it in quotes."
                raise DocumentError(message, key.start_mark.line + 1)
            child = (*path, str(key.value))
            lines[child] = key.start_mark.line + 1
            _collect_lines(value, child, lines)
    elif isinstance(node, SequenceNode):
        for index, item in enumerate(node.value):
            child = (*path, index)
            lines[child] = item.start_mark.line + 1
            _collect_lines(item, child, lines)


def _plain(value: Any, path: DataPath, lines: Mapping[DataPath, int]) -> Any:
    """Turn dates into text and reject what JSON cannot hold."""
    if isinstance(value, dict):
        return {key: _plain(item, (*path, key), lines) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item, (*path, index), lines) for index, item in enumerate(value)]
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, float) and value not in (float("inf"), float("-inf")) and value == value:
        return value
    if value is None or isinstance(value, str | int):
        return value
    line = lines.get(path)
    raise DocumentError(f"Value `{value}` has no JSON form.", line)


@functools.lru_cache(maxsize=1024)
def parse_yaml(text: str) -> Document:
    """Parse one YAML document. Equal text gives the same document, which nobody changes."""
    try:
        yaml = _yaml()
        node = yaml.compose(text)
        lines: dict[DataPath, int] = {(): 1}
        if node is not None:
            _collect_lines(node, (), lines)
        data = None if node is None else yaml.constructor.construct_document(node)
    except MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        problem = str(error.problem or error.context).split("\n")[0].strip()
        if problem == "but found another document":
            problem = "the file holds more than one document"
        raise DocumentError(f"Invalid YAML: {problem}.", mark.line + 1 if mark else None) from error
    except (YAMLError, ValueError, TypeError, RecursionError) as error:
        raise DocumentError(f"Invalid YAML: {str(error).splitlines()[0]}") from error
    return Document(_plain(data, (), lines), lines)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(data) != len(pairs):
        keys = [key for key, _ in pairs]
        twice = next(key for key in keys if keys.count(key) > 1)
        raise DocumentError(f"Key `{twice}` is written twice.")
    return data


def _no_constant(name: str) -> Any:
    raise DocumentError(f"Value `{name}` is not valid JSON.")


def parse_json(text: str) -> Document:
    """Parse one JSON document. Its values have no line numbers."""
    try:
        data = json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_no_constant)
    except json.JSONDecodeError as error:
        raise DocumentError(f"Invalid JSON: {error.msg}.", error.lineno) from error
    except RecursionError as error:
        raise DocumentError("Invalid JSON: nested too deeply.") from error
    return Document(data)


def decode(content: bytes) -> str:
    """Decode a UTF-8 file. Lines end with LF afterwards."""
    try:
        return content.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as error:
        raise DocumentError("The file is not UTF-8 text.") from error


def read_text(path: Path) -> str:
    """Read a UTF-8 file."""
    try:
        return decode(path.read_bytes())
    except OSError as error:
        raise DocumentError(f"The file cannot be read: {error.strerror}.") from error


def load_document(path: Path) -> Document:
    """Read and parse a YAML or JSON file."""
    text = read_text(path)
    return parse_json(text) if path.suffix == ".json" else parse_yaml(text)
