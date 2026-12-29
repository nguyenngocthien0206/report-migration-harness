"""What a tool gets when it is called, and the list of tools (SPEC 16.3)."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, get_type_hints

from pydantic import ConfigDict, TypeAdapter, ValidationError, create_model

from harness.core.agent.policy import Permissions
from harness.core.artifacts.config import AgentLimits, ProjectConfig
from harness.core.base import Base
from harness.core.project import Project
from harness.errors import ConfigError

GROUPS = ("context", "knowledge", "data", "sql", "planning", "checks", "workflow")


@dataclass(frozen=True, slots=True)
class Call:
    """One call: the project as it is now, as it is on the base branch, and the session."""

    project: Project
    base: Base | None
    config: ProjectConfig
    permissions: Permissions
    limits: AgentLimits
    env: str
    environ: Mapping[str, str]
    key: str

    @property
    def root(self) -> Path:
        """Return the project folder."""
        return self.project.root


@dataclass(frozen=True, slots=True)
class Tool:
    """One tool. `data` tells that it reads tables, so that the data policy applies."""

    name: str
    description: str
    data: bool
    writes: bool
    function: Callable[..., dict[str, Any]]

    @property
    def signature(self) -> inspect.Signature:
        """Return the arguments that an agent gives."""
        found = inspect.signature(self.function)
        hints = get_type_hints(self.function)
        given = [
            item.replace(annotation=hints[item.name])
            for item in list(found.parameters.values())[1:]
        ]
        return found.replace(parameters=given, return_annotation=dict[str, Any])

    @property
    def schema(self) -> dict[str, Any]:
        """Return the JSON schema of the arguments."""
        fields: dict[str, Any] = {
            name: (
                item.annotation,
                ... if item.default is inspect.Parameter.empty else item.default,
            )
            for name, item in self.signature.parameters.items()
        }
        model = create_model(self.name, __config__=ConfigDict(extra="forbid"), **fields)
        schema: dict[str, Any] = model.model_json_schema()
        return schema

    def arguments(self, given: Mapping[str, Any]) -> dict[str, Any]:
        """Check the arguments of a call. An unknown one is an error, not ignored."""
        known = self.signature.parameters
        if unknown := sorted(set(given) - set(known)):
            raise ConfigError(
                f"`{self.name}` has no argument {', '.join(f'`{name}`' for name in unknown)}. "
                f"It takes: {', '.join(known) or 'none'}."
            )
        found = {}
        for name, item in known.items():
            if name not in given:
                if item.default is inspect.Parameter.empty:
                    raise ConfigError(f"`{self.name}` needs the argument `{name}`.")
                continue
            try:
                adapter = TypeAdapter(item.annotation, config=ConfigDict(strict=True))
                found[name] = adapter.validate_python(given[name])
            except ValidationError as error:
                said = error.errors(include_url=False, include_input=False)[0]["msg"]
                raise ConfigError(f"`{self.name}`, argument `{name}`: {said}.") from None
        return found


TOOLS: dict[str, Tool] = {}


def tool[F: Callable[..., dict[str, Any]]](
    *, data: bool = False, writes: bool = False
) -> Callable[[F], F]:
    """Register a function as a tool. Its docstring is what the agent reads about it."""

    def register(function: F) -> F:
        text = inspect.cleandoc(function.__doc__ or "")
        name = function.__name__
        TOOLS[name] = Tool(name, text, data, writes, function)
        return function

    return register


def tools() -> Mapping[str, Tool]:
    """Return every tool by name, in the order of SPEC 16.3."""
    for group in GROUPS:
        import_module(f"harness.core.agent.tools.{group}")
    return TOOLS
