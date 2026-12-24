"""`harness refdata impact` and `request`: what a change of reference data moves (SPEC 33.2).

Solved when: "A channel-mapping change produces an impact report" (SPEC 24 criterion 20). The test
project is `tests/fixtures/refdata/tel003` on the recharges of the demo estate. KIOSK9 has no
channel on the base, so it is OTHER; the branch maps it from 20 February on. Every number of the
report is computed again here in Python, from the estate and the two versions of the CSV.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import duckdb
import jsonschema
import pytest
from estate_project import Done, Project, Results, parallel
from estate_support import ROOT
from refdata_support import (
    BUILDS,
    CHANNEL_MAP,
    CHANNELS,
    DAILY,
    DIRECTORY,
    FIGURES,
    GRAIN,
    HEADER,
    LANDING_TABLE,
    MAP_CONTRACT,
    MAP_CSV,
    MAP_RECORD,
    MAP_SPEC,
    MEASURES,
    METRIC,
    MONTHLY,
    REPORT,
    TARGET,
    base_map,
    land_recharges,
    marts,
    target_state,
    tel003,
    total,
    write_map,
)

from git_repo import GitRepo

BASE = base_map()
MAPPED = f"{BASE}KIOSK9,KIOSK,2026-02-20,\n"
# APP gets another channel in May, and CARD loses its row, so its days go to OTHER.
SPLIT = (
    HEADER
    + "APP,MOBILE_APP,2025-10-01,2026-04-30\n"
    + "APP,SUPER_APP,2026-05-01,\n"
    + "BANK,BANKING,2025-10-01,\n"
    + "USSD,USSD,2025-10-01,\n"
)
# No recharge has this code. Only the mart that lists the channels changes.
UNUSED = f"{BASE}ATM,ATM_CASH,2025-10-01,\n"
SECOND_CODE = f"{BASE}KIOSK9,MOBILE_APP,2026-02-20,\n"
OVERLAP = f"{BASE}APP,SUPER_APP,2026-05-01,\n"

# A table that nothing reads.
NOTES = "ref.telco.channel_note"
NOTES_STEM = "reference_data/telco/channel_note"
NOTES_CSV = "source_code,channel,valid_from,valid_to\nAPP,first,2025-10-01,\n"

SENTINELS = {"dev_ref.recharge_channel_map", "dev_marts.mart_recharge_daily"}
BUILD = f"build/refdata/{CHANNEL_MAP}"
SCHEMA = ROOT / "src" / "harness" / "core" / "schemas" / "refdata_approval.schema.json"
AGENT = {"HARNESS_AGENT": "1"}


@dataclass(frozen=True, slots=True)
class Ran:
    """A command, and the target of the project before and after it."""

    project: Project
    done: Done
    before: dict[str, list[str]]
    after: dict[str, list[str]]
    more: dict[str, Done] = field(default_factory=dict)

    @property
    def data(self) -> dict[str, Any]:
        """The JSON of an impact that was computed."""
        return self.done.ok()

    def mart(self, contract: str) -> dict[str, Any]:
        """The entry of a mart."""
        (found,) = [item for item in self.data["marts"] if item["contract"] == contract]
        return dict(found)


type Change = Callable[[GitRepo, Project], None]


def mapped(text: str) -> Change:
    """A branch that changes only the CSV, and commits it."""

    def change(repo: GitRepo, project: Project) -> None:
        write_map(project, text)
        repo.commit()

    return change


def _main_moved_on(repo: GitRepo, project: Project) -> None:
    """The base branch gets another map after the branch left it. The merge base decides."""
    repo.git("checkout", "-q", "main")
    write_map(project, BASE.replace("USSD,USSD", "USSD,SHORT_CODE"))
    repo.commit()
    repo.git("checkout", "-q", "work")
    mapped(MAPPED)(repo, project)


def _sql_too(repo: GitRepo, project: Project) -> None:
    """The branch also changes what the mart computes: every amount doubles."""
    path = "transforms/mart/telco/mart_recharge_daily.sql"
    repo.edit(path, "sum(r.amount_vnd) as", "sum(r.amount_vnd) * 2 as")
    mapped(MAPPED)(repo, project)


def _split(repo: GitRepo, project: Project) -> None:
    """Not committed: the working tree is what a person asks about."""
    write_map(project, SPLIT)


def _without_channel(repo: GitRepo, project: Project) -> None:
    lines = [line.split(",") for line in BASE.splitlines()]
    write_map(project, "".join(f"{a},{c},{d}\n" for a, _, c, d in lines))
    text = (project.root / MAP_CONTRACT).read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in text if "{name: channel," not in line]
    assert len(kept) == len(text) - 1
    repo.write(MAP_CONTRACT, "".join(kept))
    repo.commit()


def _renamed(repo: GitRepo, project: Project) -> None:
    """The column `channel` gets another name, in the data and in all SQL that reads it."""
    write_map(project, MAPPED.replace("source_code,channel,", "source_code,channel_name,"))
    repo.edit(MAP_CONTRACT, "{name: channel,", "{name: channel_name,")
    for path in ("mart/telco/mart_recharge_daily", "intermediate/telco/int_recharge_channels"):
        file = project.root / f"transforms/{path}.sql"
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace("m.channel,", "m.channel_name,"), encoding="utf-8")
    directory = "transforms/mart/telco/mart_channel_directory.sql"
    repo.edit(directory, "    channel,", "    channel_name as channel,")
    repo.commit()


def _notes(repo: GitRepo, project: Project) -> None:
    """The unread table changes, in a project that was never loaded."""
    shutil.rmtree(project.root / ".local")
    repo.edit(f"{NOTES_STEM}.csv", "first", "second")
    repo.commit()


def _trunk(repo: GitRepo, project: Project) -> None:
    _notes(repo, project)
    repo.git("branch", "-m", "main", "trunk")


def _no_table(repo: GitRepo, project: Project) -> None:
    mapped(MAPPED)(repo, project)
    with duckdb.connect(str(project.root / TARGET)) as connection:
        connection.execute(f"drop table {LANDING_TABLE}")


def _no_target(repo: GitRepo, project: Project) -> None:
    mapped(MAPPED)(repo, project)
    (project.root / TARGET).unlink()


def _nothing(repo: GitRepo, project: Project) -> None:
    pass


CASES: dict[str, tuple[Change, tuple[str, ...], dict[str, str]]] = {
    "mapped": (_main_moved_on, (CHANNEL_MAP,), {}),
    "sql too": (_sql_too, (CHANNEL_MAP,), {}),
    "split": (_split, (CHANNEL_MAP,), {}),
    "unused code": (mapped(UNUSED), (CHANNEL_MAP,), {}),
    "second code": (mapped(SECOND_CODE), (CHANNEL_MAP,), {}),
    "no channel": (_without_channel, (CHANNEL_MAP,), {}),
    "renamed": (_renamed, (CHANNEL_MAP,), {}),
    "overlap": (mapped(OVERLAP), (CHANNEL_MAP,), {}),
    "unread": (_notes, (NOTES,), {}),
    "trunk": (_trunk, (NOTES,), {"HARNESS_BASE_REF": "trunk"}),
    "trunk by option": (_trunk, (NOTES, "--base", "trunk"), {}),
    "no main": (_trunk, (NOTES,), {}),
    "no table": (_no_table, (CHANNEL_MAP,), {}),
    "no target": (_no_target, (CHANNEL_MAP,), {}),
    "unknown id": (_nothing, ("ref.telco.no_such_table",), {}),
    "unknown base": (_nothing, (NOTES, "--base", "no-such-branch"), {}),
}


# What somebody could change in a draft before a person approves it.
EDITED = (
    ("flag", "control_figures_moved: true", "control_figures_moved: false"),
    ("rows", "rows_added: 1\n", "rows_added: 0\n"),
)


# --- the runs -----------------------------------------------------------------------------------


def add_notes(project: Project) -> None:
    """A table with the columns of the channel map, under another name, that nothing reads."""
    for path in (MAP_SPEC, MAP_CONTRACT):
        text = (project.root / path).read_text(encoding="utf-8")
        target = path.replace("recharge_channel_map", "channel_note")
        (project.root / target).write_text(
            text.replace("recharge_channel_map", "channel_note"), encoding="utf-8"
        )
    (project.root / f"{NOTES_STEM}.csv").write_text(NOTES_CSV, encoding="utf-8")


def add_sentinels(project: Project) -> None:
    """Tables of `dev` that no build wrote: an impact that writes there would replace them."""
    with duckdb.connect(str(project.root / TARGET)) as connection:
        for name in sorted(SENTINELS):
            connection.execute(f"create schema {name.partition('.')[0]}")
            connection.execute(f"create table {name} as select 'not written' as sentinel")


def repository(project: Project) -> GitRepo:
    """Make a project a repository: everything on `main`, work on `work`."""
    repo = GitRepo(project.root)
    repo.write(".gitignore", ".harness/\n.local/\nbuild/\n")
    repo.git("init", "-q", "-b", "main", "--template=")
    repo.git("config", "user.email", "someone@example.com")  # who asks for the approval
    repo.commit()
    repo.git("checkout", "-q", "-b", "work")
    return repo


def without_map(project: Project) -> None:
    """The base of a branch that adds the channel map: nothing of it, and nothing that reads it."""
    for name in (MAP_SPEC, MAP_CSV, MAP_CONTRACT):
        (project.root / name).unlink()
    for path in sorted((project.root / "transforms").glob("*/telco/*")):
        if "stg_" not in path.name:
            path.unlink()


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, Ran]]:
    folder = tmp_path_factory.mktemp("refdata-impact")
    pristine = tel003(folder / "pristine")
    add_notes(pristine)
    land_recharges(pristine)
    add_sentinels(pristine)
    started = pristine.copy(folder / "without-map")
    repository(pristine)
    without_map(started)
    repository(started)
    refdata = ("refdata", "impact")

    def impact(name: str) -> Ran:
        change, args, env = CASES[name]
        project = pristine.copy(folder / name.replace(" ", "-"))
        change(GitRepo(project.root), project)
        before = target_state(project)
        done = project.json(*refdata, *args, env=env)
        return Ran(project, done, before, target_state(project))

    def new() -> Ran:
        project = started.copy(folder / "new")
        repo = GitRepo(project.root)
        for path in (MAP_SPEC, MAP_CSV, MAP_CONTRACT):
            shutil.copy(pristine.root / path, project.root / path)
        shutil.copytree(
            pristine.root / "transforms", project.root / "transforms", dirs_exist_ok=True
        )
        repo.commit()
        before = target_state(project)
        done = project.json(*refdata, CHANNEL_MAP)
        request = project.json("refdata", "request", CHANNEL_MAP, env=AGENT)
        return Ran(project, done, before, target_state(project), {"request": request})

    def request() -> Ran:
        project = pristine.copy(folder / "request")
        mapped(MAPPED)(GitRepo(project.root), project)
        before = target_state(project)
        done = project.json("refdata", "request", CHANNEL_MAP, env=AGENT)
        return Ran(project, done, before, target_state(project))

    def decided() -> Ran:
        """What a person can do with a draft: the honest one, and two that somebody edited."""
        project = pristine.copy(folder / "decided")
        mapped(MAPPED)(GitRepo(project.root), project)
        done = project.json("refdata", "request", CHANNEL_MAP, env=AGENT)
        path = project.root / MAP_RECORD
        principals = project.read("governance/principals.yaml")["principals"]

        def approve(role: str) -> Done:
            person = ("--decision", "approve", "--by", principals[0]["email"])
            return project.json("refdata", "approve", CHANNEL_MAP, "--role", role, *person)

        draft_text = path.read_text(encoding="utf-8")
        more = {}
        for name, old, new in EDITED:
            assert old in draft_text
            path.write_text(draft_text.replace(old, new, 1), encoding="utf-8")
            more[name] = approve("data_steward")
        path.write_text(draft_text, encoding="utf-8")
        for role in ("data_steward", "data_owner"):
            more[role] = approve(role)
        return Ran(project, done, {}, target_state(project), more)

    jobs: dict[str, Callable[[], Ran]] = {
        name: (lambda name=name: impact(name))  # type: ignore[misc]
        for name in CASES
    }
    yield parallel(jobs | {"new": new, "request": request, "decided": decided}, workers=10)
    shutil.rmtree(folder, ignore_errors=True)


# --- the expected numbers -----------------------------------------------------------------------


def number(shown: Any) -> Decimal:
    """A number of the report. A group that is not there on one side has none."""
    return Decimal(0) if shown is None else Decimal(str(shown))


def grouped(contract: str, text: str, column: str) -> dict[str, tuple[Decimal, ...]]:
    """Rows and sums of every measure by the value of one grain column."""
    place = GRAIN[contract].index(column)
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for key, row in marts(text)[contract].items():
        groups[key[place]].append(row)
    return {
        value: (Decimal(len(rows)), *(total(map(dict, rows), m) for m in MEASURES[contract]))
        for value, rows in groups.items()
    }


def text_columns(contract: str) -> list[str]:
    """The grain columns of a mart that hold text."""
    return [name for name in GRAIN[contract] if name != "recharge_date"]


def expected_groups(contract: str, old: str, new: str) -> dict[tuple[str, str], Any]:
    """Before and after of every group whose numbers differ, by column and value."""
    nothing = (Decimal(0),) * (1 + len(MEASURES[contract]))
    found = {}
    for column in text_columns(contract):
        before, after = grouped(contract, old, column), grouped(contract, new, column)
        for value in before.keys() | after.keys():
            pair = before.get(value, nothing), after.get(value, nothing)
            if pair[0] != pair[1]:
                found[column, value] = pair
    return found


def shown_groups(entry: dict[str, Any]) -> dict[tuple[str, str], Any]:
    """The groups of a report in the shape of `expected_groups`."""
    found = {}
    for group in entry["groups"]:
        names = [item["column"] for item in group["measures"]]
        assert names == list(MEASURES[entry["contract"]])
        pair = tuple(
            (
                number(group[f"rows_{side}"]),
                *(number(item[side]) for item in group["measures"]),
            )
            for side in ("before", "after")
        )
        key = (group["column"], group["value"])
        assert key not in found, f"{key} is there twice"
        found[key] = pair
    return found


def check_mart(entry: dict[str, Any], old: str, new: str) -> None:
    """Every number of a mart equals what Python computes from the two maps."""
    contract = entry["contract"]
    before, after = marts(old)[contract], marts(new)[contract]
    both = before.keys() & after.keys()
    assert entry["transform"] == BUILDS[contract]
    assert {name: entry[name] for name in entry if name.startswith("rows_")} == {
        "rows_before": len(before),
        "rows_after": len(after),
        "rows_added": len(after.keys() - before.keys()),
        "rows_removed": len(before.keys() - after.keys()),
        "rows_changed": sum(1 for key in both if before[key] != after[key]),
    }
    assert [item["column"] for item in entry["measures"]] == list(MEASURES[contract])
    for item in entry["measures"]:
        shown = number(item["before"]), number(item["after"])
        assert shown == (
            total(before.values(), item["column"]),
            total(after.values(), item["column"]),
        )
        if item["column"] == "amount_vnd":
            assert isinstance(item["before"], str) and isinstance(item["after"], str)
    assert shown_groups(entry) == expected_groups(contract, old, new)


def refused(ran: Ran, code: int, *words: str) -> str:
    """The command stopped with this exit code and one JSON document, and left the target alone."""
    assert ran.done.code == code, f"exit {ran.done.code}, not {code}: {ran.done.text}"
    json.loads(ran.done.out)
    assert "Traceback" not in ran.done.text
    for word in words:
        assert word.lower() in ran.done.text.lower(), f"{word!r} is not in {ran.done.text}"
    assert ran.after == ran.before
    return ran.done.text


# --- the change of the channel map ---------------------------------------------------------------


@pytest.mark.parametrize("contract", [DAILY, MONTHLY, DIRECTORY])
def test_a_channel_mapping_change_produces_an_impact_report(
    runs: Results[str, Ran], contract: str
) -> None:
    """The mart that reads the map, the one behind an intermediate transform, and one of codes.

    `main` changed the map too, after the branch left it: that is not the before of this branch.
    """
    check_mart(runs["mapped"].mart(contract), BASE, MAPPED)


def test_the_total_stays_while_other_falls_and_the_new_channel_rises(
    runs: Results[str, Ran],
) -> None:
    entry = runs["mapped"].mart(DAILY)
    amount = next(item for item in entry["measures"] if item["column"] == "amount_vnd")
    assert number(amount["before"]) == number(amount["after"]) > 0
    groups = shown_groups(entry)
    assert {value for _, value in groups} == {"KIOSK", "OTHER"}
    (_, other_before, _), (_, other_after, _) = groups["channel", "OTHER"]
    (_, new_before, _), (_, new_after, _) = groups["channel", "KIOSK"]
    assert new_before == 0
    assert new_after == other_before - other_after > 0
    assert other_after > 0  # KIOSK9 before 20 February, and GW-TEST


def test_the_report_names_everything_that_uses_the_table(runs: Results[str, Ran]) -> None:
    data = runs["mapped"].data
    assert (data["refdata"], data["new"], data["passed"]) == (CHANNEL_MAP, False, True)
    consumers = data["consumers"]
    assert set(consumers["transforms"]) >= {CHANNELS, *BUILDS.values()}
    assert not [name for name in consumers["transforms"] if "monthly_net_revenue" in name]
    assert sorted(consumers["marts"]) == sorted([DAILY, MONTHLY, DIRECTORY])
    assert sorted(item["contract"] for item in data["marts"]) == sorted(consumers["marts"])
    assert [name.partition("@")[0] for name in consumers["metrics"]] == [METRIC]
    assert consumers["reports"] == [REPORT]
    assert consumers["control_figures"] == [FIGURES]


def test_a_range_that_ends_and_a_code_that_leaves(runs: Results[str, Ran]) -> None:
    """Both ends of a range count, rows go as well as come, and nothing has to be committed."""
    ran = runs["split"]
    for contract in (DAILY, MONTHLY, DIRECTORY):
        check_mart(ran.mart(contract), BASE, SPLIT)
    assert ran.mart(DAILY)["rows_removed"] > 0


def test_a_sql_change_of_the_branch_is_not_in_the_difference(runs: Results[str, Ran]) -> None:
    """Both builds use the same SQL, so doubled amounts are doubled on both sides."""
    entry, alone = runs["sql too"].mart(DAILY), runs["mapped"].mart(DAILY)
    rows = [f"rows_{name}" for name in ("before", "after", "added", "removed", "changed")]
    assert [entry[name] for name in rows] == [alone[name] for name in rows]
    amount = entry["measures"][0]
    assert number(amount["before"]) == number(amount["after"])
    times = number(amount["before"]) / number(alone["measures"][0]["before"])
    assert times in (1, 2)
    groups = shown_groups(alone)
    assert shown_groups(entry) == {
        key: tuple((rows, amount * times, count) for rows, amount, count in pair)
        for key, pair in groups.items()
    }
    check_mart(runs["sql too"].mart(MONTHLY), BASE, MAPPED)


def test_old_data_that_no_longer_fits_is_built_with_the_project_of_the_base(
    runs: Results[str, Ran],
) -> None:
    """The old CSV has no `channel_name`. The report still has a before, and says where from."""
    data = runs["renamed"].data
    for contract in (DAILY, MONTHLY, DIRECTORY):
        check_mart(runs["renamed"].mart(contract), BASE, MAPPED)
    assert any("whole project of the base" in note for note in data["notes"])
    assert not runs["mapped"].data["notes"]


def test_control_figures_moved_only_when_a_mart_behind_one_changed(
    runs: Results[str, Ran],
) -> None:
    """The new code never occurs: only the list of channels changes, and no figure stands on it."""
    assert runs["mapped"].data["control_figures_moved"] is True
    ran = runs["unused code"]
    for contract in (DAILY, MONTHLY, DIRECTORY):
        check_mart(ran.mart(contract), BASE, UNUSED)
    assert ran.mart(DIRECTORY)["rows_added"] == 1
    assert ran.data["control_figures_moved"] is False
    assert ran.data["consumers"]["control_figures"] == [FIGURES]


def test_a_new_table_has_no_before(runs: Results[str, Ran]) -> None:
    ran = runs["new"]
    assert (ran.data["new"], ran.data["passed"]) == (True, True)
    assert ran.data["control_figures_moved"] is True  # every row behind the figure is new
    for contract in (DAILY, MONTHLY, DIRECTORY):
        entry, after = ran.mart(contract), marts(BASE)[contract]
        assert (entry["rows_before"], entry["rows_after"]) == (None, len(after))
        assert (entry["rows_added"], entry["groups"]) == (len(after), [])
        assert [item["column"] for item in entry["measures"]] == list(MEASURES[contract])
        for item in entry["measures"]:
            assert item["before"] is None
            assert number(item["after"]) == total(after.values(), item["column"])


def test_a_table_that_nobody_reads_moves_nothing(runs: Results[str, Ran]) -> None:
    """No landing table is needed, because nothing is built."""
    data = runs["unread"].data
    assert (data["refdata"], data["new"], data["passed"]) == (NOTES, False, True)
    assert (data["marts"], data["control_figures_moved"]) == ([], False)
    kinds = ("transforms", "marts", "metrics", "reports", "control_figures")
    assert {name: data["consumers"][name] for name in kinds} == {name: [] for name in kinds}


# --- the files, and what must stay as it was ----------------------------------------------------


def test_the_report_is_written_for_people_and_for_tools(runs: Results[str, Ran]) -> None:
    ran = runs["mapped"]
    folder = ran.project.root / BUILD
    written = json.loads((folder / "impact.json").read_text(encoding="utf-8"))
    for name in ("refdata", "new", "control_figures_moved", "consumers", "marts"):
        assert written[name] == ran.data[name], name
    assert str(ran.data["report"]).endswith(f"{BUILD}/impact.md")
    text = (folder / "impact.md").read_text(encoding="utf-8")
    for word in (CHANNEL_MAP, DAILY, MONTHLY, DIRECTORY, "OTHER", "KIOSK", FIGURES):
        assert word in text, f"{word} is not in impact.md"
    digits = re.sub(r"(?<=\d)[,._ \u00a0\u202f](?=\d{3})", "", text)
    groups = shown_groups(ran.mart(DAILY))
    for side in groups["channel", "OTHER"]:
        assert str(int(side[1])) in digits, "the amount of OTHER is not in impact.md"


@pytest.mark.parametrize("name", ["mapped", "split", "new", "request", "unread"])
def test_an_impact_leaves_dev_and_no_sandbox_behind(runs: Results[str, Ran], name: str) -> None:
    ran = runs[name]
    ran.done.ok()
    assert ran.after == ran.before
    assert not [schema for schema in ran.after if schema.startswith("sbx_")]
    if name != "unread":
        assert set(ran.after) >= SENTINELS


# --- refused ------------------------------------------------------------------------------------


def test_new_data_that_breaks_the_grain_of_a_mart_is_refused(runs: Results[str, Ran]) -> None:
    """The map itself is right: two codes may share a channel. The mart does not allow it."""
    refused(runs["second code"], 1, "channel_directory")


def test_a_consumer_that_no_longer_builds_is_refused(runs: Results[str, Ran]) -> None:
    refused(runs["no channel"], 1, "channel")


def test_invalid_data_is_refused(runs: Results[str, Ran]) -> None:
    refused(runs["overlap"], 1, "recharge_channel_map")


@pytest.mark.parametrize("name", ["no table", "no target"])
def test_a_missing_landing_table_is_named_with_the_command_to_run(
    runs: Results[str, Ran], name: str
) -> None:
    text = refused(runs[name], 2, "landing_bssdb.recharge")
    assert re.search(r"harness (ingest|demo) \w+", text), text


def test_an_unknown_table_is_a_usage_error(runs: Results[str, Ran]) -> None:
    refused(runs["unknown id"], 2, "ref.telco.no_such_table")


def test_no_base_commit_is_a_usage_error(runs: Results[str, Ran]) -> None:
    refused(runs["unknown base"], 2, "no-such-branch")
    refused(runs["no main"], 2, "main")


@pytest.mark.parametrize("name", ["trunk", "trunk by option"])
def test_the_base_comes_from_the_option_or_the_environment(
    runs: Results[str, Ran], name: str
) -> None:
    data = runs[name].data
    assert (data["refdata"], data["new"]) == (NOTES, False)


# --- the draft record ---------------------------------------------------------------------------


def draft(ran: Ran, done: Done) -> dict[str, Any]:
    """The record that `request` wrote. It follows its schema and nobody approved it."""
    done.ok()
    found: dict[str, Any] = ran.project.read(MAP_RECORD)
    jsonschema.validate(found, json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert (found["refdata"], found["governance_profile"]) == (CHANNEL_MAP, "solo")
    assert (found["approvals"], found["status"]) == ([], "pending")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", found["requested_at"])
    return found


def test_an_agent_may_request_an_approval_with_the_impact(runs: Results[str, Ran]) -> None:
    """The record holds the numbers of the impact: a reviewer approves them, not only a hash."""
    ran = runs["request"]
    found = draft(ran, ran.done)
    assert re.fullmatch(r"[0-9a-f]{64}", found["change"]["from"])
    assert re.fullmatch(r"[0-9a-f]{64}", found["change"]["to"])
    assert found["change"]["from"] != found["change"]["to"]
    assert found["impact"]["control_figures_moved"] is True
    entries = {item["contract"]: item for item in found["impact"]["marts"]}
    assert set(entries) == {DAILY, MONTHLY, DIRECTORY}
    for contract, entry in entries.items():
        reported = runs["mapped"].mart(contract)
        rows = [f"rows_{name}" for name in ("before", "after", "added", "removed", "changed")]
        assert [entry[name] for name in rows] == [reported[name] for name in rows]
        for shown, wanted in zip(entry["measures"], reported["measures"], strict=True):
            assert shown["column"] == wanted["column"]
            for side in ("before", "after"):
                assert number(shown[side]) == number(wanted[side])


def test_the_record_of_a_new_table_has_no_before(runs: Results[str, Ran]) -> None:
    ran = runs["new"]
    found = draft(ran, ran.more["request"])
    assert found["change"]["from"] is None
    for entry in found["impact"]["marts"]:
        assert entry["rows_before"] is None
        assert {item["before"] for item in entry["measures"]} <= {None}


def test_a_draft_that_somebody_edited_is_not_approved(runs: Results[str, Ran]) -> None:
    """The steward alone cannot approve a change that moved a control figure."""
    more = runs["decided"].more
    assert more["flag"].code == more["rows"].code == 1
    assert "control figure" in more["flag"].out + more["flag"].err
    assert "other numbers" in more["rows"].out + more["rows"].err


def test_the_data_owner_approves_moved_control_figures_too(runs: Results[str, Ran]) -> None:
    ran = runs["decided"]
    ran.done.ok()
    assert [ran.more[role].code for role in ("data_steward", "data_owner")] == [0, 0]
    assert ran.more["data_steward"].ok()["status"] == "pending"
    found = ran.project.read(MAP_RECORD)
    assert found["status"] == "approved"
    assert [item["role"] for item in found["approvals"]] == ["data_steward", "data_owner"]


# --- the cases tell a right report from a wrong one ---------------------------------------------


def test_the_estate_shows_every_mistake_at_the_edges_of_a_range() -> None:
    """Otherwise a wrong report would pass: there are recharges on the first and the last day."""
    for contract in (DAILY, MONTHLY, DIRECTORY):
        for text in (MAPPED, SPLIT):
            assert marts(text)[contract] != marts(BASE)[contract], contract
    late = MAPPED.replace("2026-02-20", "2026-02-21")  # `<` instead of `<=` on the first day
    early = SPLIT.replace("2026-04-30", "2026-04-29")  # `<` instead of `<=` on the last day
    for contract in (DAILY, MONTHLY):
        assert marts(late)[contract] != marts(MAPPED)[contract]
        assert marts(early)[contract] != marts(SPLIT)[contract]
