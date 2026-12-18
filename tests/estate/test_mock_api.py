"""The stand-in for a web analytics API that feeds MKT-002 (SPEC 30).

It only answers on this machine and only with the token. Pages return every touchpoint once, and
`since` returns what was touched strictly after that time.
"""

from __future__ import annotations

import http.client
import json
import socket
import sys
import threading
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

import pytest
from estate_support import built

from estate.mock_api import make_server
from estate.sources import api_rows

TOKEN = "synthetic-token-for-tests"  # noqa: S105 - not a secret
ROWS = [
    {
        "touchpoint_id": number,
        "visitor_id": number % 3,
        "campaign_id": None if number % 2 else 1,
        "channel_code": "DIRECT" if number % 2 else "SEARCH",
        "touched_at": f"2026-06-{number:02}T08:00:00+07:00",
    }
    for number in range(1, 24)
]


@pytest.fixture(scope="module")
def port() -> Iterator[int]:
    server = make_server(ROWS, TOKEN, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def get(
    port: int,
    path: str = "/touchpoints",
    authorization: str | None = f"Bearer {TOKEN}",
    **query: Any,
) -> tuple[int, dict[str, Any]]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Authorization": authorization} if authorization is not None else {}
    try:
        connection.request("GET", f"{path}?{urlencode(query)}", headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def all_pages(port: int, **query: Any) -> list[list[int]]:
    """Ids of every page, following `next_cursor` until it is null."""
    pages: list[list[int]] = []
    cursor: dict[str, Any] = {}
    while True:
        status, body = get(port, **query, **cursor)
        assert status == 200
        assert set(body) == {"data", "next_cursor"}
        pages.append([row["touchpoint_id"] for row in body["data"]])
        if body["next_cursor"] is None:
            return pages
        assert len(pages) <= len(ROWS), "the pages never end"
        cursor = {"cursor": body["next_cursor"]}


def all_ids(port: int, **query: Any) -> list[int]:
    return [number for page in all_pages(port, **query) for number in page]


def test_listens_on_this_machine_only() -> None:
    server = make_server(ROWS, TOKEN, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
        # On Linux all of 127.0.0.0/8 is local, so a server on 0.0.0.0 would answer here.
        if sys.platform == "linux":
            with pytest.raises(ConnectionRefusedError):
                socket.create_connection(("127.0.0.2", server.server_address[1]), timeout=2)
    finally:
        server.server_close()


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Bearer", "Bearer ", "Bearer wrong", TOKEN, f"Basic {TOKEN}", f"Bearer {TOKEN}x"],
)
def test_refuses_a_missing_or_wrong_token(port: int, authorization: str | None) -> None:
    status, body = get(port, authorization=authorization)
    assert status == 401
    assert "data" not in body
    assert TOKEN not in json.dumps(body)


def test_a_row_keeps_its_fields(port: int) -> None:
    status, body = get(port, limit=2)
    assert status == 200
    assert body["data"] == ROWS[:2]


# 23 rows: with a rest, one by one, exactly one page, and more than there are.
@pytest.mark.parametrize("limit", [1, 5, 22, 23, 24])
def test_pages_return_every_touchpoint_once(port: int, limit: int) -> None:
    pages = all_pages(port, limit=limit)
    assert [number for page in pages for number in page] == list(range(1, 24))
    assert all(len(page) == limit for page in pages[:-1])
    assert 0 < len(pages[-1]) <= limit


def test_pages_without_a_limit_return_every_touchpoint_once(port: int) -> None:
    assert all_ids(port) == list(range(1, 24))


def test_since_is_strictly_after(port: int) -> None:
    assert all_ids(port, since="2026-06-20T08:00:00+07:00") == [21, 22, 23]
    assert all_ids(port, since="2026-06-20T07:59:59+07:00") == [20, 21, 22, 23]


def test_since_compares_moments_and_not_text(port: int) -> None:
    assert all_ids(port, since="2026-06-20T01:00:00+00:00") == [21, 22, 23]


def test_since_works_together_with_pages(port: int) -> None:
    assert all_pages(port, since="2026-06-18T08:00:00+07:00", limit=2) == [[19, 20], [21, 22], [23]]


def test_since_after_the_last_row_is_an_empty_page(port: int) -> None:
    assert all_pages(port, since="2026-06-30T00:00:00+07:00") == [[]]


@pytest.mark.parametrize(
    "query", [{"cursor": "x"}, {"limit": "x"}, {"limit": 0}, {"limit": -1}, {"since": "yesterday"}]
)
def test_a_wrong_parameter_is_a_client_error(port: int, query: dict[str, Any]) -> None:
    status, body = get(port, **query)
    assert status == 400
    assert "data" not in body


def test_another_path_is_not_found(port: int) -> None:
    assert get(port, path="/conversions")[0] == 404


def test_rows_of_the_estate_keep_their_moment() -> None:
    """Server time is UTC+7 and the API says so, otherwise a reader would shift the day."""
    source = built().rows("MktDB", "Touchpoint")
    shown = api_rows(built())
    assert len(shown) == len(source)
    for row, item in zip(source, shown, strict=True):
        assert item["touchpoint_id"] == row["TouchpointID"]
        assert item["touched_at"] == f"{row['TouchedAt'].isoformat()}+07:00"
        assert (item["channel_code"], item["campaign_id"]) == (
            row["ChannelCode"],
            row["CampaignID"],
        )
