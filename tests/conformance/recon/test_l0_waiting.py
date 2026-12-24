"""Green with a warning: rows that wait for the next load, and hops without any row (SPEC 25.1).

L0 and L1 stay green in these cases, because nothing is lost. The run must still say so, or a load
that stopped weeks ago looks like one that works.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from recon_support import (
    L0_SALES,
    L1,
    L2,
    LANDING,
    STAGING,
    copy_of,
    execute,
    loaded,
    no_breaks,
    one_recon,
    query,
    ran,
    recon,
    recon_project,
    store_records,
)

WAITING = re.compile(r"(\d+) rows of the source wait for the next load")


def waiting(project: Project) -> int:
    """Orders of the source that changed after the last one in landing."""
    ((last,),) = query(project, f"select max(modified_at) from {LANDING}")  # noqa: S608
    ((found,),) = project.sql(
        f"select count(*) from dbo.SalesOrder where ModifiedAt > timestamp '{last}'"  # noqa: S608
    )
    return int(found)


def new_rows(project: Project) -> None:
    project.mutate()


def cut_off(project: Project) -> None:
    """The load stopped early and kept its position: the newest orders are not in landing."""
    execute(
        project,
        f"delete from {LANDING} where modified_at >= (select min(modified_at) from"  # noqa: S608
        f" (select modified_at from {LANDING} order by modified_at desc limit 25))",
    )


def empty(project: Project) -> None:
    """A source without orders, loaded and built."""
    project.sql("delete from dbo.SalesOrder")
    execute(project, f"delete from {LANDING}")  # noqa: S608


CASES: dict[str, tuple[Callable[[Project], None], tuple[str, ...]]] = {
    "as loaded": (lambda project: None, ("--id", L0_SALES)),
    "new rows": (new_rows, ("--id", L0_SALES)),
    "cut off": (cut_off, ("--id", L0_SALES)),
    "empty, L0": (empty, ("--id", L0_SALES)),
    "empty, L1": (empty, ("--id", L1)),
    "landing gone": (
        lambda project: execute(project, f"delete from {LANDING}"),  # noqa: S608
        ("--id", L0_SALES),
    ),
}

type Outcome = tuple[Project, Done]


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> Results[str, Outcome]:
    pristine = loaded(recon_project(tmp_path_factory.mktemp("recon-waiting") / "pristine"))

    def run(name: str) -> Outcome:
        change, args = CASES[name]
        project = copy_of(pristine, re.sub("[^a-z0-9]+", "-", name.lower()))
        change(project)
        return project, recon(project, *args)

    return parallel({name: (lambda name=name: run(name)) for name in CASES})


type Outcomes = Results[str, Outcome]


def counts(result: dict[str, Any]) -> list[int]:
    """The numbers of the warnings about waiting rows."""
    return [int(found[1]) for text in result["warnings"] if (found := WAITING.search(text))]


def test_a_complete_load_has_no_warning(outcomes: Outcomes) -> None:
    _, done = outcomes["as loaded"]
    assert one_recon(ran(done, 0), L0_SALES)["warnings"] == []


@pytest.mark.parametrize("name", ["new rows", "cut off"])
def test_rows_that_no_load_brought_yet_are_counted(outcomes: Outcomes, name: str) -> None:
    project, done = outcomes[name]
    data = ran(done, 0)
    wanted = waiting(project)
    assert wanted >= 20, "the case proves nothing"
    assert counts(one_recon(data, L0_SALES)) == [wanted]
    assert no_breaks(data)


@pytest.mark.parametrize(("name", "recon_id"), [("empty, L0", L0_SALES), ("empty, L1", L1)])
def test_a_hop_without_rows_is_green_with_a_warning(
    outcomes: Outcomes, name: str, recon_id: str
) -> None:
    """An empty source is no error of the load. L2 on the same data is red (`test_recon_model`)."""
    project, done = outcomes[name]
    assert done.code == 0, done.text
    result = one_recon(done.data, recon_id)
    assert result["passed"]
    assert result["warnings"], "nothing was compared, and nobody is told"
    assert counts(result) == []
    assert store_records(project) == []


def test_an_empty_landing_is_not_green_without_a_word(outcomes: Outcomes) -> None:
    """Every order is missing. Whether they wait or are lost, the run may not be silent."""
    project, done = outcomes["landing gone"]
    ((total,),) = project.sql("select count(*) from dbo.SalesOrder")
    result = one_recon(done.data, L0_SALES)
    assert not result["passed"] or counts(result) == [total]


def test_the_chain_stays_readable_after_the_empty_load(outcomes: Outcomes) -> None:
    """Staging is a view on landing here, so an empty landing gives an empty staging."""
    project, _ = outcomes["empty, L1"]
    assert query(project, f"select count(*) from {STAGING}") == [(0,)]  # noqa: S608
    done = recon(project, "--id", L2)
    assert done.code == 1, "the mart still has its months"
