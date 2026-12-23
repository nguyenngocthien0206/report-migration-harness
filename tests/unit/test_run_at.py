"""`--run-at`: ISO 8601, an offset converted to UTC, UTC without one, everything else refused."""

from __future__ import annotations

import datetime as dt

import pytest

from harness.core.transform.state import now, parse_run_at
from harness.errors import ConfigError


@pytest.mark.parametrize(
    ("text", "moment"),
    [
        ("2026-02-01T00:00:00Z", dt.datetime(2026, 2, 1)),
        ("2026-02-01T00:00:00", dt.datetime(2026, 2, 1)),
        ("2026-02-01T00:00:00+00:00", dt.datetime(2026, 2, 1)),
        ("2026-02-01T06:59:59+07:00", dt.datetime(2026, 1, 31, 23, 59, 59)),
        ("2026-12-31T19:00:00-05:30", dt.datetime(2027, 1, 1, 0, 30)),
        ("2028-02-29T12:00:00.250000Z", dt.datetime(2028, 2, 29, 12, 0, 0, 250000)),
    ],
)
def test_a_time_is_utc_and_an_offset_is_converted(
    text: str, moment: dt.datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    for zone in ("UTC", "Asia/Ho_Chi_Minh"):  # the zone of the machine has no say
        monkeypatch.setenv("TZ", zone)
        found = parse_run_at(text)
        assert found == moment
        assert found.tzinfo is None


@pytest.mark.parametrize(
    "text", ["", "now", "yesterday", "2026-13-01T00:00:00Z", "2026-02-29", "2026-02-01T25:00:00"]
)
def test_text_that_is_no_time_is_a_config_error(text: str) -> None:
    with pytest.raises(ConfigError) as caught:
        parse_run_at(text)
    assert caught.value.exit_code == 2
    assert "2026-" in str(caught.value), "the message shows no example"


def test_the_default_is_the_clock_in_utc() -> None:
    before = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    found = now()
    assert found.tzinfo is None
    assert before <= found <= dt.datetime.now(dt.UTC).replace(tzinfo=None)
