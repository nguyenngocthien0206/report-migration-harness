"""Reads the records of an API with `dlt.sources.rest_api`."""

from __future__ import annotations

import datetime as dt
import os
import time
from typing import Any
from urllib.parse import urljoin, urlsplit

# The same patience as the built-in binding.
os.environ["RUNTIME__REQUEST_MAX_ATTEMPTS"] = "5"
os.environ["RUNTIME__REQUEST_BACKOFF_FACTOR"] = "0.5"

from dlt.sources.helpers.rest_client import paginators
from dlt.sources.rest_api import rest_api_resources

from harness.core.ingestion.readers import parse_json_exactly


class ApiProblem(RuntimeError):
    """An answer that cannot be used."""


class CountingOffset(paginators.OffsetPaginator):
    """Goes on by the number of records that came. dlt adds the limit, and so it skips records
    when the API gives fewer than it was asked for."""

    def update_state(self, response: Any, data: list[Any] | None = None) -> None:
        """Set the offset of the next page."""
        self.value_step = len(data or ())
        super().update_state(response, data)


def read(job: dict[str, Any]) -> Any:
    """Return the resource that yields the records of the endpoint."""
    source = job["source"]
    base_url = os.environ.get(source["base_url_ref"] or "") or source["base_url"]
    params = {**source["params"], **page_size(source)}
    if job["mode"] == "incremental" and source["since_param"]:
        cursor = next(column for column in job["columns"] if column["name"] == job["cursor"])
        params[source["since_param"]] = {
            "type": "incremental",
            "cursor_path": cursor["source"],
            "initial_value": job["initial"],
            "last_value_func": latest,
            "primary_key": (),  # `LandingRows` drops the rows that are in landing already
            "on_cursor_value_missing": "include",
        }
    client: dict[str, Any] = {"base_url": base_url}
    if source["auth_ref"]:
        client["auth"] = {"type": "bearer", "token": os.environ[source["auth_ref"]]}
    endpoint = {
        "path": source["endpoint"],
        "method": source["method"],
        "params": params,
        "paginator": paginator(source),
        "response_actions": [lambda response, **_: check(response, source)],
    }
    if source["record_path"]:
        endpoint["data_selector"] = source["record_path"]
    name = f"{job['spec'].rpartition('.')[2]}_records"
    config: Any = {"client": client, "resources": [{"name": name, "endpoint": endpoint}]}
    resources = rest_api_resources(config)
    return resources[0]


def latest(values: Any) -> Any:
    """Return the highest cursor value. Times can have different offsets, so text will not do."""

    def moment(value: Any) -> Any:
        try:
            return dt.datetime.fromisoformat(value) if isinstance(value, str) else value
        except ValueError:
            return value

    return max(values, key=moment)


def page_size(source: dict[str, Any]) -> dict[str, Any]:
    """Return the parameters that stay the same on every page."""
    given = source["paging_params"]
    pairs = (("limit_param", "limit"), ("size_param", "size"))
    if source["paging"] == "offset":
        return {}  # the paginator sends them
    return {given[name]: given[value] for name, value in pairs if name in given and value in given}


def paginator(source: dict[str, Any]) -> Any:
    """Return the dlt paginator for the way this API pages."""
    given = source["paging_params"]
    match source["paging"]:
        case "page":
            # dlt expects a total by default, and shows the whole answer when there is none.
            return paginators.PageNumberPaginator(
                base_page=given.get("start", 1), page_param=given["param"], total_path=None
            )
        case "offset":
            return CountingOffset(
                limit=given["limit"],
                offset_param=given["param"],
                limit_param=given["limit_param"],
                total_path=None,
            )
        case "cursor":
            return paginators.JSONResponseCursorPaginator(
                cursor_path=given["next_path"], cursor_param=given["param"]
            )
        case "link" if "next_path" in given:
            return paginators.JSONLinkPaginator(next_url_path=given["next_path"])
        case "link":
            return paginators.HeaderLinkPaginator()
    return paginators.SinglePagePaginator()


def dig(data: Any, path: str | None) -> Any:
    """Return the value at a dotted path, or None when there is none."""
    for part in path.split(".") if path else ():
        data = data.get(part) if isinstance(data, dict) else None
    return data


def check(response: Any, source: dict[str, Any]) -> Any:
    """Check one answer before dlt reads it. Decimals stay exact, and the token stays here."""
    if source["requests"] and source["per_seconds"]:
        time.sleep(source["per_seconds"] / source["requests"])
    if not response.ok:
        return response  # dlt tries again, or stops
    try:
        body = parse_json_exactly(response.content)
    except (ValueError, RecursionError):
        raise ApiProblem("the API did not answer with JSON") from None
    records = dig(body, source["record_path"])
    if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
        raise ApiProblem(f"`{source['record_path'] or 'the answer'}` is no list of records")
    response.json = lambda **_: body
    if source["paging"] == "link":
        path = source["paging_params"].get("next_path")
        link = dig(body, path) if path else response.links.get("next", {}).get("url")
        here, there = urlsplit(response.url), urlsplit(urljoin(response.url, link or ""))
        if (here.scheme, here.netloc) != (there.scheme, there.netloc):
            raise ApiProblem("the next page is on another host; the token stays here")
    return response
