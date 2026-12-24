"""Breaks: what `harness recon run` keeps, and when it is late (SPEC 25.4).

A recon on two small tables written by hand gives the breaks, so that a run takes no load and no
build. The store is a log: a line is never changed, and the last line of an id counts.
What people may do with a break is in `test_breaks_update.py`.
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "recon"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from breaks_support import (  # noqa: E402
    ACCEPT,
    POLICY,
    RECON,
    RECON_FILE,
    SPEC,
    current,
    january,
    listed,
    moment,
    opened,
    opened_long_ago,
    records,
    tiny_project,
    update,
)
from estate_project import Project  # noqa: E402
from recon_support import MART, STORE, execute  # noqa: E402
from signoff_support import harness  # noqa: E402


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tiny_project(tmp_path_factory.mktemp("breaks") / "base")


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


# --- what a run keeps -----------------------------------------------------------------------------


def test_a_difference_opens_one_break_with_its_numbers(root: Path) -> None:
    name = opened(root)
    (record,) = records(root)
    assert re.fullmatch(r"brk-[0-9a-f]{12}", name)
    expected = {
        "id": name,
        "recon_id": RECON,
        "env": "dev",
        "partition": {"report_month": "2026-01"},
        "measure": "gross",
        "severity": "critical",
        "left": "300",
        "right": "310",
        "diff": "10",
        "unexplained": "10",
        "occurrences": 1,
        "status": "open",
        "root_cause": None,
        "resolution": None,
        "linked_incident": None,
        "accepted_by": [],
        "owner": "retail-owner@example.com",
    }
    assert {key: record[key] for key in expected} == expected
    assert record["first_seen"] == record["last_seen"]


def test_a_recon_that_ties_out_opens_nothing(root: Path) -> None:
    assert january(root, 0) == {"opened": [], "reopened": [], "seen": [], "resolved": []}
    assert records(root) == []
    assert listed(root) == []


def test_the_id_is_stable_and_belongs_to_one_measure_and_partition(root: Path) -> None:
    first = opened(root)
    (root / STORE).unlink()
    assert opened(root, -70) == first, "another difference, but the same place"
    execute(Project(root), f"update {MART} set order_count = 9")  # noqa: S608
    found = january(root, 5)
    assert found["seen"] == [first]
    assert len(set(found["opened"])) == 2, "the orders of both months"
    assert first not in found["opened"]


def test_seeing_a_break_again_counts_and_keeps_what_people_wrote(root: Path) -> None:
    name = opened(root)
    before = current(root, name)
    update(
        root,
        name,
        *("--status", "investigating", "--root-cause", "mapping", "--owner", "sme@example.com"),
        *("--incident", "INC-1"),
    )
    assert january(root, 12) == {"opened": [], "reopened": [], "seen": [name], "resolved": []}
    after = current(root, name)
    assert (after["occurrences"], after["diff"]) == (2, "12")
    assert after["first_seen"] == before["first_seen"]
    assert moment(after["last_seen"]) >= moment(before["last_seen"])
    kept = {key: after[key] for key in ("status", "root_cause", "owner", "linked_incident")}
    assert kept == {
        "status": "investigating",
        "root_cause": "mapping",
        "owner": "sme@example.com",
        "linked_incident": "INC-1",
    }


def test_a_break_resolves_when_it_ties_out_and_opens_again(root: Path) -> None:
    name = opened(root)
    assert january(root, 0)["resolved"] == [name]
    assert current(root, name)["status"] == "resolved"
    assert january(root, 0)["resolved"] == [], "it is resolved once"
    found = january(root, 3)
    assert (found["opened"], found["reopened"]) == ([], [name])
    record = current(root, name)
    assert (record["status"], record["occurrences"], record["diff"]) == ("open", 2, "3")


def test_a_run_of_another_recon_resolves_nothing(root: Path) -> None:
    """Not looked at is not tied out."""
    name = opened(root)
    text = SPEC.replace(RECON, f"{RECON}_two").replace("sum(net_revenue)", "sum(net_revenue) - 10")
    text = text.replace("{ref: in.sales.orders}", '{ref: in.sales.orders, filter: "order_id < 3"}')
    text = text.replace(
        "{ref: mart.retail.monthly_net_revenue}",
        "{ref: mart.retail.monthly_net_revenue, filter: \"report_month = '2026-01'\"}",
    )
    (root / "reconciliations/retail/two.recon.yaml").write_text(text, encoding="utf-8")
    run = harness(root, "recon", "run", "--id", f"{RECON}_two")
    assert run.data["breaks"]["resolved"] == []
    assert current(root, name)["status"] == "open"


def test_earlier_lines_of_the_store_never_change(root: Path) -> None:
    name = opened(root)
    steps: list[Callable[[], object]] = [
        lambda: january(root, 11),
        lambda: update(root, name, "--status", "investigating"),
        lambda: update(root, name, *ACCEPT),
        lambda: january(root, 4),
        lambda: january(root, 0),
        lambda: january(root, 7),
    ]
    text = (root / STORE).read_bytes()
    for step in steps:
        step()
        now = (root / STORE).read_bytes()
        assert now.startswith(text)
        assert len(now) > len(text), "nothing was written"
        text = now
    history = harness(root, "breaks", "show", name).data["history"]
    assert history == [record for record in records(root) if record["id"] == name]
    assert [item["status"] for item in history][-3:] == ["accepted", "resolved", "open"]


# --- list and show --------------------------------------------------------------------------------


def test_list_filters_by_status_and_recon(root: Path) -> None:
    execute(Project(root), f"update {MART} set order_count = 9")  # noqa: S608
    names = january(root, 10)["opened"]
    assert len(names) == 3
    update(root, names[0], *ACCEPT)
    update(root, names[1], "--status", "explained")

    def found(*args: str) -> set[str]:
        return {item["id"] for item in listed(root, *args)}

    assert found() == found("--env", "dev") == found("--recon", RECON) == set(names)
    assert found("--status", "accepted") == {names[0]}
    assert found("--status", "explained") == {names[1]}
    assert found("--open") == set(names[1:]), "accepted is settled, explained is not"
    assert found("--recon", "rec.l2.retail.monthly_net_revenue") == set()


def test_an_unknown_break_is_a_usage_error(root: Path) -> None:
    opened(root)
    unknown = "brk-000000000000"
    assert unknown in harness(root, "breaks", "show", unknown, code=2).message
    assert unknown in update(root, unknown, "--owner", "x", code=2).message


# --- the SLA --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("severity", "hours"), [("critical", 4), ("high", 24), ("medium", 72), ("low", 168)]
)
def test_the_due_date_follows_the_severity(root: Path, severity: str, hours: int) -> None:
    (root / RECON_FILE).write_text(
        SPEC.replace("severity: critical", f"severity: {severity}"), encoding="utf-8"
    )
    opened(root)
    (item,) = listed(root)
    assert moment(item["due_at"]) - moment(item["first_seen"]) == dt.timedelta(hours=hours)
    assert item["overdue"] is False


def test_a_break_that_is_open_too_long_is_overdue(root: Path) -> None:
    name = opened(root)
    opened_long_ago(root, name)
    (item,) = listed(root)
    assert moment(item["due_at"]) == moment("2020-01-01T04:00:00Z")
    assert item["overdue"] is True


@pytest.mark.parametrize("status", ["investigating", "explained"])
def test_working_on_a_break_does_not_stop_its_clock(root: Path, status: str) -> None:
    name = opened(root)
    opened_long_ago(root, name)
    update(root, name, "--status", status)
    assert listed(root)[0]["overdue"] is True


def test_accepting_or_resolving_a_break_stops_its_clock(root: Path) -> None:
    name = opened(root)
    opened_long_ago(root, name)
    update(root, name, *ACCEPT)
    assert listed(root)[0]["overdue"] is False
    january(root, 0)
    assert listed(root)[0]["overdue"] is False


def test_a_break_that_opened_again_gets_a_new_clock(root: Path) -> None:
    """Fixed in time once, it is not late on the day it comes back."""
    name = opened(root)
    opened_long_ago(root, name, status="resolved")
    assert january(root, 10)["reopened"] == [name]
    (item,) = listed(root)
    assert item["overdue"] is False
    assert moment(item["due_at"]) > dt.datetime.now(dt.UTC)


def test_without_the_policy_there_is_no_due_date(root: Path) -> None:
    (root / POLICY).unlink()
    opened(root)
    (item,) = listed(root)
    assert (item["due_at"], item["overdue"]) == (None, False)


# --- a damaged store ------------------------------------------------------------------------------


@pytest.mark.parametrize("line", ["{not json", "[]", '{"id": "brk-1"}'])
def test_a_broken_line_is_reported_with_its_number(root: Path, line: str) -> None:
    """Skipping it could hide a critical break, so nothing goes on."""
    opened(root)
    text = (root / STORE).read_text(encoding="utf-8")
    (root / STORE).write_text(f"{text}{line}\n", encoding="utf-8")
    before = (root / STORE).read_bytes()
    number = len(text.splitlines()) + 1
    for args in (("breaks", "list"), ("recon", "run", "--id", RECON)):
        message = harness(root, *args, code=1).message
        assert STORE in message
        assert re.search(rf"\b{number}\b", message.replace(STORE, "")), message
    assert (root / STORE).read_bytes() == before
