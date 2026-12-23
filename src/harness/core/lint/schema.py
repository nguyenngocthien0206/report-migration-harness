"""Checks one artifact against its model, or against the vendored ODCS or ODPS schema."""

from __future__ import annotations

import functools
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from jsonschema import Draft201909Validator
from jsonschema.exceptions import ValidationError as JsonSchemaError
from jsonschema.exceptions import best_match
from pydantic import ValidationError

from harness.core.artifacts import MODELS
from harness.core.artifacts.migration import MissingFieldsError
from harness.core.lint.findings import finding, schema_rule, show_path
from harness.core.lint.hints import allowed_keys, suggestion
from harness.core.lint.tool_syntax import is_tool_key
from harness.core.loading import DataPath, step_into
from harness.core.project import Artifact
from harness.core.schemas import model_schema, vendored_schema
from harness.interfaces import Finding

STANDARD_SCHEMAS = {"contract": "odcs", "reference_contract": "odcs", "product": "odps"}
# The official schemas also accept older versions; SPEC 5.1 and 5.2 pin one.
API_VERSIONS = {"contract": "v3.2.0", "reference_contract": "v3.2.0", "product": "v1.1.0"}
MAX_MESSAGE = 240
MAX_VALUE = 60


def check_schema(artifact: Artifact) -> Iterator[Finding]:
    """Yield every schema failure of one artifact."""
    if not artifact.data:
        yield finding(
            artifact, (), schema_rule(artifact.kind), "The file is empty or not a mapping."
        )
    elif artifact.kind in STANDARD_SCHEMAS:
        yield from _check_standard(artifact)
    else:
        yield from _check_model(artifact)


def _unknown_key(
    artifact: Artifact, schema: Mapping[str, Any], parent: DataPath, key: str
) -> Finding:
    where = f" in `{show_path(parent)}`" if parent else ""
    return finding(
        artifact,
        (*parent, key),
        schema_rule(artifact.kind),
        f"Unknown key `{key}`{where}.",
        suggestion(key, allowed_keys(schema, artifact.data, parent), "Allowed keys"),
    )


# Harness artifacts


def _data_path(data: Any, location: tuple[int | str, ...]) -> DataPath:
    """Drop the parts Pydantic adds for unions and keys, which are not in the data."""
    path: list[int | str] = []
    for part in location:
        found, value = step_into(data, part)
        if found:
            path.append(part)
            data = value
    return tuple(path)


def _check_model(artifact: Artifact) -> Iterator[Finding]:
    try:
        MODELS[artifact.kind].model_validate_json(json.dumps(artifact.data), strict=True)
    except ValidationError as error:
        yield from _model_findings(artifact, error.errors(include_url=False))


def _model_findings(artifact: Artifact, errors: Sequence[Mapping[str, Any]]) -> Iterator[Finding]:
    rule = schema_rule(artifact.kind)
    schema = model_schema(artifact.kind)
    others: dict[DataPath, list[str]] = {}
    choices: dict[DataPath, list[str]] = {}
    for error in errors:
        location = error["loc"]
        path = _data_path(artifact.data, location)
        if error["type"] == "extra_forbidden":
            # A tool name is reported once, as NEU-001.
            if not is_tool_key(artifact.kind, str(path[-1])):
                yield _unknown_key(artifact, schema, path[:-1], str(path[-1]))
        elif error["type"] == "missing":
            name = str(location[-1])
            where = f" in `{show_path(path)}`" if path else ""
            yield finding(artifact, path, rule, f"`{name}` is missing{where}.", f"Add `{name}`.")
        elif isinstance(cause := error.get("ctx", {}).get("error"), MissingFieldsError):
            for message in cause.messages:
                yield finding(artifact, path, rule, f"{message}.")
        else:
            message = error["msg"].removeprefix("Value error, ")
            others.setdefault(path, []).append(message)
            if error["type"] == "literal_error":
                choices.setdefault(path, []).extend(re.findall(r"'([^']*)'", message))
    # A value that fits no member of a union gives one error per member.
    for path, messages in others.items():
        text = "; or ".join(dict.fromkeys(messages))[:MAX_MESSAGE].rstrip(".")
        prefix = f"`{show_path(path)}`: " if path else ""
        # `harness.yaml` may hold a password by mistake, so its values are only shown when they
        # should come from a fixed list.
        shown = artifact.kind != "config" or path in choices
        value = _value_at(artifact.data, path) if shown else None
        if isinstance(value, str | int | float):
            text += f", not `{str(value)[:MAX_VALUE]}`"
        if isinstance(value, str) and path in choices:
            hint = suggestion(value, choices[path], "Allowed values")
        else:
            hint = _expected_hint(artifact, path)
        yield finding(artifact, path, rule, f"{prefix}{text}.", hint)


def _value_at(data: Any, path: DataPath) -> Any:
    for part in path:
        _, data = step_into(data, part)
    return data


def _expected_hint(artifact: Artifact, path: DataPath) -> str:
    """Suggest the allowed keys when an object is wrong as a whole."""
    keys = allowed_keys(model_schema(artifact.kind), artifact.data, path) if path else set()
    return f"Allowed keys: {', '.join(sorted(keys))}." if keys else ""


# ODCS and ODPS


@functools.cache
def _validator(name: str) -> Draft201909Validator:
    return Draft201909Validator(vendored_schema(name))


def _check_standard(artifact: Artifact) -> Iterator[Finding]:
    name = STANDARD_SCHEMAS[artifact.kind]
    schema = vendored_schema(name)
    rule = schema_rule(artifact.kind)
    version = artifact.data.get("apiVersion")
    if isinstance(version, str) and version != API_VERSIONS[artifact.kind]:
        message = f"`apiVersion` is `{version}`, but this project uses another version."
        hint = f"Use `{API_VERSIONS[artifact.kind]}`."
        yield finding(artifact, ("apiVersion",), rule, message, hint)
    errors = sorted(_validator(name).iter_errors(artifact.data), key=lambda error: error.json_path)
    unexplained: list[JsonSchemaError] = []
    seen: set[tuple[DataPath, str]] = set()
    for error in errors:
        cause = best_match([error]) or error
        path = tuple(cause.absolute_path)
        if path == ("apiVersion",) and cause.validator == "enum":
            continue  # reported above
        if cause.validator in {"additionalProperties", "unevaluatedProperties"}:
            instance = cause.instance if isinstance(cause.instance, dict) else {}
            unknown = [
                key for key in instance if key not in allowed_keys(schema, artifact.data, path)
            ]
            if not unknown:
                # Another error made the validator distrust valid keys. It is reported on its own.
                unexplained.append(cause)
            for key in unknown:
                if (path, key) not in seen and not is_tool_key(artifact.kind, key):
                    yield _unknown_key(artifact, schema, path, key)
                seen.add((path, key))
            continue
        if (path, cause.message) in seen:
            continue
        seen.add((path, cause.message))
        yield finding(artifact, path, rule, _standard_message(path, cause), _standard_hint(cause))
    if unexplained and not seen:
        cause = unexplained[0]
        path = tuple(cause.absolute_path)
        yield finding(artifact, path, rule, _standard_message(path, cause))


def _standard_message(path: DataPath, error: JsonSchemaError) -> str:
    message = error.message
    if len(message) > MAX_MESSAGE:
        message = f"does not satisfy `{error.validator}` of the official schema"
    prefix = f"`{show_path(path)}`: " if path else ""
    return f"{prefix}{message}."


def _standard_hint(error: JsonSchemaError) -> str:
    rule: Any = error.validator_value
    if error.validator == "enum" and isinstance(error.instance, str):
        return suggestion(error.instance, map(str, rule), "Allowed values")
    if error.validator == "required" and isinstance(error.instance, dict):
        missing = [name for name in rule if name not in error.instance]
        return f"Add {', '.join(f'`{name}`' for name in missing)}."
    if error.validator == "type":
        return f"Expected type: {rule}."
    return ""
