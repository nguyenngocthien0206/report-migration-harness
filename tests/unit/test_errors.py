"""Typed errors carry the exit codes of SPEC 11."""

from __future__ import annotations

import pytest

import harness.interfaces
from harness.errors import (
    BindingNotInstalledError,
    CheckFailedError,
    ConfigError,
    HarnessError,
    InfrastructureError,
)


@pytest.mark.parametrize(
    ("error", "exit_code"),
    [
        (CheckFailedError, 1),
        (ConfigError, 2),
        (BindingNotInstalledError, 2),
        (InfrastructureError, 3),
    ],
)
def test_error_types_map_to_exit_codes(error: type[HarnessError], exit_code: int) -> None:
    assert issubclass(error, HarnessError)
    assert error.exit_code == exit_code


def test_no_error_exits_with_success() -> None:
    assert HarnessError.exit_code != 0


def test_missing_binding_is_a_config_error() -> None:
    assert issubclass(BindingNotInstalledError, ConfigError)


@pytest.mark.parametrize(
    "name",
    [
        "Binding",
        "BindingInfo",
        "CatalogClient",
        "Connector",
        "Extractor",
        "IngestionBinding",
        "OrchestrationBinding",
        "SemanticBinding",
        "TransformBinding",
    ],
)
def test_spec_interfaces_are_importable_from_the_package(name: str) -> None:
    assert isinstance(getattr(harness.interfaces, name), type)


@pytest.mark.parametrize("member", ["supports", "render", "validate"])
def test_layer_bindings_share_the_common_contract(member: str) -> None:
    # SPEC 10: all layer protocols extend Binding. `execute` and `deploy` are optional there.
    for name in ("Ingestion", "Transform", "Orchestration", "Semantic"):
        assert hasattr(getattr(harness.interfaces, f"{name}Binding"), member)
