"""Loading `harness.yaml` (SPEC 5.9): variables, defaults and typed errors."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.config import load_config
from harness.errors import ConfigError

type Edit = Callable[[str, str, str], int]

COMMAND = "${AGENT_CMD:-agent}"


def test_example_config_is_loaded(examples: Path) -> None:
    config = load_config(examples, {"AGENT_CMD": "agent --json"}).model_dump(by_alias=True)
    assert config["project"]["name"] == "report-migration-harness"
    assert config["platforms"]["reference_engine"] == "duckdb"
    assert config["connections"]["salesdb"]["url_secret_ref"] == "SALESDB_URL"  # noqa: S105 - a name
    assert config["environments"]["uat"]["promotion_gate"] == "G3"
    assert config["agent"]["runners"]["generic"]["cmd"] == "agent --json"
    assert config["business"]["timezone"] == "Asia/Ho_Chi_Minh"


def test_business_timezone_defaults_to_vietnam(project: Path, edit: Edit) -> None:
    """D-038 and D-047: the default only proposes a value for new mart contracts."""
    edit("harness.yaml", "business:\n  timezone: Asia/Ho_Chi_Minh", "")
    config = load_config(project, {"AGENT_CMD": "agent"})
    assert config.business.timezone == "Asia/Ho_Chi_Minh"


@pytest.mark.parametrize(
    ("text", "env", "expected"),
    [
        ("${A}", {"A": "one"}, "one"),
        ("run ${A} and ${B}.", {"A": "one", "B": "two"}, "run one and two."),
        ("${A:-fallback}", {}, "fallback"),
        ("${A:-fallback}", {"A": "one"}, "one"),
        ("${A:-fallback}", {"A": ""}, "fallback"),  # `:-` also replaces an empty value, as in sh
        ("run${A:-}now", {}, "runnow"),
        ("${A:-duckdb:///.local/a-b.duckdb}", {}, "duckdb:///.local/a-b.duckdb"),
        ("${A}", {"A": "${B}", "B": "two"}, "${B}"),  # a value is data and is not expanded again
        ("${A}", {"A": "x: [1] # no comment"}, "x: [1] # no comment"),  # nor read as YAML
        ("$A and {A}", {"A": "one"}, "$A and {A}"),
    ],
)
def test_variables_are_expanded_in_values(
    project: Path, edit: Edit, text: str, env: dict[str, str], expected: str
) -> None:
    edit("harness.yaml", COMMAND, text)
    config = load_config(project, env).model_dump(by_alias=True)
    assert config["agent"]["runners"]["generic"]["cmd"] == expected


def test_missing_variable_without_a_default_is_named(project: Path, edit: Edit) -> None:
    edit("harness.yaml", COMMAND, "${AGENT_CMD}")
    with pytest.raises(ConfigError, match="AGENT_CMD"):
        load_config(project, {})


def test_only_the_given_environment_is_used(
    project: Path, edit: Edit, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit("harness.yaml", COMMAND, "${AGENT_CMD}")
    monkeypatch.setenv("AGENT_CMD", "from the process")
    with pytest.raises(ConfigError, match="AGENT_CMD"):
        load_config(project, {})


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        ("sandbox: {", "sandbx: {", "sandbx"),
        ("reference_engine: duckdb", "reference_engine: [duckdb]", "reference_engine"),
        ("shadow: {cycles: 0}", "shadow: {cycles: 0}\nshadow: {cycles: 1}", "shadow"),
        ("shadow: {cycles: 0}", "shadow: {cycles: 0", "harness.yaml"),
        ("timezone: Asia/Ho_Chi_Minh ", "timezone: Asia/Hanoi ", "timezone"),
    ],
)
def test_invalid_config_is_a_config_error(
    project: Path, edit: Edit, old: str, new: str, text: str
) -> None:
    edit("harness.yaml", old, new)
    with pytest.raises(ConfigError, match=text):
        load_config(project, {"AGENT_CMD": "agent"})


def test_missing_config_file_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"harness\.yaml"):
        load_config(tmp_path, {})
