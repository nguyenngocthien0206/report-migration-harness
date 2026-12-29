"""One agent session: checks the policy, runs a tool, hides secrets and writes the audit log.

`harness.agent.server` puts the Model Context Protocol around it. Every call reads the project
again, because the agent changes files between two calls.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

from harness.core.agent.calls import Call, Tool, tools
from harness.core.agent.engine import DEFAULTS, without_values
from harness.core.agent.masking import new_key
from harness.core.agent.policy import Permissions
from harness.core.artifacts.config import ProjectConfig
from harness.core.base import Base, base_of, pinned
from harness.core.config import load_config
from harness.core.governance.audit import log_event
from harness.core.project import Project
from harness.core.verify.evidence import mask, secret_values
from harness.errors import (
    CheckFailedError,
    ConfigError,
    HarnessError,
    InfrastructureError,
    RefusedError,
)

EVENT = "mcp_tool_call"
WHO = "agent:mcp"


class Session:
    """The tools for one agent, in one environment."""

    def __init__(
        self, root: Path, env: str = "dev", environ: Mapping[str, str] | None = None
    ) -> None:
        """Start a session. The key of the masking lives as long as it does."""
        self.root = Path(os.path.realpath(root))
        self.env = env
        self._environ = os.environ if environ is None else environ
        self._key = new_key()
        self._base: Base | None = None
        self._base_read = False
        self._lock = RLock()  # one DuckDB file, one call at a time

    def tools(self) -> list[Tool]:
        """Return the tools that the policy allows here."""
        with self._lock:
            permissions = self._permissions(Project.load(self.root))
        return [item for name, item in tools().items() if permissions.allows(name)]

    def call(self, name: str, arguments: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Run a tool and log the call, also one that is refused."""
        given = dict(arguments or {})
        with self._lock:
            config, secrets, outcome = None, [], "error"
            details: dict[str, Any] = {}
            try:
                config = load_config(self.root, self._environ)
                secrets = secret_values(config, self._environ)
                result = self._run(name, given, config)
                result = dict(mask(without_values(result), secrets))
                outcome = "ok"
                details = {
                    "rows": result.get("row_count"),
                    "masked": result.get("masked"),
                    "omitted": result.get("omitted"),
                }
                return result
            except HarnessError as error:
                outcome = "refused" if isinstance(error, RefusedError) else "error"
                raise type_of(error)(str(mask(without_values(str(error)), secrets))) from None
            finally:
                self._log(config, name, given, secrets, outcome, details)

    def _run(self, name: str, given: Mapping[str, Any], config: ProjectConfig) -> dict[str, Any]:
        project = Project.load(self.root)
        permissions = self._permissions(project)
        permissions.check_env()
        found = tools().get(name)
        if found is None:
            raise ConfigError(f"There is no tool `{name}`. Tools: {', '.join(tools())}.")
        if not permissions.allows(name):
            raise RefusedError(f"The AI usage policy does not allow `{name}` in `{self.env}`.")
        if found.data:
            permissions.check_data()
        call = Call(
            project=project,
            base=self._on_base(),
            config=config,
            permissions=permissions,
            limits=config.agent.limits if config.agent is not None else DEFAULTS,
            env=self.env,
            environ=self._environ,
            key=self._key,
        )
        with pinned(call.base):  # `verify` hides the same columns as a query
            return found.function(call, **found.arguments(given))

    def _permissions(self, project: Project) -> Permissions:
        base = self._on_base()
        return Permissions.of(project, base.project if base is not None else None, self.env)

    def _on_base(self) -> Base | None:
        """Return the base branch as it was at the first call.

        It stays the same until the session ends: an agent can move a branch, and its own commits
        approve nothing.
        """
        if not self._base_read:
            try:
                self._base = base_of(self.root, self._environ)
            except InfrastructureError:  # Git did not run this time
                return None
            self._base_read = True
        return self._base

    def _log(
        self,
        config: ProjectConfig | None,
        name: str,
        given: Mapping[str, Any],
        secrets: Sequence[str],
        outcome: str,
        details: Mapping[str, Any],
    ) -> None:
        log_event(
            self.root,
            config,
            EVENT,
            by=WHO,
            now=datetime.now(UTC),
            tool=mask(str(name), secrets),
            arguments=mask(_jsonable(given), secrets),
            env=self.env,
            outcome=outcome,
            **details,
        )


def type_of(error: HarnessError) -> type[HarnessError]:
    """Return the class of an error that takes only a message."""
    known: tuple[type[HarnessError], ...] = (
        RefusedError,
        CheckFailedError,
        ConfigError,
        InfrastructureError,
    )
    for kind in known:
        if isinstance(error, kind):
            return kind
    return HarnessError


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    return value if value is None or isinstance(value, bool | int | float | str) else str(value)
