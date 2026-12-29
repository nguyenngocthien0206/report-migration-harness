"""What never gets into evidence, answers and logs: secrets, and values that an engine quotes."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.core.agent.engine import without_values
from harness.core.config import load_config
from harness.core.verify.evidence import mask, secret_values

WORD = "kanari" * 2
EXAMPLES = Path(__file__).parents[1] / "fixtures" / "examples"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ANTHROPIC_API_KEY", WORD),
        ("SOME_VENDOR_TOKEN", WORD),
        ("DB_PASSWORD", WORD),
        ("aws_secret", WORD),
        ("GOOGLE_CREDENTIALS", WORD),
        ("WAREHOUSE_URL", f"postgresql://reader:{WORD}@db.example.com/sales"),
    ],
)
def test_a_secret_of_the_environment_is_found_by_its_name(name: str, value: str) -> None:
    """`harness.yaml` does not name the key of the agent, but the agent can print it."""
    config = load_config(EXAMPLES, {})
    secrets = secret_values(config, {name: value})
    assert WORD in secrets
    assert WORD not in str(mask({"text": f"found {WORD} here"}, secrets))


@pytest.mark.parametrize(
    ("name", "value"),
    [("HOME", "/home/someone"), ("KEYBOARD", "qwerty-layout"), ("CI_TOKEN", "true")],
)
def test_other_settings_are_no_secrets(name: str, value: str) -> None:
    """A short value would black out words of every text."""
    assert value not in secret_values(load_config(EXAMPLES, {}), {name: value})


@pytest.mark.parametrize(
    "text",
    [
        f"Conversion Error: Could not convert string '{WORD}' to INT32",
        f"Conversion failed when converting the varchar value '{WORD}' to data type int.",
        f"Conversion failed when converting the nvarchar value '{WORD}, it''s' to data type int.",
        f"Cannot insert duplicate key in object 'dbo.X'. The duplicate key value is ({WORD}, 1).",
        f"String would be truncated in table 'dbo.X', column 'Name'. Truncated value: '{WORD}'.",
        f'Constraint Error: Duplicate key "name: {WORD}" violates primary key constraint',
    ],
)
def test_a_message_of_an_engine_loses_the_value_it_quotes(text: str) -> None:
    found = without_values({"steps": [{"message": text}]})
    assert WORD not in str(found)


def test_a_message_about_names_stays_as_it_is() -> None:
    text = 'Binder Error: Referenced column "regoin" not found in FROM clause!'
    assert without_values(text) == text
