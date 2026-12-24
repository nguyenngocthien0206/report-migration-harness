"""`harness recon run|report`: what runs, what is refused, and what the report shows (SPEC 25.5)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from recon_support import (
    BY_HAND,
    BY_HAND_FILE,
    INPUT_CONTRACT,
    L0_SALES,
    L0_SPEND,
    L0_TOUCH,
    L1,
    L2,
    MART,
    MART_CONTRACT,
    MASK,
    RESULTS,
    column,
    copy_of,
    edit_by_hand,
    execute,
    failing,
    ids,
    loaded,
    number,
    of_partition,
    one_recon,
    orders,
    query,
    ran,
    recon,
    recon_project,
    waterfall,
    with_migration,
)

REPORTS = [f"build/recon/report.dev.{suffix}" for suffix in ("md", "html")]
MIGRATION = [L0_SALES, L1, L2]
MARKUP = "Cancelled <b>orders</b> & <script>alert(1)</script> are not revenue"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Project:
    """RET-001 loaded and built, with its migration and its wave. Nothing else is loaded."""
    return with_migration(
        loaded(recon_project(tmp_path_factory.mktemp("recon-cli") / "base")), l4=False
    )


# --- which recons run -----------------------------------------------------------------------------

SELECTED: dict[str, tuple[tuple[str, ...], list[str], list[str]]] = {
    "one": (("--id", L2), [L2], []),
    "level": (("--level", "L1"), [L1], []),
    "level with skipped": (("--level", "L0"), [L0_SALES], [L0_SPEND, L0_TOUCH]),
    "migration": (("--migration", "RET-001"), MIGRATION, []),
    "wave": (("--wave", "wave-1"), MIGRATION, []),
    "all": ((), [*MIGRATION, BY_HAND], [L0_SPEND, L0_TOUCH]),
    "all, dev by name": (("--env", "dev"), [*MIGRATION, BY_HAND], [L0_SPEND, L0_TOUCH]),
}
WRONG: dict[str, tuple[tuple[str, ...], str]] = {
    "unknown recon": (("--id", "rec.l2.retail.nothing"), "rec.l2.retail.nothing"),
    "unknown level": (("--level", "L9"), "L9"),
    "level of parity": (("--level", "L3"), "L3"),
    "unknown migration": (("--migration", "RET-999"), "RET-999"),
    "unknown wave": (("--wave", "wave-9"), "wave-9"),
    "unknown environment": (("--env", "moon"), "moon"),
    "two selections": (("--id", L2, "--level", "L2"), "--level"),
    "migration and wave": (("--migration", "RET-001", "--wave", "wave-1"), "--wave"),
    "not loaded": (("--id", L0_SPEND), "ad_spend"),
}


@pytest.fixture(scope="module")
def selections(base: Project) -> Results[str, Done]:
    def run(name: str, args: tuple[str, ...]) -> Done:
        return recon(copy_of(base, f"select-{re.sub('[^a-z]+', '-', name)}"), *args)

    jobs = {name: args for name, (args, _, _) in SELECTED.items()}
    jobs |= {name: args for name, (args, _) in WRONG.items()}
    return parallel({name: (lambda n=name, a=args: run(n, a)) for name, args in jobs.items()})


@pytest.mark.parametrize("name", SELECTED)
def test_the_options_choose_the_recons(selections: Results[str, Done], name: str) -> None:
    _, wanted, skipped = SELECTED[name]
    data = ran(selections[name], 0)
    assert ids(data) == sorted(wanted)
    assert sorted(item["id"] for item in data["skipped"]) == sorted(skipped)
    for item in data["skipped"]:
        assert "landing" in item["reason"], item  # it says which relation is not there


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_selection_is_a_usage_error(selections: Results[str, Done], name: str) -> None:
    done, word = selections[name], WRONG[name][1]
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert word in done.text


def test_the_order_of_the_output_is_stable(selections: Results[str, Done]) -> None:
    assert selections["all"].data == selections["all, dev by name"].data


# --- results and report ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def reported(base: Project) -> tuple[Project, dict[str, Any], Done]:
    """A run with one red recon, whose bridge item has markup in its description."""
    project = copy_of(base, "reported")

    def change(data: Any) -> None:
        data["description"] = MARKUP
        data["bridge"][0]["description"] = MARKUP

    project.edit(BY_HAND_FILE, change)
    execute(
        project,
        f"update {MART} set net_revenue = net_revenue + 7"  # noqa: S608
        " where report_month = '2026-03' and region = 'HN'",
    )
    data = ran(recon(project), 1)
    return project, data, project.json("recon", "report")


type Reported = tuple[Project, dict[str, Any], Done]


def plain(text: str) -> str:
    """A report without separators of thousands, so that numbers can be found in any layout."""
    return re.sub(r"(?<=\d)[,_\u00a0\u202f ](?=\d{3})", "", text)


def test_results_are_kept_per_recon(reported: Reported) -> None:
    project, data, _ = reported
    kept = {path.stem for path in (project.root / RESULTS).glob("*.json")}
    assert kept == set(ids(data))
    for name in kept:
        json.loads((project.root / RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_the_report_counts_what_failed(reported: Reported) -> None:
    project, data, done = reported
    found = done.ok()
    assert found["env"] == "dev"
    assert sorted(found["paths"]) == sorted(REPORTS)
    assert found["recons"] == len(data["recons"])
    assert found["failed"] == len([item for item in data["recons"] if not item["passed"]]) == 2
    assert all((project.root / path).is_file() for path in REPORTS)


@pytest.mark.parametrize("path", REPORTS)
def test_the_report_has_a_waterfall_row_for_every_bridge_item(
    reported: Reported, path: str
) -> None:
    """Left, each contribution, what is unexplained, right: for every partition of L2."""
    project, data, _ = reported
    text = plain((project.root / path).read_text(encoding="utf-8"))
    for name in (L2, BY_HAND):
        assert name in text
        for line in one_recon(data, name)["lines"]:
            if line["measure"] != "net_revenue":
                continue
            assert line["partition"]["report_month"] in text
            for item in line["bridge"]:
                assert item["name"] in text
                assert str(abs(int(number(item["contribution"])))) in text, (path, item)
            for side in ("left", "right"):
                assert str(int(number(line[side]))) in text, (path, side, line["partition"])
    assert text.count("cancelled_orders") >= len(one_recon(data, BY_HAND)["lines"]) - 1


def test_the_report_names_every_recon_that_ran(reported: Reported) -> None:
    project, data, _ = reported
    for path in REPORTS:
        text = (project.root / path).read_text(encoding="utf-8")
        assert [name for name in ids(data) if name not in text] == []


def test_the_html_report_escapes_what_people_wrote(reported: Reported) -> None:
    project, _, _ = reported
    html = (project.root / REPORTS[1]).read_text(encoding="utf-8")
    assert "<b>orders</b>" not in html
    assert "<script>alert(1)" not in html
    assert "&lt;b&gt;orders&lt;/b&gt; &amp;" in html, "the description is not shown"


def test_the_report_is_deterministic(reported: Reported) -> None:
    project, _, _ = reported
    before = [(project.root / path).read_bytes() for path in REPORTS]
    project.json("recon", "report").ok()
    assert [(project.root / path).read_bytes() for path in REPORTS] == before


def test_a_report_without_results_is_a_usage_error(tmp_path: Path) -> None:
    project = recon_project(tmp_path / "project", estate=False)
    done = project.json("recon", "report")
    assert done.code == 2, done.text
    assert "recon run" in done.text, "it says what to run first"


# --- classified columns ---------------------------------------------------------------------------


def classify(contract: str, name: str, level: str) -> Callable[[Project], None]:
    return lambda project: project.edit(
        contract, lambda data: column(data, name).update(classification=level)
    )


CLASSIFIED: dict[str, Callable[[Project], None]] = {
    "confidential mart": classify(MART_CONTRACT, "net_revenue", "confidential"),
    "restricted mart": classify(MART_CONTRACT, "net_revenue", "restricted"),
    # The left side alone gives the revenue away as well, and so does every bridge item.
    "confidential input": classify(INPUT_CONTRACT, "gross_amount", "confidential"),
}


def secrets(project: Project) -> set[str]:
    """Whole dongs of every number that would show a classified total: mart, left and bridge."""
    found = set()
    for month, region, value in query(
        project,
        f"select report_month, region, net_revenue from {MART}",  # noqa: S608
    ):
        found.add(str(int(value)))
        rows = of_partition(orders(), {"report_month": month, "region": region})
        left, taken = waterfall(rows, "net_revenue")
        found |= {str(int(abs(part))) for part in (left, *taken)}
    for month in {row["report_month"] for row in orders()}:
        left, taken = waterfall(of_partition(orders(), {"report_month": month}), "net_revenue")
        found |= {str(int(abs(part))) for part in (left, *taken, left + sum(taken, Fraction(0)))}
    return {text for text in found if len(text) >= 6}


@pytest.fixture(scope="module")
def masked(base: Project) -> Results[str, tuple[Project, Done, Done]]:
    def run(name: str) -> tuple[Project, Done, Done]:
        project = copy_of(base, name.replace(" ", "-"))
        CLASSIFIED[name](project)
        edit_by_hand(project, lambda data: data["bridge"].pop(1))  # a red recon shows more
        return project, recon(project, "--level", "L2"), project.json("recon", "report")

    return parallel({name: (lambda name=name: run(name)) for name in CLASSIFIED})


@pytest.mark.parametrize("name", CLASSIFIED)
def test_values_of_classified_columns_show_as_a_mask(
    masked: Results[str, tuple[Project, Done, Done]], name: str
) -> None:
    project, done, report = masked[name]
    data = ran(done, 1)
    report.ok()
    assert failing(data, BY_HAND), "a masked recon still finds the difference"
    shown = [
        line
        for item in data["recons"]
        for line in item["lines"]
        if line["measure"] == "net_revenue"
    ]
    assert shown
    # The left side of the hand-written recon reads `gross_amount`, the right side the mart.
    side = "left" if name == "confidential input" else "right"
    assert {line[side] for line in shown} == {MASK}
    values = secrets(project)
    texts = {"output": done.out} | {
        path: (project.root / path).read_text(encoding="utf-8") for path in REPORTS
    }
    texts |= {p.name: p.read_text("utf-8") for p in (project.root / RESULTS).glob("*.json")}
    for where, text in texts.items():
        assert [value for value in values if value in plain(text)] == [], where


@pytest.mark.parametrize("name", CLASSIFIED)
def test_measures_of_other_columns_stay_readable(
    masked: Results[str, tuple[Project, Done, Done]], name: str
) -> None:
    lines = one_recon(ran(masked[name][1], 1), L2)["lines"]
    counts = [line for line in lines if line["measure"] == "order_count"]
    assert counts
    assert all(line["left"] != MASK and line["right"] != MASK for line in counts)
