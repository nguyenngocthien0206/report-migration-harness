"""APIs that answer badly: slow down, break halfway, refuse, or send the client elsewhere.

A failed run must leave landing as it was, and the next one must be complete.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from estate_project import TOKEN, Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    TOUCH,
    Load,
    error_text,
    full_bindings,
    ingest,
    set_source,
    unchanged,
)
from paged_api import SIZE, Answer, PagedApi, landed, paged_project, records, serving

BINDINGS = full_bindings("api")
MAX_TRIES = 5
RETRY_AFTER = 3


def answer(status: int, body: str, **headers: str) -> Answer:
    named = {name.replace("_", "-"): value for name, value in headers.items()}
    return status, {"Content-Type": "application/json"} | named, body.encode()


def always(page: int, failure: Answer) -> Callable[[int, int], Answer | None]:
    """Fail every time this page is asked for."""
    return lambda asked, attempt: failure if asked == page else None


def once(page: int, failure: Answer) -> Callable[[int, int], Answer | None]:
    """Fail the first time only."""
    return lambda asked, attempt: failure if asked == page and attempt == 1 else None


# The second page of three fails for good. The reason decides the exit code only where it is clear.
BROKEN: dict[str, tuple[Answer, tuple[int, ...]]] = {
    "server error": (answer(500, '{"error": "out of order"}'), (3,)),
    "cut off": (answer(200, '{"result": {"items": [{"touchpoint_id": 11, "visi'), (1, 3)),
    "no records": (answer(200, '{"message": "please try later"}'), (1, 3)),
    "bad value": (
        answer(
            200,
            '{"result": {"items": [{"touchpoint_id": "eleven", "visitor_id": 1, "campaign_id": 1,'
            ' "channel_code": "SEARCH", "touched_at": "2026-01-02T00:00:00+07:00"}]},'
            ' "paging": {"next": null}}',
        ),
        (1,),
    ),
    "key twice": (
        answer(
            200,
            '{"result": {"items": [{"touchpoint_id": 1, "visitor_id": 1, "campaign_id": 1,'
            ' "channel_code": "SEARCH", "touched_at": "2026-01-02T00:00:00+07:00"}]},'
            ' "paging": {"next": null}}',
        ),
        (1,),
    ),
}
SLOW = {
    "429": answer(429, '{"error": "slow down"}', Retry_After=str(RETRY_AFTER)),
    "500": answer(500, '{"error": "try again"}'),
    "503": answer(503, "<html>maintenance</html>"),
}


@dataclass(frozen=True, slots=True)
class Broken:
    """A first load, a run that fails on page 2, and one after the API is well again."""

    api: PagedApi
    before: Load
    failed: Load
    fixed: Load
    tries: int


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("api_failures") / "pristine")


@pytest.fixture(scope="module")
def broken(pristine: Project) -> Results[tuple[str, str], Broken]:
    def run(name: str, binding: str) -> Broken:
        api = PagedApi("cursor", records(pristine, SIZE), TOKEN)
        with serving(api):
            folder = f"{name.replace(' ', '-')}-{binding}"
            project = paged_project(pristine, folder, api, incremental=False)
            before = ingest(project, TOUCH, binding)
            api.rows = records(pristine, 3 * SIZE)
            api.seen.clear()
            api.fail = always(1, BROKEN[name][0])
            failed = ingest(project, TOUCH, binding)
            tries = len(api.pages(1))
            api.seen.clear()
            api.fail = lambda page, attempt: None
            return Broken(api, before, failed, ingest(project, TOUCH, binding), tries)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in BROKEN for b in BINDINGS})


@pytest.fixture(scope="module")
def slow(pristine: Project) -> Results[tuple[str, str], tuple[PagedApi, Load]]:
    def run(name: str, binding: str) -> tuple[PagedApi, Load]:
        api = PagedApi("cursor", records(pristine, 2 * SIZE), TOKEN, fail=once(1, SLOW[name]))
        with serving(api):
            project = paged_project(pristine, f"slow-{name}-{binding}", api, incremental=False)
            return api, ingest(project, TOUCH, binding)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in SLOW for b in BINDINGS})


each_binding = pytest.mark.parametrize("binding", BINDINGS)


@each_binding
@pytest.mark.parametrize("name", list(BROKEN))
def test_a_failure_on_the_second_page_changes_nothing(
    broken: Results[tuple[str, str], Broken], binding: str, name: str
) -> None:
    run = broken[name, binding]
    assert run.before.rows == SIZE
    error_text(run.failed, code=BROKEN[name][1])
    unchanged(run.before, run.failed)


@each_binding
@pytest.mark.parametrize("name", list(BROKEN))
def test_the_run_after_a_failure_is_complete(
    broken: Results[tuple[str, str], Broken], binding: str, name: str
) -> None:
    run = broken[name, binding]
    assert run.fixed.table.only(COLUMNS[TOUCH]) == landed(run.api.rows)
    assert len(run.fixed.table.rows) == 3 * SIZE


@each_binding
def test_a_server_error_is_tried_again_but_not_forever(
    broken: Results[tuple[str, str], Broken], binding: str
) -> None:
    assert 2 <= broken["server error", binding].tries <= MAX_TRIES


@each_binding
@pytest.mark.parametrize("name", list(SLOW))
def test_a_passing_error_is_tried_again(
    slow: Results[tuple[str, str], tuple[PagedApi, Load]], binding: str, name: str
) -> None:
    api, load = slow[name, binding]
    assert load.rows == 2 * SIZE
    assert load.table.only(COLUMNS[TOUCH]) == landed(api.rows)
    assert len(api.pages(1)) >= 2


@each_binding
def test_retry_after_is_honoured(
    slow: Results[tuple[str, str], tuple[PagedApi, Load]], binding: str
) -> None:
    first, second = slow["429", binding][0].pages(1)[:2]
    assert second - first >= RETRY_AFTER - 0.1


@each_binding
@pytest.mark.parametrize(("token", "endpoint"), [("another-token", None), (TOKEN, "/v1/nothing")])
def test_a_refusal_stops_at_once(
    pristine: Project, binding: str, token: str, endpoint: str | None
) -> None:
    """Trying a refused token again can lock an account."""
    api = PagedApi("cursor", records(pristine, SIZE), token)
    with serving(api):
        name = f"refused-{endpoint is None}-{binding}"
        project = paged_project(pristine, name, api, incremental=False)
        if endpoint:
            set_source(project, TOUCH, endpoint=endpoint)
        load = ingest(project, TOUCH, binding)
    error_text(load, "404" if endpoint else "401", code=3)
    assert len(api.seen) == 1
    assert not (load.landing and load.landing.rows)


@each_binding
def test_nobody_answers(pristine: Project, binding: str) -> None:
    api = PagedApi("cursor", [], TOKEN)
    with serving(api):
        project = paged_project(pristine, f"down-{binding}", api, incremental=False)
    load = ingest(project, TOUCH, binding)
    error_text(load, "/v1/items", code=3)


@each_binding
@pytest.mark.parametrize("style", ["link", "header"])
def test_a_next_link_to_another_host_is_refused(
    pristine: Project, binding: str, style: str
) -> None:
    """Following it would hand the token to a stranger."""
    stranger = PagedApi(style, records(pristine, 2 * SIZE), TOKEN)
    api = PagedApi(style, records(pristine, 2 * SIZE), TOKEN)
    with serving(stranger), serving(api):
        api.next_host = stranger.url.replace("127.0.0.1", "localhost")
        project = paged_project(pristine, f"host-{style}-{binding}", api, incremental=False)
        load = ingest(project, TOUCH, binding)
    assert load.done.code in (1, 3), load.done.text
    assert stranger.seen == []
    assert not (load.landing and load.landing.rows)


@each_binding
def test_a_redirect_to_another_host_does_not_get_the_token(pristine: Project, binding: str) -> None:
    stranger = PagedApi("cursor", records(pristine, SIZE), TOKEN)
    api = PagedApi("cursor", records(pristine, SIZE), TOKEN)
    with serving(stranger), serving(api):
        there = stranger.url.replace("127.0.0.1", "localhost")
        api.fail = always(0, answer(302, "", Location=f"{there}/v1/items?site=demo"))
        project = paged_project(pristine, f"redirect-{binding}", api, incremental=False)
        load = ingest(project, TOUCH, binding)
    assert load.done.code in (1, 3), load.done.text
    assert [given for _, _, given in stranger.seen if given] == []
