"""SGN-004: profile `solo` only with synthetic data (D-041).

A connection counts as synthetic when the place it really points to, after its secret is read from
the environment, is inside `.local/` of the project or on this machine's loopback address. Nothing
that a file could merely claim decides it (Q-044).
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterator, Mapping
from pathlib import Path
from urllib.parse import urlsplit

from harness.core.artifacts.config import (
    ApiConnection,
    DatabaseConnection,
    FileConnection,
    ProjectConfig,
    StreamConnection,
)

LOCAL = ".local"
LOOPBACK_NAMES = ("localhost",)
REFERENCE_PLATFORM = "duckdb"


def not_synthetic(root: Path, config: ProjectConfig, env: Mapping[str, str]) -> list[str]:
    """Return why the project may point at real data; empty when everything is synthetic."""
    found = []
    if config.secrets.binding != "env":
        found.append(
            f"Secrets come from `{config.secrets.binding}`, so the harness cannot see where the "
            "connections point. Profile `solo` needs the `env` binding."
        )
    for name, connection in sorted(config.connections.items()):
        target = _target(connection, env)
        if target is None or not _local(root, target):
            shown = "nowhere known" if target is None else _shown(target)
            found.append(f"Connection `{name}` points to {shown}, which is not demo data.")
    for name in ("dev", "uat", "prod"):
        platform = getattr(config.environments, name).platform
        if platform != REFERENCE_PLATFORM:
            found.append(f"Environment `{name}` runs on `{platform}`, not on local DuckDB.")
    return found


def _target(connection: object, env: Mapping[str, str]) -> str | None:
    """Return where a connection points: its secret when set, else the value in harness.yaml."""

    def pick(ref: str | None, value: str | None) -> str | None:
        return (env.get(ref) if ref else None) or value

    if isinstance(connection, DatabaseConnection):
        return pick(connection.url_secret_ref, connection.default_url)
    if isinstance(connection, FileConnection):
        return pick(connection.location_secret_ref, connection.location)
    if isinstance(connection, ApiConnection):
        return pick(connection.base_url_secret_ref, connection.base_url)
    if isinstance(connection, StreamConnection):
        host = pick(connection.host_secret_ref, None)
        return host if host is None or "://" in host else f"stream://{host}"
    return None


def _local(root: Path, target: str) -> bool:
    """Tell whether an address is a path below `.local/` or a loopback host."""
    parts = urlsplit(target)
    if parts.scheme in ("", "file") or parts.scheme.startswith("duckdb"):
        path = (parts.path if parts.scheme else target).removeprefix("///")
        if parts.scheme.startswith("duckdb"):
            path = target.split(":///", 1)[1] if ":///" in target else parts.path
        resolved = (root / path).resolve()
        return resolved.is_relative_to((root / LOCAL).resolve())
    host = parts.hostname or ""
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _shown(target: str) -> str:
    """Show where a connection points without any password in it."""
    parts = urlsplit(target)
    if parts.hostname:
        return f"`{parts.scheme}://{parts.hostname}`"
    return f"`{target}`"


def problems(root: Path, config: ProjectConfig, env: Mapping[str, str]) -> Iterator[str]:
    """Yield SGN-004 findings for a `solo` project."""
    for reason in not_synthetic(root, config, env):
        yield f"{reason} Profile `solo` is for synthetic data only (SGN-004)."
