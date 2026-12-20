"""`harness plan`: which binding each platform gets, and why (SPEC 10, 30, 31).

Solved when: `harness plan` reports native or fallback choices per platform from the profiles. Most
tests bring small profiles of their own, so that they prove the rules and not the facts of today.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from estate_project import Project, create

SALES = "ing.salesdb.sales_order"
SPEND = "ing.adspend_drop.ad_spend"
TOUCH = "ing.web_analytics_api.touchpoint"
FILES = {
    SALES: "ingestion/salesdb/sales_order.ingest.yaml",
    SPEND: "ingestion/adspend_drop/ad_spend.ingest.yaml",
    TOUCH: "ingestion/web_analytics_api/touchpoint.ingest.yaml",
}
LANDING = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
EVERYTHING = {"modes": ["full", "incremental", "cdc"], "deletes": ["soft", "hard"]}
NO_NATIVE = {"native": None, "fallback": "dlt"}

# Ingestion per platform. Each one shows another reason for its choice.
INGESTION: dict[str, dict[str, Any]] = {
    "duckdb": {
        "sqlserver": {"native": "sql_copy", "fallback": "dlt", **EVERYTHING},
        "files": {"native": "file_copy", "fallback": "dlt", **EVERYTHING},
        "api": {"native": "http_copy", "fallback": "dlt", **EVERYTHING},
    },
    "databricks": {
        "sqlserver": {"native": "lakeflow_connect", "fallback": "dlt", **EVERYTHING},
        "files": NO_NATIVE,
        "api": NO_NATIVE,
    },
    "fabric": {  # cannot flag soft deletes
        "sqlserver": {
            "native": "fabric_copy_job",
            "fallback": "dlt",
            "modes": ["full", "incremental"],
        },
        "files": NO_NATIVE,
        "api": NO_NATIVE,
    },
    "snowflake": {
        "sqlserver": {
            "native": "openflow",
            "fallback": "dlt",
            "maturity": "preview",
            "question": "Q-006",
            **EVERYTHING,
        },
        "files": NO_NATIVE,
        "api": NO_NATIVE,
    },
    "bigquery": {"sqlserver": NO_NATIVE, "files": NO_NATIVE, "api": NO_NATIVE},
    "clickhouse": {  # no incremental load
        "sqlserver": {
            "native": "clickpipes",
            "fallback": "dlt",
            "modes": ["full"],
            "deletes": ["soft"],
        },
        "files": NO_NATIVE,
        "api": NO_NATIVE,
    },
}
# Written by hand: binding, choice, and what would be used instead.
DLT = ("dlt", "fallback", None)
EXPECTED: dict[str, dict[str, tuple[str, str, str | None]]] = {
    SALES: {
        "duckdb": ("sql_copy", "native", "dlt"),
        "databricks": ("lakeflow_connect", "native", "dlt"),
        "fabric": DLT,
        "snowflake": ("openflow", "native", "dlt"),
        "bigquery": DLT,
        "clickhouse": DLT,
    },
    SPEND: {"duckdb": ("file_copy", "native", "dlt")}
    | dict.fromkeys(("databricks", "fabric", "snowflake", "bigquery", "clickhouse"), DLT),
    TOUCH: {"duckdb": ("http_copy", "native", "dlt")}
    | dict.fromkeys(("databricks", "fabric", "snowflake", "bigquery", "clickhouse"), DLT),
}
LAKEHOUSE = {
    "table_formats": ["native", "delta"],
    "partition_transforms": ["identity"],
    "cluster": True,
}


@pytest.fixture(scope="module")
def own(tmp_path_factory: pytest.TempPathFactory) -> Project:
    """The project with the profiles above."""
    project = create(tmp_path_factory.mktemp("plan") / "own", estate=False)
    for platform, ingestion in INGESTION.items():

        def change(
            data: Any, platform: str = platform, ingestion: dict[str, Any] = ingestion
        ) -> None:
            data["bindings"]["ingestion"] = ingestion
            data.pop("physical", None)
            if platform == "databricks":
                data["physical"] = LAKEHOUSE

        project.edit(f"platforms/{platform}/profile.yaml", change)
    return project


@pytest.fixture(scope="module")
def real(tmp_path_factory: pytest.TempPathFactory) -> Project:
    """The project with the profiles of this repository."""
    return create(tmp_path_factory.mktemp("plan") / "real", estate=False)


def plans(project: Project, spec: str, *args: str, code: int = 0) -> dict[str, dict[str, Any]]:
    """The plan per platform."""
    done = project.json("plan", spec, *args)
    assert done.code == code, done.text
    assert done.data["spec"] == spec
    assert done.data["passed"] is (code == 0)
    return {plan["platform"]: plan for plan in done.data["platforms"]}


def set_design(project: Project, design: dict[str, Any] | None) -> None:
    """Replace the physical design of the landing contract."""

    def change(data: Any) -> None:
        kept = [p for p in data["customProperties"] if p["property"] != "harness.physical"]
        new = [{"property": "harness.physical", "value": design}] if design else []
        data["customProperties"] = kept + new

    project.edit(LANDING, change)


# --- the choice -----------------------------------------------------------------------------------


@pytest.mark.parametrize("spec", list(EXPECTED))
def test_plan_reports_native_or_fallback_per_platform(own: Project, spec: str) -> None:
    shown = {
        platform: (plan["binding"], plan["choice"], plan["fallback"])
        for platform, plan in plans(own, spec).items()
    }
    assert shown == EXPECTED[spec]


def test_plan_names_what_was_asked_and_the_source(own: Project) -> None:
    data = own.json("plan", SALES).ok()
    assert (data["source_type"], data["source_system"]) == ("database", "sqlserver")
    requested = data["platforms"][0]["requested"]
    asked = {name: requested[name] for name in ("mode", "strategy", "deletes")}
    assert asked == {"mode": "incremental", "strategy": "merge", "deletes": "soft"}
    kinds = {spec: own.json("plan", spec).ok()["source_system"] for spec in (SPEND, TOUCH)}
    assert kinds == {SPEND: "files", TOUCH: "api"}


@pytest.mark.parametrize(("platform", "binding", "word"), [
    ("fabric", "fabric_copy_job", "soft"),
    ("clickhouse", "clickpipes", "incremental"),
])  # fmt: skip
def test_a_native_binding_that_cannot_do_it_says_why(
    own: Project, platform: str, binding: str, word: str
) -> None:
    (plan,) = plans(own, SALES, "--platform", platform).values()
    considered = {item["binding"]: item for item in plan["considered"]}
    assert considered[binding]["usable"] is False
    assert word in " ".join(considered[binding]["reasons"])
    assert considered["dlt"] == {"binding": "dlt", "usable": True, "reasons": []}


def test_a_native_binding_without_a_renderer_is_chosen_but_not_ready(own: Project) -> None:
    found = plans(own, SALES)
    assert found["databricks"]["ready"] is False
    assert any("lakeflow_connect" in text for text in found["databricks"]["warnings"])
    assert found["duckdb"]["ready"] is True


def test_plan_says_which_fields_nobody_checked(own: Project) -> None:
    """The profile knows modes and deletes of a native binding, and nothing about the rest."""
    found = plans(own, SALES)
    unchecked = {
        platform
        for platform, plan in found.items()
        if any(
            "load.strategy: merge" in text and "schema_evolution" in text
            for text in plan["warnings"]
        )
    }
    assert unchecked == {"databricks", "snowflake"}


def test_an_uncertain_physical_design_is_marked(real: Project) -> None:
    found = plans(real, SALES)
    marked = {
        platform
        for platform, plan in found.items()
        if any("physical design is marked" in text and "Q-006" in text for text in plan["warnings"])
    }
    assert "fabric" in marked
    assert "databricks" not in marked


def test_a_preview_names_its_open_question(own: Project) -> None:
    found = plans(own, SALES)
    assert (found["snowflake"]["maturity"], found["snowflake"]["question"]) == ("preview", "Q-006")
    assert any("Q-006" in text for text in found["snowflake"]["warnings"])
    assert (found["databricks"]["maturity"], found["databricks"]["question"]) == ("ga", None)


def test_the_order_of_harness_yaml_wins(own: Project, tmp_path: Path) -> None:
    project = own.copy(tmp_path / "order")

    def change(config: Any) -> None:
        config["bindings"]["ingestion"]["database"]["default"] = ["dlt", "sql_copy"]

    project.edit("harness.yaml", change)
    (plan,) = plans(project, SALES, "--platform", "duckdb").values()
    assert (plan["binding"], plan["fallback"]) == ("dlt", "sql_copy")


def test_plan_prints_the_choice_for_people(own: Project) -> None:
    done = own.run("plan", SALES)
    assert done.code == 0, done.text
    for platform, (binding, _, _) in EXPECTED[SALES].items():
        assert any(platform in line and binding in line for line in done.out.splitlines()), done.out


# --- the profiles of this repository --------------------------------------------------------------


@pytest.mark.parametrize("spec", list(FILES))
def test_every_enabled_platform_gets_a_binding(real: Project, spec: str) -> None:
    found = plans(real, spec)
    assert list(found) == real.read("harness.yaml")["platforms"]["enabled"]
    assert [platform for platform, plan in found.items() if plan["binding"] is None] == []
    for plan in found.values():
        assert plan["maturity"] == "ga" or plan["question"], plan["platform"]


def test_the_real_choices_that_are_certain(real: Project) -> None:
    sales = plans(real, SALES)
    databricks = sales["databricks"]
    assert (databricks["binding"], databricks["choice"]) == ("lakeflow_connect", "native")
    assert databricks["fallback"] == "dlt"
    builtin = [sales, plans(real, SPEND), plans(real, TOUCH)]
    names = [found["duckdb"]["binding"] for found in builtin]
    assert names == ["sql_copy", "file_copy", "http_copy"]


# --- what no binding can do -----------------------------------------------------------------------

UNSUPPORTED: dict[str, tuple[str, str, dict[str, Any], str]] = {
    "cdc": (SALES, "load", {"mode": "cdc"}, "load.mode"),
    "hard deletes": (SALES, "load", {"deletes": "hard"}, "load.deletes"),
    "scd2": (SALES, "load", {"strategy": "scd2"}, "scd2"),
    "xlsx": (SPEND, "source", {"format": "xlsx"}, "xlsx"),
    "archive": (SPEND, "source", {"archive_after_load": True}, "archive_after_load"),
    "sftp": (SPEND, "source", {"location": "sftp://files.example.com/drops"}, "location"),
}


@pytest.mark.parametrize("name", list(UNSUPPORTED))
def test_an_unsupported_field_without_fallback_fails(
    own: Project, tmp_path: Path, name: str
) -> None:
    spec, block, fields, word = UNSUPPORTED[name]
    project = own.copy(tmp_path / "project")
    project.edit(FILES[spec], lambda data: data[block].update(fields))
    (plan,) = plans(project, spec, "--platform", "duckdb", code=1).values()
    assert (plan["binding"], plan["choice"], plan["fallback"]) == (None, "none", None)
    assert len(plan["considered"]) == 2
    for item in plan["considered"]:
        assert item["usable"] is False
        assert word in " ".join(item["reasons"]), item
        refused = project.json("ingest", "run", spec, "--binding", item["binding"])
        assert refused.code == 2, refused.text
        assert word in refused.data["error"]["message"]
    assert not (project.root / ".local/target.duckdb").exists()


def test_change_data_capture_needs_a_native_binding(own: Project, tmp_path: Path) -> None:
    project = own.copy(tmp_path / "project")
    project.edit(FILES[SALES], lambda data: data["load"].update(mode="cdc", deletes="hard"))
    found = plans(project, SALES, code=1)
    shown = {p: (plan["binding"], plan["fallback"]) for p, plan in found.items()}
    assert shown == dict.fromkeys(("duckdb", "fabric", "bigquery", "clickhouse"), (None, None)) | {
        "databricks": ("lakeflow_connect", None),
        "snowflake": ("openflow", None),
    }
    plans(project, SALES, "--platform", "databricks")


# --- physical design (SPEC 31, D-051) -------------------------------------------------------------

MONTH = {"partition_by": [{"column": "order_date", "transform": "month"}]}


def items(plan: dict[str, Any]) -> dict[str, tuple[bool, bool]]:
    return {item["item"]: (item["supported"], item["optional"]) for item in plan["physical"]}


@pytest.mark.parametrize("platform", ["duckdb", "databricks"])
@pytest.mark.parametrize("optional", [True, False])
def test_an_unsupported_physical_item_fails_unless_optional(
    own: Project, tmp_path: Path, platform: str, optional: bool
) -> None:
    """DuckDB knows no partitions here, and Databricks only by identity."""
    project = own.copy(tmp_path / "project")
    set_design(project, MONTH | ({"optional": True} if optional else {}))
    found = plans(project, SALES, "--platform", platform, code=0 if optional else 1)
    plan = found[platform]
    assert items(plan) == {"partition_by.order_date:month": (False, optional)}
    assert plan["physical"][0]["detail"]
    assert plan["binding"] == EXPECTED[SALES][platform][0]
    if optional:
        assert any("partition_by.order_date:month" in text for text in plan["warnings"])


def test_supported_physical_items_are_listed(own: Project, tmp_path: Path) -> None:
    project = own.copy(tmp_path / "project")
    by_region = {"partition_by": [{"column": "region_code", "transform": "identity"}]}
    set_design(project, {"table_format": "delta", "cluster_by": ["order_id"], **by_region})
    (plan,) = plans(project, SALES, "--platform", "databricks").values()
    shown = items(plan)
    assert set(shown.values()) == {(True, False)}
    assert "partition_by.region_code:identity" in shown
    assert len(shown) == 3
    assert all(any(name.startswith(k) for name in shown) for k in ("table_format", "cluster_by"))


def test_one_platform_that_cannot_fails_the_whole_plan(own: Project, tmp_path: Path) -> None:
    project = own.copy(tmp_path / "project")
    set_design(project, {"cluster_by": ["order_id"]})
    found = plans(project, SALES, code=1)
    verdicts = {p: all(ok for ok, _ in items(plan).values()) for p, plan in found.items()}
    assert verdicts["databricks"] is True
    assert verdicts["duckdb"] is False


def test_no_physical_design_means_nothing_to_report(own: Project, tmp_path: Path) -> None:
    project = own.copy(tmp_path / "project")
    set_design(project, None)
    assert [plan["physical"] for plan in plans(project, SALES).values()] == [[]] * 6


# --- mistakes -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments", [["ing.salesdb.nothing"], [SALES, "--platform", "nosuch"], ["land.sales.x"]]
)
def test_wrong_usage(own: Project, arguments: list[str]) -> None:
    done = own.json("plan", *arguments)
    assert done.code == 2, done.text
    assert done.data["error"]["message"]


def test_the_profiles_of_this_file_are_valid(own: Project) -> None:
    """Otherwise a refused profile would look like a wrong choice."""
    done = own.json("lint")
    assert done.data["findings"] == [], done.text
