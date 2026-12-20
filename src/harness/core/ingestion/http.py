"""A small REST client: pages, bearer token, retries. The token never leaves the host of the API."""

from __future__ import annotations

import http.client
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from email.message import Message
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

from harness.core.ingestion.models import ApiInput
from harness.core.ingestion.readers import parse_json_exactly
from harness.errors import ConfigError, InfrastructureError

ATTEMPTS = 5
TIMEOUT = 60
LONGEST_WAIT = 60.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The standard handler sends the token to wherever the answer points."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def dig(data: Any, path: str | None) -> Any:
    """Return the value at a dotted path, or None when there is none."""
    for part in path.split(".") if path else ():
        data = data.get(part) if isinstance(data, dict) else None
    return data


def same_host(address: str, other: str) -> bool:
    """Tell whether two addresses have the same scheme, host and port."""
    one, two = urlsplit(address), urlsplit(other)
    return (one.scheme, one.netloc.lower()) == (two.scheme, two.netloc.lower())


class ApiReader:
    """Reads the records of one endpoint, page by page."""

    def __init__(
        self,
        source: ApiInput,
        base_url: str,
        token: str | None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Keep the connection details. Nothing is called yet."""
        if urlsplit(base_url).scheme not in ("http", "https"):
            raise ConfigError("The address of an API must start with http:// or https://.")
        self._source = source
        self._address = f"{base_url.rstrip('/')}/{source.endpoint.lstrip('/')}"
        self._token = token
        self._sleep = sleep
        self._opener = urllib.request.build_opener(_NoRedirect)
        self._next_call = 0.0

    def pages(self, since: str | None = None) -> Iterator[list[dict[str, Any]]]:
        """Yield the records of every page."""
        source, given = self._source, self._source.paging_params
        params: dict[str, Any] = dict(source.params)
        if since is not None and source.since_param:
            params[source.since_param] = since
        for name, value in (("limit_param", "limit"), ("size_param", "size")):
            if name in given and value in given:
                params[str(given[name])] = given[value]
        if source.paging == "page":
            params[str(given["param"])] = given.get("start", 1)
        if source.paging == "offset":
            params[str(given["param"])] = 0
        address, seen = self._address, set()
        while True:
            body, headers = self._call(address, params)
            records = self._records(body)
            yield records
            following = self._next(body, headers, records, params, address)
            if following is None:
                return
            address, params = following
            place = (address, urlencode(params))
            if place in seen:
                raise InfrastructureError(f"{self._name}: the pages go in a circle.")
            seen.add(place)

    def _records(self, body: Any) -> list[dict[str, Any]]:
        records = dig(body, self._source.record_path)
        if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
            where = f"`{self._source.record_path}`" if self._source.record_path else "the answer"
            raise InfrastructureError(f"{self._name}: {where} is no list of records.")
        return records

    def _next(
        self,
        body: Any,
        headers: Message,
        records: list[dict[str, Any]],
        params: dict[str, Any],
        address: str,
    ) -> tuple[str, dict[str, Any]] | None:
        kind, given = self._source.paging, self._source.paging_params
        if kind is None or (kind in ("page", "offset") and not records):
            return None
        if kind in ("page", "offset"):
            name = str(given["param"])
            step = 1 if kind == "page" else len(records)
            return address, {**params, name: params[name] + step}
        if kind == "cursor":
            following = dig(body, str(given["next_path"]))
            if following in (None, ""):
                return None
            return address, {**params, str(given["param"]): following}
        link = dig(body, str(given["next_path"])) if "next_path" in given else _link(headers)
        if not link:
            return None
        link = urljoin(address, str(link))
        if not same_host(link, self._address):
            raise InfrastructureError(
                f"{self._name}: the next page is on another host. The token stays here."
            )
        return link, {}  # the link has all parameters

    @property
    def _name(self) -> str:
        return f"{self._source.method} {self._source.endpoint}"

    def _call(self, address: str, params: Mapping[str, Any]) -> tuple[Any, Message]:
        """Call the API, again when it is busy. Messages never hold the answer itself."""
        if params:
            address = f"{address}{'&' if urlsplit(address).query else '?'}{urlencode(params)}"
        request = urllib.request.Request(address, method=self._source.method)  # noqa: S310
        request.add_header("Accept", "application/json")
        if self._token:
            request.add_header("Authorization", f"Bearer {self._token}")
        problem = "did not answer"
        for attempt in range(1, ATTEMPTS + 1):
            self._pace()
            wait = min(0.25 * 2**attempt, LONGEST_WAIT)
            try:
                with self._opener.open(request, timeout=TIMEOUT) as response:
                    return parse_json_exactly(response.read()), response.headers
            except urllib.error.HTTPError as error:
                problem = f"answered with status {error.code}"
                if error.code != 429 and error.code < 500:
                    break
                wait = _retry_after(error.headers, wait)
            except (RecursionError, ValueError):
                problem = "did not answer with JSON"
                break
            except (OSError, http.client.HTTPException):
                problem = "cannot be reached"
            if attempt < ATTEMPTS:
                self._sleep(wait)
        raise InfrastructureError(f"{self._name}: the API {problem}.")

    def _pace(self) -> None:
        """Keep the rate limit of the spec."""
        source = self._source
        if source.requests and source.per_seconds:
            now = time.monotonic()
            if now < self._next_call:
                self._sleep(self._next_call - now)
            self._next_call = max(now, self._next_call) + source.per_seconds / source.requests


def _retry_after(headers: Message, default: float) -> float:
    """Return what the API asks for in seconds. A date is rare, so it counts as the default."""
    text = (headers.get("Retry-After") or "").strip()
    return min(float(text), LONGEST_WAIT) if text.isdigit() else default


def _link(headers: Message) -> str | None:
    """Return the address with `rel="next"` of a Link header."""
    for part in ", ".join(headers.get_all("Link") or ()).split(","):
        address, _, rest = part.strip().partition(">")
        if address.startswith("<") and 'rel="next"' in rest.replace(" ", ""):
            return address[1:]
    return None
