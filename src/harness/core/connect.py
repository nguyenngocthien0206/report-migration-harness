"""Opens connections of `harness.yaml`. The address stays inside this module and the connector."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import DatabaseConnection, ProjectConfig
from harness.core.registry import load
from harness.errors import ConfigError
from harness.interfaces import Connector

DUCKDB = "duckdb:///"


def check_connection(config: ProjectConfig, name: str) -> DatabaseConnection:
    """Return a database connection, or explain which ones there are."""
    found = config.connections.get(name)
    if not isinstance(found, DatabaseConnection):
        known = ", ".join(
            sorted(k for k, v in config.connections.items() if isinstance(v, DatabaseConnection))
        )
        raise ConfigError(f"harness.yaml has no database connection `{name}`. Known: {known}.")
    return found


def open_server(config: ProjectConfig, name: str, env: Mapping[str, str]) -> Connector:
    """Open a legacy server read-only. A demo address in `default_url` is no server."""
    connection = check_connection(config, name)
    secrets = load("secrets", config.secrets.binding)(env)
    url = secrets.resolve(connection.url_secret_ref)
    connector: Connector = load("connectors", "sqlalchemy")(
        name=name, url=url, dialect=connection.dialect
    )
    return connector


def database_address(root: Path, ref: str, default: str | None, secrets: Mapping[str, str]) -> str:
    """Return the address of a source database: the secret, or the local demo file.

    `default_url` stands in `harness.yaml`, so it may only name a DuckDB file. A server without its
    secret is an error, never a guess (SPEC 20).
    """
    url = secrets.get(ref) or default
    if not url or (not secrets.get(ref) and not url.startswith(DUCKDB)):
        raise ConfigError(f"The environment variable {ref} is not set.")
    if url.startswith(DUCKDB):
        return f"{DUCKDB}{root / url.removeprefix(DUCKDB)}"  # an absolute path stays as it is
    return url


def source_address(
    root: Path, config: ProjectConfig, connection: DatabaseConnection, environ: Mapping[str, str]
) -> str:
    """Return the address of a legacy database, through the secrets binding of the project."""
    ref = connection.url_secret_ref
    # Only the local demo file has an address in `harness.yaml`.
    local = (connection.default_url or "").startswith("duckdb:")
    secret = environ.get(ref)
    if not secret and not local:
        secret = load("secrets", config.secrets.binding)(environ).resolve(ref)
    return database_address(root, ref, connection.default_url, {ref: secret} if secret else {})


def open_database(name: str, url: str, dialect: str, *, read_only: bool = True) -> Any:
    """Open an address with the connector for it. Only a DuckDB file can be opened for writing."""
    if url.startswith(DUCKDB):
        return load("connectors", "duckdb")(
            name=name, url=url, dialect=dialect, read_only=read_only
        )
    if not read_only:
        raise ConfigError(f"Connection `{name}` is read-only.")
    return load("connectors", "sqlalchemy")(name=name, url=url, dialect=dialect)
