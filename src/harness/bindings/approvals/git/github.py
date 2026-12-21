"""Reads reviews and teams from the GitHub REST API, with the standard library only.

Endpoints, headers and paging: `docs/REFERENCES.md`, section "Sign-off: Git signatures, GitHub
REST API, CODEOWNERS" (retrieved 2026-12-21).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from harness.errors import ConfigError, InfrastructureError
from harness.interfaces import PullRequest, Review

API_VERSION = "2026-03-10"
PAGE = 100  # the most `per_page` allows
NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')
TIMEOUT = 30


class GitHubForge:
    """The approvals binding of profile `enterprise` on GitHub (D-041)."""

    name = "git"
    layer = "approvals"
    version = "0.1.0"

    def __init__(self, *, provider: str, api_url: str, repository: str, token: str) -> None:
        """Keep where the API is, which repository and the token."""
        if provider != "github":
            raise ConfigError(f"The `git` approvals binding knows `github`, not `{provider}`.")
        owner, _, name = repository.partition("/")
        if not owner or not name or "/" in name:
            raise ConfigError(f"GITHUB_REPOSITORY must be `owner/name`, not `{repository}`.")
        self._api = api_url.rstrip("/")
        self._repo = f"{quote(owner, safe='')}/{quote(name, safe='')}"
        self._token = token

    def pull_request(self, number: int) -> PullRequest:
        """Return a pull request."""
        data, _ = self._call("GET", f"/repos/{self._repo}/pulls/{int(number)}")
        return _pull(data)

    def reviews(self, number: int) -> Sequence[Review]:
        """Return every review of a pull request, in the order GitHub gives: oldest first."""
        items = self._pages(f"/repos/{self._repo}/pulls/{int(number)}/reviews")
        return [
            Review(
                reviewer=str((item.get("user") or {}).get("login") or ""),
                state=str(item.get("state") or ""),
                submitted_at=str(item.get("submitted_at") or ""),
                commit_id=str(item.get("commit_id") or ""),
            )
            for item in items
        ]

    def team_members(self, team: str) -> Sequence[str]:
        """Return the logins of team `org/slug`, members of child teams included."""
        org, _, slug = team.partition("/")
        if not org or not slug:
            raise ConfigError(f"A team is named `org/team`, not `{team}`.")
        path = f"/orgs/{quote(org, safe='')}/teams/{quote(slug, safe='')}/members"
        return [str((item or {}).get("login") or "") for item in self._pages(path)]

    def open_pull_request(self, *, title: str, head: str, base: str, body: str) -> PullRequest:
        """Open a pull request and return it."""
        data, _ = self._call(
            "POST",
            f"/repos/{self._repo}/pulls",
            {"title": title, "head": head, "base": base, "body": body},
        )
        return _pull(data)

    def _pages(self, path: str) -> list[dict[str, Any]]:
        """Read every page of a list, following the `link` header."""
        found: list[dict[str, Any]] = []
        url: str | None = f"{self._api}{path}?per_page={PAGE}"
        while url:
            data, link = self._call("GET", url)
            if not isinstance(data, list):
                raise InfrastructureError(f"GitHub answered {path} without a list.")
            found.extend(item for item in data if isinstance(item, dict))
            match = NEXT.search(link)
            url = match[1] if match else None
            if url and not url.startswith(f"{self._api}/"):
                raise InfrastructureError(f"GitHub sent a next page outside {self._api}: {url}")
        return found

    def _call(
        self, method: str, target: str, payload: dict[str, Any] | None = None
    ) -> tuple[Any, str]:
        """Send one request and return the decoded body and the `link` header."""
        url = target if target.startswith(self._api) else f"{self._api}{target}"
        request = urllib.request.Request(  # noqa: S310 - the API address is configured
            url,
            method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "report-migration-harness",
                **({"Content-Type": "application/json"} if payload is not None else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
                body = response.read()
                link = response.headers.get("link") or ""
        except urllib.error.HTTPError as error:
            raise _http_error(method, target, error) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise InfrastructureError(f"GitHub is not reachable at {self._api}: {error}") from error
        try:
            return json.loads(body or b"null"), link
        except json.JSONDecodeError as error:
            raise InfrastructureError(f"GitHub sent no JSON for {method} {target}.") from error


def _pull(data: Any) -> PullRequest:
    if not isinstance(data, dict):
        raise InfrastructureError("GitHub answered without a pull request.")
    return PullRequest(
        number=int(data.get("number") or 0),
        author=str((data.get("user") or {}).get("login") or ""),
        head_sha=str((data.get("head") or {}).get("sha") or ""),
        state=str(data.get("state") or ""),
        url=str(data.get("html_url") or ""),
    )


def _http_error(method: str, target: str, error: urllib.error.HTTPError) -> Exception:
    where = target.split("?")[0]
    if error.code in (401, 403):
        return ConfigError(
            f"GitHub refused {method} {where} ({error.code}). Check the token and its permissions."
        )
    if error.code == 404:
        return ConfigError(f"GitHub knows no {where} (404), or the token cannot see it.")
    return InfrastructureError(f"GitHub answered {method} {where} with {error.code}.")
