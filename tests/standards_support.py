"""Helpers for the tests of `standards`: patches of the example project and finding matchers.

A golden case is a list of patch operations applied to a copy of `tests/fixtures/examples`:

- `{file, set: <data path>, value: <any>}` sets a value (the last key is created when missing);
- `{file, remove: <data path>}` removes a key or a list item, which must exist;
- `{file, write: <text>}` creates or replaces a whole file;
- `{file, delete: true}` deletes a file, which must exist.

Data paths are dotted keys with `[n]` indexes, such as `schema[0].properties[2].synonyms`.

An expected finding names its place by `location` (`path:line`, exact), by `file` and `at` (a data
path whose line is read from the patched file, so edits of the examples do not break it), or by
`file` alone (the location starts with it; a folder ending in `/` matches every file in it).
An optional `message` is a text that the message must contain, such as the line of a CSV.
YAML is patched with ruamel.yaml round-trip, wide lines and the indentation of the examples, so
comments stay and the lines of untouched values do not move.
"""

from __future__ import annotations

import io
import re
import shutil
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures" / "examples"
GOLDEN = ROOT / "tests" / "golden" / "standards"
TODAY = date(2026, 12, 22)

MANIFEST = "migrations/RET-001-monthly-net-revenue/migration.yaml"
ANALYSIS = "migrations/RET-001-monthly-net-revenue/analysis.md"
TARGET = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
INPUT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
LANDING = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
SYSTEM = "catalog/contracts/system/sys.sales.sales_order.odcs.yaml"
REFERENCE = "catalog/contracts/reference/ref.telco.recharge_channel_map.odcs.yaml"
WAIVERS = "standards/waivers.yaml"
RULES = "standards/rules"

_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")

type DataPath = list[str | int]


def parse_path(text: str) -> DataPath:
    """Split `a.b[2].c` into `["a", "b", 2, "c"]`."""
    parts: DataPath = []
    position = 0
    for match in _PART.finditer(text):
        between = text[position : match.start()]
        assert between in ("", "."), f"bad data path {text!r} at {position}"
        key, index = match.groups()
        parts.append(int(index) if index is not None else key)
        position = match.end()
    assert position == len(text) and parts, f"bad data path {text!r}"
    return parts


def _yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.width = 4096
    # `schema:\n  - name` and `  members:\n    - username` both come out unchanged.
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _parent(data: Any, path: DataPath, file: str) -> Any:
    node = data
    for part in path[:-1]:
        try:
            node = node[part]
        except (KeyError, IndexError, TypeError) as error:
            raise AssertionError(f"{file}: no `{part}` on the way to {path}") from error
    return node


def _patch_yaml(path: Path, operation: Mapping[str, Any]) -> None:
    yaml = _yaml()
    data = yaml.load(path.read_text(encoding="utf-8"))
    file = str(operation["file"])
    if "set" in operation:
        parts = parse_path(str(operation["set"]))
        parent = _parent(data, parts, file)
        last = parts[-1]
        if isinstance(last, int):
            assert last < len(parent), f"{file}: index {last} out of range in {parts}"
        parent[last] = operation["value"]
    else:
        parts = parse_path(str(operation["remove"]))
        parent = _parent(data, parts, file)
        last = parts[-1]
        if isinstance(last, int):
            assert last < len(parent), f"{file}: index {last} out of range in {parts}"
        else:
            assert last in parent, f"{file}: `{last}` does not exist in {parts}"
        del parent[last]
    out = io.StringIO()
    yaml.dump(data, out)
    path.write_text(out.getvalue(), encoding="utf-8")


def apply_patch(root: Path, operations: Iterable[Mapping[str, Any]]) -> None:
    """Apply patch operations to the project at `root`."""
    for operation in operations:
        file = str(operation["file"])
        path = root / file
        if "write" in operation:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(operation["write"]), encoding="utf-8")
        elif operation.get("delete") is True:
            assert path.is_file(), f"{file} does not exist; nothing to delete"
            path.unlink()
        elif "set" in operation or "remove" in operation:
            assert path.is_file(), f"{file} does not exist; nothing to patch"
            _patch_yaml(path, operation)
        else:
            raise AssertionError(f"unknown patch operation {dict(operation)}")


def copy_examples(target: Path) -> Path:
    """Copy the example project, so a test can break it."""
    return Path(shutil.copytree(EXAMPLES, target))


def line_at(root: Path, file: str, path: str) -> str:
    """Return `file:line` of the key or list item at a data path, which must exist."""
    from harness.core.loading import parse_yaml

    document = parse_yaml((root / file).read_text(encoding="utf-8"))
    parts = tuple(parse_path(path))
    assert parts in document.lines, f"{file} has no `{path}`"
    return f"{file}:{document.lines[parts]}"


def resolve(root: Path, expected: Mapping[str, Any]) -> dict[str, Any]:
    """Turn `file` and `at` into an exact `location`."""
    item = dict(expected)
    if "at" in item:
        item["location"] = line_at(root, str(item.pop("file")), str(item.pop("at")))
    return item


def location_matches(location: str, expected: Mapping[str, Any]) -> bool:
    """Compare a finding location with `location` (exact) or `file` (a prefix of it)."""
    if "location" in expected:
        return location == expected["location"]
    file = str(expected["file"])
    if file.endswith("/"):
        return location.startswith(file)
    return location == file or location.startswith(f"{file}:")


def finding_matches(item: Any, expected: Mapping[str, Any], severity: str) -> bool:
    """Tell whether a StandardsFinding is the expected one.

    `layer` defaults to core, `waived_by` to None (not waived) and `severity` to the severity of
    the effective rule.
    """
    finding = item.finding
    return (
        location_matches(finding.location, expected)
        and item.layer == expected.get("layer", "core")
        and item.waived_by == expected.get("waived_by")
        and finding.severity == expected.get("severity", severity)
        and str(expected.get("message", "")) in finding.message
    )


def show(items: Sequence[Any]) -> str:
    """Print findings for an assertion message."""
    return (
        "\n".join(
            f"  {i.finding.rule} {i.finding.severity} {i.finding.location} layer={i.layer} "
            f"waived_by={i.waived_by}: {i.finding.message}"
            for i in items
        )
        or "  (none)"
    )


def registered_plugins() -> dict[str, Any]:
    """Return the built-in plugins by rule id; importing their package registers them."""
    import harness.core.standards.rules  # noqa: F401
    from harness.core.standards.registry import PLUGINS

    return dict(PLUGINS)


def rename(file: str, path: str, value: Any) -> dict[str, Any]:
    """Return a `set` operation, the most common patch of the tests."""
    return {"file": file, "set": path, "value": value}


def write_rules(root: Path, name: str, rules: Sequence[Mapping[str, Any]]) -> str:
    """Write `standards/rules/<name>.yaml` with these rules and return its path."""
    yaml = _yaml()
    out = io.StringIO()
    yaml.dump({"version": "1.0.0", "rules": [dict(rule) for rule in rules]}, out)
    file = f"{RULES}/{name}.yaml"
    (root / file).parent.mkdir(parents=True, exist_ok=True)
    (root / file).write_text(out.getvalue(), encoding="utf-8")
    return file


def rule_entry(rule_id: str, layer: str, severity: str, **fields: Any) -> dict[str, Any]:
    """Return a complete rule of a rule file; `fields` override the defaults."""
    entry: dict[str, Any] = {
        "id": rule_id,
        "title": f"Override of {rule_id}",
        "severity": severity,
        "applies_to": ["odcs:mart"],
        "layer": layer,
        "params": {},
        "message": "Synthetic override message.",
        "fix_hint": "Synthetic fix hint.",
        "rationale": "Synthetic rationale for the tests of standards.",
    }
    entry.update(fields)
    return entry
