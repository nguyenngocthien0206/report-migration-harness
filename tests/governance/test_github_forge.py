"""The `git` approvals binding against a mock GitHub on 127.0.0.1 (D-041, Q-047).

Only the endpoints, headers and paging of `docs/REFERENCES.md` ("GitHub REST API") are served.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from signoff_support import REPOSITORY, TOKEN, MockGitHub, free_port, mock_github

from harness.bindings.approvals.git.github import GitHubForge
from harness.errors import ConfigError, InfrastructureError

OWNER, NAME = REPOSITORY.split("/")


@pytest.fixture
def mock() -> Iterator[MockGitHub]:
    with mock_github() as server:
        yield server


def forge(mock: MockGitHub, token: str = TOKEN) -> GitHubForge:
    return GitHubForge(provider="github", api_url=mock.url, repository=REPOSITORY, token=token)


def test_every_request_carries_the_documented_headers(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    mock.review(7, "retail-lead-a", "APPROVED")
    mock.teams["example-org/retail-sme"] = ["retail-sme-c"]
    binding = forge(mock)
    binding.pull_request(7)
    binding.reviews(7)
    binding.files(7)
    binding.team_members("example-org/retail-sme")
    assert len(mock.seen) == 4
    for seen in mock.seen:
        assert seen.headers["accept"] == "application/vnd.github+json"
        assert seen.headers["x-github-api-version"] == "2026-03-10"
        assert seen.headers["authorization"] == f"Bearer {TOKEN}"
    assert mock.unknown == []


def test_only_documented_endpoints_are_used(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    mock.teams["example-org/retail-sme"] = ["retail-sme-c"]
    binding = forge(mock)
    binding.pull_request(7)
    binding.reviews(7)
    binding.files(7)
    binding.team_members("example-org/retail-sme")
    assert [(seen.method, seen.path) for seen in mock.seen] == [
        ("GET", f"/repos/{OWNER}/{NAME}/pulls/7"),
        ("GET", f"/repos/{OWNER}/{NAME}/pulls/7/reviews"),
        ("GET", f"/repos/{OWNER}/{NAME}/pulls/7/files"),
        ("GET", "/orgs/example-org/teams/retail-sme/members"),
    ]
    for seen in mock.seen[1:]:
        assert seen.query["per_page"] == ["100"]


def test_the_binding_opens_no_pull_request() -> None:
    """Q-049: the harness never pushes, so a human opens the pull request."""
    assert not hasattr(GitHubForge, "open_pull_request")


def test_pull_request_fields(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    pull = forge(mock).pull_request(7)
    assert (pull.number, pull.author, pull.state, pull.merged) == (7, "author-h", "open", False)
    assert pull.head_sha == f"{7:040x}"


@pytest.mark.parametrize(("state", "merged"), [("closed", True), ("closed", False)])
def test_merged_is_read_from_the_pull_request(mock: MockGitHub, state: str, merged: bool) -> None:
    mock.pull(7, "author-h", state=state, merged=merged)
    pull = forge(mock).pull_request(7)
    assert (pull.state, pull.merged) == (state, merged)


def test_files_follow_every_page(mock: MockGitHub) -> None:
    names = [f"migrations/RET-001-monthly-net-revenue/file-{n:03d}.yaml" for n in range(7)]
    mock.pull(7, "author-h", files=names)
    mock.page_size = 3
    assert list(forge(mock).files(7)) == names
    assert [seen.query.get("page", ["1"])[0] for seen in mock.seen] == ["1", "2", "3"]


def test_reviews_follow_every_page_in_order(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    states = ["COMMENTED", "APPROVED", "CHANGES_REQUESTED", "APPROVED", "DISMISSED"]
    for state in states:
        mock.review(7, "retail-lead-a", state)
    mock.page_size = 2
    found = forge(mock).reviews(7)
    assert [review.state for review in found] == states
    assert all(review.reviewer == "retail-lead-a" for review in found)
    pages = [seen.query.get("page", ["1"])[0] for seen in mock.seen]
    assert pages == ["1", "2", "3"]


def test_team_members_follow_every_page(mock: MockGitHub) -> None:
    members = [f"member-{n:03d}" for n in range(1, 8)]
    mock.teams["example-org/retail-uat"] = members
    mock.page_size = 3
    assert list(forge(mock).team_members("example-org/retail-uat")) == members


def test_next_page_outside_the_api_is_never_followed(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    for _ in range(3):
        mock.review(7, "retail-lead-a", "APPROVED")
    mock.page_size = 1
    mock.next_url = f"http://127.0.0.1:{free_port()}/steal?token=1"
    with pytest.raises(InfrastructureError):
        forge(mock).reviews(7)
    assert len(mock.seen) == 1


@pytest.mark.parametrize("code", [401, 403, 404])
def test_refused_or_unknown_is_a_configuration_error(mock: MockGitHub, code: int) -> None:
    mock.status[f"/repos/{OWNER}/{NAME}/pulls/7"] = code
    with pytest.raises(ConfigError):
        forge(mock).pull_request(7)


def test_wrong_token_is_a_configuration_error(mock: MockGitHub) -> None:
    mock.pull(7, "author-h")
    with pytest.raises(ConfigError):
        forge(mock, token="wrong").pull_request(7)  # noqa: S106 - a test value


@pytest.mark.parametrize("code", [500, 502, 503])
def test_server_errors_are_infrastructure_errors(mock: MockGitHub, code: int) -> None:
    mock.status["/orgs/example-org/teams/retail-sme/members"] = code
    with pytest.raises(InfrastructureError):
        forge(mock).team_members("example-org/retail-sme")


def test_no_server_is_an_infrastructure_error() -> None:
    binding = GitHubForge(
        provider="github",
        api_url=f"http://127.0.0.1:{free_port()}",
        repository=REPOSITORY,
        token=TOKEN,
    )
    with pytest.raises(InfrastructureError):
        binding.pull_request(7)


@pytest.mark.parametrize("repository", ["", "example-org", "example-org/", "/name", "a/b/c"])
def test_repository_is_owner_and_name(repository: str) -> None:
    with pytest.raises(ConfigError):
        GitHubForge(
            provider="github", api_url="http://127.0.0.1:1", repository=repository, token=""
        )


def test_only_github_is_known() -> None:
    with pytest.raises(ConfigError):
        GitHubForge(
            provider="gitlab", api_url="http://127.0.0.1:1", repository=REPOSITORY, token=""
        )


@pytest.mark.parametrize("team", ["example-org", "retail-sme", "example-org/"])
def test_team_is_org_and_slug(mock: MockGitHub, team: str) -> None:
    with pytest.raises(ConfigError):
        forge(mock).team_members(team)
