"""Opens connections of `harness.yaml`. The address stays inside this module and the connector."""

from __future__ import annotations

from collections.abc import Mapping

from harness.core.artifacts.config import DatabaseConnection, ProjectConfig
from harness.core.registry import load
from harness.errors import ConfigError
from harness.interfaces import Connector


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
