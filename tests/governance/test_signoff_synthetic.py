"""SGN-004 (Q-044): when is a `solo` project on synthetic data? Judged by where things point.

Unit tests of `not_synthetic`. The guard itself is tested in `test_signoff_guard_solo.py`.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from harness.core.config import load_config
from harness.core.governance.synthetic import not_synthetic

CONFIG = "harness.yaml"
SALES = 'default_url: "duckdb:///.local/legacy/salesdb.duckdb"'
DROP = 'adspend_drop: {type: file, location: ".local/drops/adspend/"}'
API = 'base_url: "http://127.0.0.1:8765"'


@pytest.fixture
def root(tmp_path: Path, examples: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    shutil.copy(examples / CONFIG, folder / CONFIG)
    return folder


def edit(root: Path, old: str, new: str) -> None:
    path = root / CONFIG
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def problems(root: Path, env: dict[str, str] | None = None) -> list[str]:
    variables = env or {}
    return not_synthetic(root, load_config(root, variables), variables)


def test_the_example_points_only_at_local_demo_data(root: Path) -> None:
    assert problems(root) == []


@pytest.mark.parametrize(
    "url",
    [
        "duckdb:///.local/legacy/other.duckdb",
        "postgresql://127.0.0.1:5432/sales",
        "postgresql://localhost/sales",
        "postgresql://[::1]:5432/sales",
        "mssql+pyodbc://demo:demo@127.0.0.1:1433/SalesDB",  # pragma: allowlist secret
    ],
)
def test_secret_pointing_at_local_data_is_synthetic(root: Path, url: str) -> None:
    assert problems(root, {"SALESDB_URL": url}) == []


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://db.example.com/sales",
        "postgresql://127.0.0.1.example.com/sales",
        "postgresql://localhost.example.com/sales",
        "postgresql://10.0.0.5:5432/sales",
        "duckdb:////srv/finance/sales.duckdb",
        "duckdb:///.local/../warehouse/sales.duckdb",
    ],
)
def test_secret_pointing_elsewhere_is_not_synthetic(root: Path, url: str) -> None:
    found = problems(root, {"SALESDB_URL": url})
    assert len(found) == 1
    assert "salesdb" in found[0]


def test_the_secret_wins_over_the_default_url(root: Path) -> None:
    edit(root, SALES, 'default_url: "postgresql://db.example.com/sales"')
    assert problems(root, {"SALESDB_URL": "duckdb:///.local/legacy/salesdb.duckdb"}) == []
    assert problems(root) != []


def test_a_password_in_the_address_is_never_shown(root: Path) -> None:
    found = problems(root, {"SALESDB_URL": "mssql+pyodbc://svc:s3cr3t-value@db.example.com/S"})
    assert found
    assert not any("s3cr3t-value" in problem for problem in found)


@pytest.mark.parametrize(
    "location",
    ["drops/adspend/", "/srv/drops/adspend/", ".local/../drops/adspend/", "s3://bucket/adspend/"],
)
def test_file_connection_outside_local_is_not_synthetic(root: Path, location: str) -> None:
    edit(root, DROP, f'adspend_drop: {{type: file, location: "{location}"}}')
    found = problems(root)
    assert len(found) == 1
    assert "adspend_drop" in found[0]


def test_file_location_secret_wins(root: Path) -> None:
    edit(
        root,
        DROP,
        'adspend_drop: {type: file, location_secret_ref: ADSPEND_LOCATION, location: ".local/d/"}',
    )
    assert problems(root) == []
    found = problems(root, {"ADSPEND_LOCATION": "s3://finance-bucket/adspend/"})
    assert len(found) == 1
    assert "adspend_drop" in found[0]


@pytest.mark.parametrize(
    "url", ["https://api.example.com", "http://127.0.0.1.example.com:8765", "http://192.0.2.10"]
)
def test_api_connection_to_another_host_is_not_synthetic(root: Path, url: str) -> None:
    edit(root, API, f'base_url: "{url}"')
    found = problems(root)
    assert len(found) == 1
    assert "web_analytics_api" in found[0]


def test_api_connection_to_localhost_is_synthetic(root: Path) -> None:
    edit(root, API, 'base_url: "http://localhost:8765"')
    assert problems(root) == []


STREAM = "  clicks: {type: stream, host_secret_ref: CLICKS_HOST}\n"


def add_stream(root: Path) -> None:
    last = "auth_secret_ref: WEB_ANALYTICS_TOKEN}\n"
    edit(root, last, last + STREAM)


def test_stream_without_its_host_is_not_synthetic(root: Path) -> None:
    add_stream(root)
    found = problems(root)
    assert len(found) == 1
    assert "clicks" in found[0]


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "127.0.0.1:9092", "localhost:9092"])
def test_stream_on_a_loopback_host_is_synthetic(root: Path, host: str) -> None:
    """Q-044: "a stream needs its host secret set to such a host" (127.0.0.1, localhost, ::1)."""
    add_stream(root)
    assert problems(root, {"CLICKS_HOST": host}) == []


@pytest.mark.parametrize("host", ["broker.example.com:9092", "kafka://broker.example.com:9092"])
def test_stream_on_another_host_is_not_synthetic(root: Path, host: str) -> None:
    add_stream(root)
    assert len(problems(root, {"CLICKS_HOST": host})) == 1


ENVIRONMENTS = {
    "dev": "dev:  {platform: duckdb",
    "uat": "uat:  {platform: duckdb",
    "prod": "prod: {platform: duckdb",
}


@pytest.mark.parametrize("environment", sorted(ENVIRONMENTS))
def test_an_environment_off_duckdb_is_not_synthetic(root: Path, environment: str) -> None:
    old = ENVIRONMENTS[environment]
    edit(root, old, old.replace("duckdb", "databricks"))
    found = problems(root)
    assert len(found) == 1
    assert environment in found[0]


def test_secrets_outside_the_environment_are_not_synthetic(root: Path) -> None:
    edit(root, "binding: env ", "binding: vault ")
    found = problems(root)
    assert len(found) >= 1
    assert any("vault" in problem for problem in found)
