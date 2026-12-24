"""L1: every landed row is in staging or in quarantine, and quarantine says why (SPEC 25.1).

Row conservation is `left = right + quarantined`. The harness writes no quarantine table itself; it
reads `<staging relation>__quarantine` when a transform or a person made one. Here the staging view
is replaced by hand, because a correct transform loses nothing.
"""

from __future__ import annotations

from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from recon_support import (
    L1,
    QUARANTINE,
    STAGING,
    Line,
    broken,
    copy_of,
    execute,
    failing,
    ids,
    key_of,
    loaded,
    no_breaks,
    number,
    one_recon,
    orders,
    ran,
    recon,
    recon_project,
    replace_staging,
)

WHOLE = key_of({})  # L1 has no grain: one count for the whole table
ROWS = len(orders())
LOST = "order_id between 101 and 107"
KEEP_REST = "select * from {old} where not (order_id between 101 and 107)"


def quarantine(where: str, reason: str | None) -> str:
    """Put the rows of a filter into quarantine; None leaves the reason column out."""
    code = "" if reason is None else f", {reason} as reason_code"
    # `old_staging` is gone by now, so the rows come from landing, as a transform would do it.
    return (
        f"create table {QUARANTINE} as select order_id{code} "  # noqa: S608
        f"from dev_landing_salesdb.sales_order where {where}"
    )


REASON = "'unknown_region'"
# Name -> rows kept in staging (None: the view as built), and the quarantine table.
CASES: dict[str, tuple[str | None, str | None]] = {
    "clean": (None, None),
    "lost": (KEEP_REST, None),
    "duplicated": (
        "select * from {old} union all select * from {old} where order_id between 1 and 3",
        None,
    ),
    "explained": (KEEP_REST, quarantine(LOST, REASON)),
    "partly explained": (KEEP_REST, quarantine("order_id between 101 and 105", REASON)),
    "without reason": (
        KEEP_REST,
        quarantine(LOST, "case order_id when 101 then null when 102 then '' else 'bad' end"),
    ),
    "blank reason": (
        KEEP_REST,
        quarantine(LOST, "case order_id when 101 then '  ' else 'bad' end"),
    ),
    "no reason column": (KEEP_REST, quarantine(LOST, None)),
    "quarantined and kept": (None, quarantine(LOST, REASON)),
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Results[str, tuple[Project, Done]]:
    pristine = loaded(recon_project(tmp_path_factory.mktemp("recon-l1") / "pristine"))

    def run(name: str) -> tuple[Project, Done]:
        project = copy_of(pristine, name.replace(" ", "-"))
        staging, table = CASES[name]
        if staging:
            replace_staging(project, staging)
        if table:
            execute(project, table)
        return project, recon(project, "--level", "L1")

    return parallel({name: (lambda name=name: run(name)) for name in CASES})


type Runs = Results[str, tuple[Project, Done]]


def lines(runs: Runs, name: str, code: int) -> dict[tuple[str, str], Line]:
    """The failing lines of a case."""
    data = ran(runs[name][1], code)
    assert ids(data) == [L1]
    return failing(data, L1)


def test_l1_passes_when_staging_has_every_landed_row(runs: Runs) -> None:
    assert lines(runs, "clean", 0) == {}
    assert no_breaks(ran(runs["clean"][1], 0))


def test_rows_lost_between_landing_and_staging_fail(runs: Runs) -> None:
    found = lines(runs, "lost", 1)
    assert set(found) == {(WHOLE, "row_count")}
    count = found[WHOLE, "row_count"]
    assert (count["left"], count["right"]) == (str(ROWS), str(ROWS - 7))
    assert (count["diff"], count["unexplained"]) == ("-7", "-7")
    assert set(broken(runs["lost"][0])) == {(WHOLE, "row_count")}


def test_rows_that_appear_twice_in_staging_fail(runs: Runs) -> None:
    assert lines(runs, "duplicated", 1)[WHOLE, "row_count"]["unexplained"] == "3"


def test_quarantined_rows_with_a_reason_explain_the_difference(runs: Runs) -> None:
    project, done = runs["explained"]
    assert lines(runs, "explained", 0) == {}
    assert broken(project) == {}
    assert one_recon(ran(done, 0), L1)["compared"] >= 2, "the reasons were not looked at"


def test_quarantine_explains_only_the_rows_it_has(runs: Runs) -> None:
    found = lines(runs, "partly explained", 1)
    assert set(found) == {(WHOLE, "row_count")}
    count = found[WHOLE, "row_count"]
    assert (count["diff"], count["unexplained"]) == ("-7", "-2")
    (item,) = count["bridge"]
    assert (item["name"], item["contribution"], item["rows"]) == ("quarantined", "-5", 5)


def test_a_row_in_staging_and_in_quarantine_counts_twice(runs: Runs) -> None:
    assert lines(runs, "quarantined and kept", 1)[WHOLE, "row_count"]["unexplained"] == "7"


@pytest.mark.parametrize(
    ("name", "rows"), [("without reason", 2), ("blank reason", 1), ("no reason column", 7)]
)
def test_a_quarantined_row_without_a_reason_code_fails(runs: Runs, name: str, rows: int) -> None:
    """The count itself ties out, so only the missing reason is reported."""
    found = lines(runs, name, 1)
    assert set(found) == {(WHOLE, "quarantine_without_reason")}
    assert abs(number(found[WHOLE, "quarantine_without_reason"]["diff"])) == rows


def test_the_break_of_l1_names_the_whole_table(runs: Runs) -> None:
    record: dict[str, Any] = broken(runs["without reason"][0])[WHOLE, "quarantine_without_reason"]
    assert (record["recon_id"], record["partition"], record["status"]) == (L1, {}, "open")


def test_staging_that_was_never_built_is_skipped_or_refused(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Asked for by name it is a wrong use (exit 2); among others it is listed as skipped."""
    project = recon_project(tmp_path_factory.mktemp("recon-l1-none") / "project")
    project.json("ingest", "run", "ing.salesdb.sales_order").ok()
    named = recon(project, "--id", L1)
    assert named.code == 2, named.text
    assert STAGING.partition(".")[2] in named.text
    data = ran(recon(project), 0)
    assert L1 in [item["id"] for item in data["skipped"]]
    assert L1 not in ids(data)
