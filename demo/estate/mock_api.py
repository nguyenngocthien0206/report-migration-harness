"""Stand-in for a web analytics API: touchpoints with a token and pages. Local use only."""

from __future__ import annotations

import datetime as dt
import hmac
import http.client
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from estate.data import Row

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_LIMIT = 100
MAX_LIMIT = 500

type Source = Sequence[Row] | Callable[[], Sequence[Row]]


def page(
    rows: Sequence[Row], cursor: int = 0, limit: int = DEFAULT_LIMIT, since: str | None = None
) -> dict[str, Any]:
    """Return rows after the cursor, changed after `since`, and the cursor of the next page."""
    start = _moment(since) if since else None
    found = [
        row
        for row in sorted(rows, key=lambda row: int(row["touchpoint_id"]))
        if row["touchpoint_id"] > cursor and (start is None or _moment(row["touched_at"]) > start)
    ]
    data = found[:limit]
    return {"data": data, "next_cursor": data[-1]["touchpoint_id"] if len(found) > limit else None}


def _moment(text: str) -> dt.datetime:
    value = dt.datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError(f"`{text}` needs a UTC offset")
    return value


def make_server(
    source: Source, token: str, port: int = 0, name: str = "harness-demo"
) -> ThreadingHTTPServer:
    """Return a server on localhost. Port 0 takes a free one. The caller runs and closes it."""

    class Handler(BaseHTTPRequestHandler):
        server_version = name

        def log_message(self, format: str, *args: object) -> None:
            """Stay quiet."""

        def _answer(self, status: HTTPStatus, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self) -> bool:
            given = self.headers.get("Authorization", "").encode("utf-8", "replace")
            if hmac.compare_digest(given, f"Bearer {token}".encode()):
                return True
            self._answer(HTTPStatus.UNAUTHORIZED, {"error": "A valid bearer token is needed."})
            return False

        def do_GET(self) -> None:
            """Return one page of touchpoints."""
            address = urlsplit(self.path)
            if not self._allowed():
                return
            if address.path != "/touchpoints":
                self._answer(HTTPStatus.NOT_FOUND, {"error": "Only /touchpoints exists."})
                return
            query = {name: values[-1] for name, values in parse_qs(address.query).items()}
            try:
                limit = int(query.get("limit", DEFAULT_LIMIT))
                if not 1 <= limit <= MAX_LIMIT:
                    raise ValueError(f"`limit` must be from 1 to {MAX_LIMIT}")
                rows = source() if callable(source) else source
                body = page(rows, int(query.get("cursor", 0)), limit, query.get("since"))
            except ValueError as error:
                self._answer(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            self._answer(HTTPStatus.OK, body)

        def do_POST(self) -> None:
            """Stop the server on `/shutdown`, so that no process id has to be trusted."""
            if not self._allowed():
                return
            if self.path != "/shutdown":
                self._answer(HTTPStatus.NOT_FOUND, {"error": "Only /shutdown exists."})
                return
            self._answer(HTTPStatus.OK, {"status": "stopping"})
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    return ThreadingHTTPServer((HOST, port), Handler)


def name_at(port: int) -> str | None:
    """Return the name of the server on this port, or None when none answers."""
    connection = http.client.HTTPConnection(HOST, port, timeout=5)
    try:
        connection.request("GET", "/")
        return (connection.getresponse().getheader("Server") or "").split(" ")[0]
    except (OSError, OverflowError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def request(port: int, token: str, path: str, method: str = "GET") -> dict[str, Any] | None:
    """Call the API. None means that nothing answers, or not with this token."""
    call = urllib.request.Request(
        f"http://{HOST}:{port}{path}",
        method=method,
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(call, timeout=5) as response:  # noqa: S310
            body: dict[str, Any] = json.loads(response.read())
            return body
    except (urllib.error.URLError, OSError, ValueError):
        return None
