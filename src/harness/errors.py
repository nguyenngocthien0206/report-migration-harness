"""Typed errors. Every CLI command maps them to exit codes (SPEC 11, AGENTS.md)."""

from __future__ import annotations

from typing import ClassVar


class HarnessError(Exception):
    """Base class of all expected harness failures."""

    exit_code: ClassVar[int] = 1


class CheckFailedError(HarnessError):
    """A check ran and did not pass."""

    exit_code: ClassVar[int] = 1


class RefusedError(CheckFailedError):
    """A policy does not allow what was asked."""


class ConfigError(HarnessError):
    """Wrong configuration or wrong usage."""

    exit_code: ClassVar[int] = 2


class InfrastructureError(HarnessError):
    """Something outside the harness is missing or broken."""

    exit_code: ClassVar[int] = 3


class BindingNotImplementedError(ConfigError):
    """A binding is registered but has no code yet."""

    def __init__(self, layer: str, name: str, approach: str = "") -> None:
        self.layer = layer
        self.name = name
        plan = f" Planned approach: {approach}" if approach else ""
        super().__init__(f"Binding '{layer}/{name}' is planned but not implemented yet.{plan}")


class BindingNotInstalledError(ConfigError):
    """A binding is registered but the packages it needs are missing."""

    def __init__(self, layer: str, name: str, extra: str | None) -> None:
        self.layer = layer
        self.name = name
        self.extra = extra
        fix = f"Run: uv sync --extra {extra}" if extra else "It has no optional extra yet."
        super().__init__(f"Binding '{layer}/{name}' is not installed. {fix}")
