"""Shared data of the SQL conformance suite: the repository catalog, platforms and typed values.

The catalog is read twice on purpose: as raw YAML while tests are collected (so that a missing or
broken catalog still lets pytest collect, and `test_catalog.py` reports it), and as validated
models inside the tests.
"""

from __future__ import annotations

import datetime as dt
import functools
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.artifacts.platform import (
    CanonicalFunction,
    FunctionCatalog,
    FunctionOverrides,
    PlatformProfile,
    Typemap,
)

ROOT = Path(__file__).resolve().parents[3]
CATALOG = ROOT / "platforms" / "_canonical" / "functions.yaml"
EXCERPT = ROOT / "docs" / "examples" / "canonical-functions.excerpt.yaml"
GOLDEN = Path(__file__).resolve().parent / "golden"

REFERENCE = "duckdb"
# SPEC 8 / D-020. The reference engine executes vectors; the others are compared with golden SQL.
OTHERS = ("databricks", "fabric", "snowflake", "bigquery", "clickhouse")
PLATFORMS = (REFERENCE, *OTHERS)
KINDS = ("scalar", "aggregate", "window")
TYPED = ("date", "timestamp", "number")


def read_yaml(path: Path) -> Any:
    """Read YAML as plain Python data."""
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def raw_functions() -> list[dict[str, Any]]:
    """Return the functions of the repository catalog as written, or [] when it is unusable."""
    try:
        data = read_yaml(CATALOG)
    except Exception:
        return []
    functions = data.get("functions") if isinstance(data, dict) else None
    if not isinstance(functions, list):
        return []
    return [item for item in functions if isinstance(item, dict) and "name" in item]


def kind_of(raw: dict[str, Any]) -> str:
    """Return the kind of a raw catalog entry; `scalar` is the default."""
    return str(raw.get("kind", "scalar"))


def vector_ids() -> list[tuple[str, int]]:
    """Return (function, vector index) for every vector of the catalog, for parametrization."""
    return [
        (str(raw["name"]), index)
        for raw in raw_functions()
        for index, _ in enumerate(raw.get("vectors") or [])
    ]


@functools.cache
def catalog() -> FunctionCatalog:
    """Return the validated repository catalog; fail the test when it is missing or invalid."""
    if not CATALOG.is_file():
        pytest.fail(f"{CATALOG.relative_to(ROOT)} does not exist (canonical-sql scope)")
    return FunctionCatalog.model_validate(read_yaml(CATALOG))


def functions() -> dict[str, CanonicalFunction]:
    """Return the catalog by function name."""
    return {function.name: function for function in catalog().functions}


def overrides(platform: str) -> dict[str, str]:
    """Return `platforms/<platform>/functions.yaml` of the repository, or {} when it has none."""
    path = ROOT / "platforms" / platform / "functions.yaml"
    if not path.is_file():
        return {}
    model = FunctionOverrides.model_validate(read_yaml(path))
    assert model.platform == platform, f"{path.relative_to(ROOT)} names `{model.platform}`"
    return dict(model.functions)


def typemap(platform: str) -> Typemap | None:
    """Return `platforms/<platform>/typemap.yaml` of the repository, or None when it has none."""
    path = ROOT / "platforms" / platform / "typemap.yaml"
    if not path.is_file():
        return None
    model = Typemap.model_validate(read_yaml(path))
    assert model.platform == platform, f"{path.relative_to(ROOT)} names `{model.platform}`"
    return model


def dialect(platform: str) -> str:
    """Return the transpiler target of a platform from its repository profile (SPEC 8)."""
    path = ROOT / "platforms" / platform / "profile.yaml"
    if not path.is_file():
        pytest.fail(f"{path.relative_to(ROOT)} does not exist; it gives `sql_dialect`")
    profile = PlatformProfile.model_validate(read_yaml(path))
    assert profile.name == platform
    return profile.sql_dialect


def is_typed(value: Any) -> bool:
    """Tell whether a vector value is a one-key typed mapping such as `{date: ...}`."""
    return isinstance(value, dict) and len(value) == 1 and next(iter(value)) in TYPED


def typed_problem(value: Any) -> str | None:
    """Say what is wrong with a typed vector value, or None when it is well formed."""
    if not isinstance(value, dict):
        return None
    if not is_typed(value):
        return f"{value!r} is not one of {{date: ...}}, {{timestamp: ...}}, {{number: ...}}"
    ((key, text),) = value.items()
    if not isinstance(text, str):
        return f"{key} value {text!r} must be a string"
    try:
        if key == "date":
            dt.date.fromisoformat(text)
        elif key == "timestamp":
            if "+" in text[10:] or text.count("-") > 2:
                return f"timestamp {text!r}: only a trailing Z marks the zone"
            dt.datetime.fromisoformat(text.removesuffix("Z"))
        elif not Decimal(text).is_finite():
            return f"number {text!r} is not finite"
    except (ValueError, InvalidOperation):
        return f"{key} value {text!r} does not parse"
    return None


def mismatch(actual: Any, expected: Any) -> str | None:
    """Compare a result of the reference engine with a vector value; say why they differ.

    Types are compared too: an int is not a float, a date is not a timestamp, a decimal must be
    a decimal. Decimals and strings compare exactly; doubles with a relative tolerance of 1e-12.
    A timestamp with a trailing Z is UTC stored without time zone, so the engine returns it
    without time zone as well.
    """
    shown = f"got {actual!r} ({type(actual).__name__}), expected {expected!r}"
    if expected is None:
        return None if actual is None else shown
    if isinstance(expected, bool):
        return None if type(actual) is bool and actual == expected else shown
    if isinstance(expected, int):
        return None if type(actual) is int and actual == expected else shown
    if isinstance(expected, float):
        ok = type(actual) is float and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=0)
        return None if ok else shown
    if isinstance(expected, str):
        return None if type(actual) is str and actual == expected else shown
    if is_typed(expected):
        ((key, text),) = expected.items()
        if key == "date":
            ok = type(actual) is dt.date and actual == dt.date.fromisoformat(text)
        elif key == "timestamp":
            wall = dt.datetime.fromisoformat(text.removesuffix("Z"))
            ok = type(actual) is dt.datetime and actual.tzinfo is None and actual == wall
        else:
            ok = type(actual) is Decimal and actual == Decimal(text)
        return None if ok else shown
    return f"unsupported expected value {expected!r}"
