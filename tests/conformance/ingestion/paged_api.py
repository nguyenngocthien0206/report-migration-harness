"""A small API that pages in every way of SPEC 30 and can fail on purpose.

It answers with records below a dotted path, and needs a token and a fixed parameter on every page.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from estate_project import Project
from ingestion_support import TOUCH, Row, ordered, set_load, set_source, touch_row

from estate.sources import read_api_rows

PATH = "/v1/items"
RECORDS = "result.items"
SITE = "demo"
SIZE = 10
MOST = 200  # requests; a client that never stops gets errors instead of a hanging test

type Answer = tuple[int, dict[str, str], bytes]

PAGINATION: dict[str, dict[str, Any]] = {
    "page": {
        "type": "page",
        "params": {"param": "page", "start": 1, "size_param": "per_page", "size": SIZE},
    },
    "offset": {
        "type": "offset",
        "params": {"param": "skip", "limit_param": "take", "limit": SIZE},
    },
    "cursor": {
        "type": "cursor",
        "params": {
            "param": "after",
            "next_path": "paging.next",
            "limit_param": "take",
            "limit": SIZE,
        },
    },
    "link": {"type": "link", "params": {"next_path": "paging.next"}},
    "header": {"type": "link", "params": {}},
}


@dataclass
class PagedApi:
    """The state of the server. Tests change `rows` and `fail` while it runs."""

    style: str
    rows: list[dict[str, Any]]
    token: str
    fail: Callable[[int, int], Answer | None] = lambda page, attempt: None
    """Gets the page, from 0, and how often it was asked for, from 1."""
    next_host: str | None = None
    seen: list[tuple[float, str, str | None]] = field(default_factory=list)
    """Time, path and `Authorization` of every request."""
    url: str = ""

    def pages(self, page: int) -> list[float]:
        """When a page was asked for."""
        return [at for at, path, _ in self.seen if self._start(self._query(path)) == page * SIZE]

    def answer(self, path: str, authorization: str | None) -> Answer:
        """Return one page, or the error that the test wants."""
        self.seen.append((time.monotonic(), path, authorization))
        query = self._query(path)
        if authorization != f"Bearer {self.token}":
            return self._json(401, {"error": "A valid bearer token is needed."})
        if urlsplit(path).path != PATH:
            return self._json(404, {"error": "There is nothing here."})
        if query.get("site") != SITE or len(self.seen) > MOST:
            return self._json(400, {"error": "`site` is missing, or these are too many requests."})
        start = self._start(query)
        failure = self.fail(start // SIZE, len(self.pages(start // SIZE)))
        if failure:
            return failure
        try:
            rows = self._since(query.get("since"))
        except ValueError:
            return self._json(400, {"error": "`since` needs a time with an offset."})
        more = len(rows) > start + SIZE
        body: dict[str, Any] = {"result": {"items": rows[start : start + SIZE]}}
        headers = {}
        if self.style == "cursor":
            body["paging"] = {"next": self._opaque(start + SIZE) if more else None}
        if self.style == "link":
            body["paging"] = {"next": self._link(query, start + SIZE) if more else None}
        if self.style == "header":
            links = [f'<{self._link(query, 0)}>; rel="first"']
            links += [f'<{self._link(query, start + SIZE)}>; rel="next"'] if more else []
            headers["Link"] = ", ".join(links)
        return self._json(200, body, headers)

    def _since(self, text: str | None) -> list[dict[str, Any]]:
        """Records changed at this time or later."""
        if text is None:
            return self.rows
        since = dt.datetime.fromisoformat(text)
        if since.tzinfo is None:
            raise ValueError(text)
        return [r for r in self.rows if dt.datetime.fromisoformat(r["touched_at"]) >= since]

    def _start(self, query: dict[str, str]) -> int:
        try:
            if self.style == "page":
                return (int(query.get("page", 1)) - 1) * int(query.get("per_page", SIZE))
            if self.style == "cursor":
                text = query.get("after")
                return int(base64.b64decode(text)[3:]) if text else 0
            return int(query.get("skip", 0))
        except ValueError:
            return -1

    @staticmethod
    def _query(path: str) -> dict[str, str]:
        return {name: values[-1] for name, values in parse_qs(urlsplit(path).query).items()}

    @staticmethod
    def _opaque(start: int) -> str:
        """A cursor with `+` and `=`, which must be encoded in an address."""
        return base64.b64encode(b"\xfb\xef\xbe" + str(start).encode()).decode()

    def _link(self, query: dict[str, str], start: int) -> str:
        kept = "".join(f"&{k}={quote(v)}" for k, v in query.items() if k != "skip")
        return f"{self.next_host or self.url}{PATH}?skip={start}{kept}"

    @staticmethod
    def _json(status: int, body: Any, headers: dict[str, str] | None = None) -> Answer:
        kind = {"Content-Type": "application/json"}
        return status, kind | (headers or {}), json.dumps(body).encode()


@contextmanager
def serving(api: PagedApi) -> Iterator[PagedApi]:
    """Run the server on a free local port."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, headers, body = api.answer(self.path, self.headers.get("Authorization"))
            self.send_response(status)
            for name, value in (headers | {"Content-Length": str(len(body))}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Stay quiet."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
    api.url = f"http://127.0.0.1:{server.server_port}"
    try:
        yield api
    finally:
        server.shutdown()
        server.server_close()


# --- projects that use it ---


def paged_project(pristine: Project, name: str, api: PagedApi, incremental: bool) -> Project:
    """Point the touchpoint spec to the API of this suite."""
    project = pristine.copy(pristine.root.with_name(name))
    project.api_at(api.url)
    since = {"param": "since", "cursor_field": "touched_at"}
    set_source(
        project,
        TOUCH,
        endpoint=PATH,
        record_path=RECORDS,
        pagination=PAGINATION[api.style],
        params={"site": SITE},
        incremental=since if incremental else None,
    )
    if not incremental:
        set_load(project, TOUCH, mode="full", strategy="replace", cursor=None)
    return project


def records(project: Project, count: int) -> list[Row]:
    """The first touchpoints of the estate."""
    rows = read_api_rows(project.root)[:count]
    assert len(rows) == count
    return rows


def landed(rows: list[Row]) -> list[Row]:
    """API records as they must be in landing."""
    return ordered(map(touch_row, rows))
