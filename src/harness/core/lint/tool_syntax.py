"""NEU-001: no tool syntax in neutral artifacts (SPEC 4.2)."""

from __future__ import annotations

import functools
import re
from collections.abc import Iterator
from typing import Any

from harness.core.lint.findings import at_line, finding, show_path
from harness.core.loading import DataPath
from harness.core.project import Artifact
from harness.core.registry import discover_bindings
from harness.interfaces import Finding

RULE = "NEU-001"
# Configuration, platform data and generated or legacy files name tools on purpose.
EXEMPT = (
    "bundle",
    "config",
    "evidence",
    "function_overrides",
    "functions",
    "platform_profile",
    "principals",
    "typemap",
    "workbook_bundle",
)
JINJA = re.compile(r"\{\{|\{%|\{#")
MACRO = re.compile(r"(?<![\w.])(ref|source)\s*\(", re.IGNORECASE)
# In a description, "source(s)" is ordinary English. A macro call has a quoted name.
MACRO_IN_TEXT = re.compile(r"(?<![\w.])(ref|source)\s*\(\s*['\"]", re.IGNORECASE)
# Comments and quoted text of SQL, in the order they can start.
SQL_QUIET = re.compile(
    r"--[^\n]*|/\*.*?(?:\*/|\Z)|'(?:[^']|'')*(?:'|\Z)|\"[^\"]*(?:\"|\Z)", re.DOTALL
)

# Binding names that are ordinary words, file formats or platforms. They may be keys.
ORDINARY = frozenset(
    [
        "access",
        "adbc",
        "bigquery",
        "bo",
        "builtin",
        "clickhouse",
        "cognos",
        "crystal",
        "databricks_uc",
        "duckdb",
        "email",
        "env",
        "evidence",
        "excel",
        "excel_workbook",
        "fabric",
        "file",
        "file_copy",
        "git",
        "http_copy",
        "kafka",
        "kinesis",
        "local",
        "local_file",
        "manual",
        "microstrategy",
        "object_storage",
        "oracle_reports",
        "ossie",
        "platform_native",
        "plain_sql",
        "pubsub",
        "rest_api",
        "sftp",
        "slack",
        "snowflake",
        "sql_copy",
        "sql_grants",
        "sql_views",
        "sqlserver_object",
        "ssrs",
        "teams",
        "vault",
        "webhook",
    ]
)
SQL_HINT = "Use the input aliases of the transform spec. Bindings turn them into relations."
PROPERTY_HINT = "Remove it. Settings of a tool go under `binding_hints` of the spec."
KEY_HINT = "Move it under `binding_hints`."


@functools.cache
def tool_names() -> frozenset[str]:
    """Return the names of registered bindings that can only mean a tool."""
    return frozenset(info.name for info in discover_bindings()) - ORDINARY


def is_tool_key(kind: str, key: str) -> bool:
    """Tell whether a key is tool syntax in this kind of artifact."""
    return kind not in EXEMPT and key in tool_names()


def check_tool_syntax(artifact: Artifact) -> Iterator[Finding]:
    """Yield tool syntax in one neutral artifact."""
    if artifact.kind == "canonical_sql":
        yield from _check_sql(artifact)
    elif artifact.kind not in EXEMPT:
        yield from _check_data(artifact, artifact.data, ())


def _check_sql(artifact: Artifact) -> Iterator[Finding]:
    # Same length and line breaks, so that positions stay right.
    code = SQL_QUIET.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), artifact.text)
    found: dict[int, str] = {}
    for regex, text in ((JINJA, artifact.text), (MACRO, code)):
        for match in regex.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.setdefault(line, match[0])
    for line, token in sorted(found.items()):
        message = f"Tool syntax `{token}` in canonical SQL."
        yield at_line(artifact.path, line, RULE, message, SQL_HINT)


def _check_data(artifact: Artifact, value: Any, path: DataPath) -> Iterator[Finding]:
    if isinstance(value, str):
        match = JINJA.search(value) or MACRO_IN_TEXT.search(value)
        if match:
            message = f"Tool syntax `{match[0]}` in `{show_path(path)}`."
            yield finding(artifact, path, RULE, message, SQL_HINT)
        elif path and path[-1] == "property" and value.split(".")[0] in tool_names():
            message = f"The custom property `{value}` belongs to a tool."
            yield finding(artifact, path, RULE, message, PROPERTY_HINT)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _check_data(artifact, item, (*path, index))
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "binding_hints":
                continue
            if is_tool_key(artifact.kind, key):
                message = f"`{key}` is the name of a tool, so it cannot be a key here."
                yield finding(artifact, (*path, key), RULE, message, KEY_HINT)
            yield from _check_data(artifact, item, (*path, key))
