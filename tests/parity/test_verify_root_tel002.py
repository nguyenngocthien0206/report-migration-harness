"""`harness verify TEL-002` is green at the root, with committed evidence (`telco-pack`).

Churn by month and subscription type. Its legacy procedure reads a table that a nightly ETL
procedure fills, `usp_LoadSubscriberDaily`. One shared transform replaces that procedure (Q-080,
Q-119, SPEC 24 criterion 26), so its output is compared with the legacy table row by row, and the
churn of the months without a parity case with the demo estate.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Any

import pytest
from built_support import Row, assert_no_full_number_after_landing, assert_same_rows, built_rows
from estate_support import built
from root_migrations import ROOT, TEL_002
from root_support import Fresh, RootChecks, manifest_of
from telco_answers import churn_rows, month_ends, status_months
from verify_support import TRANSFORM_BINDINGS

from estate.data_telco import subscriber_daily

EMULATION = ROOT / "tests" / "golden" / "emulation" / "TEL-002" / "emulation.sql"
PROCEDURE = "BssDB.dbo.usp_LoadSubscriberDaily"
SHARED = "tr.intermediate.telco.int_subscriber_daily"
DAILY = "in.telco.subscriber_daily"
# The legacy table starts on 1 January. The status of the evening before says who January gained.
EXTRA_DAY = dt.date(2025, 12, 31)
# Column of the shared transform -> column of the legacy table.
LEGACY = {
    "snapshot_date": "SnapshotDate",
    "subscriber_id": "SubscriberID",
    "subscription_type": "SubscriptionType",
    "is_active": "IsActive",
    "last_recharge_date": "LastRechargeDate",
    "churn_reason": "ChurnReason",
}
MONTHS = "in.telco.subscriber_months"
MONTH_COLUMNS = (
    "month_start_date",
    "subscriber_id",
    "subscription_type",
    "is_active_at_previous_end",
    "is_active_at_start",
    "is_active_at_end",
    "churn_reason",
)
CHURN = (
    "month_end_date",
    "subscription_type",
    "opening_active_subscribers",
    "churned_subscribers",
    "churn_rate",
)


class TestTel002(RootChecks):
    """V1 to V9 and V13, V8 with the base, the lost subscribers and the churn rate."""

    root = TEL_002

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_shared_transform_equals_the_legacy_table_row_by_row(
        self, fresh: Fresh, binding: str
    ) -> None:
        """Every subscriber on every day, not only the days that churn reads."""
        rows = built_rows(fresh, TEL_002, binding, DAILY, tuple(LEGACY))
        covered = [row for row in rows if row["snapshot_date"] > EXTRA_DAY]
        wanted = in_new_names(built().rows("BssDB", "SubscriberDaily"))
        assert_same_rows(covered, wanted, tuple(LEGACY))

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_shared_transform_adds_the_evening_before_the_legacy_table_and_no_other_day(
        self, fresh: Fresh, binding: str
    ) -> None:
        """The legacy load never ran for that day, so its rules are applied to it here."""
        rows = built_rows(fresh, TEL_002, binding, DAILY, tuple(LEGACY))
        first = min(row["SnapshotDate"] for row in built().rows("BssDB", "SubscriberDaily"))
        extra = [row for row in rows if row["snapshot_date"] < first]
        assert {row["snapshot_date"] for row in extra} == {EXTRA_DAY}
        wanted = in_new_names(subscriber_daily(built().tables["BssDB"], [EXTRA_DAY]))
        assert_same_rows(extra, wanted, tuple(LEGACY))

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_months_equal_the_status_of_the_legacy_rules(
        self, fresh: Fresh, binding: str
    ) -> None:
        """Three flags per subscriber and month. Churn reads two, `net_adds` the third."""
        rows = built_rows(fresh, TEL_002, binding, MONTHS, MONTH_COLUMNS)
        assert_same_rows(rows, status_months(), MONTH_COLUMNS)

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_mart_equals_the_procedure_for_every_month(
        self, fresh: Fresh, binding: str
    ) -> None:
        """February and June are the control: V9 compares them as well."""
        wanted = churn_rows()
        assert len({row["month_end_date"] for row in wanted}) == len(month_ends()) == 6
        rows = built_rows(fresh, TEL_002, binding, TEL_002.contract, CHURN)
        assert_same_rows(rows, wanted, CHURN)

    def test_no_full_phone_number_leaves_landing(self, fresh: Fresh) -> None:
        assert_no_full_number_after_landing(fresh, TEL_002)


def in_new_names(legacy: Iterable[Mapping[str, Any]]) -> list[Row]:
    """Rows of the legacy table under the column names of the shared transform."""
    return [{name: row[old] for name, old in LEGACY.items()} for row in legacy]


def shared_spec() -> Any:
    project, manifest = manifest_of(TEL_002)
    names = {
        str(project.artifacts[path].data["id"]): path
        for path in manifest.data.get("transforms") or []
    }
    assert SHARED in names, f"the manifest lists no {SHARED}"
    return project.artifacts[names[SHARED]].data


def test_the_etl_procedure_becomes_a_shared_transform() -> None:
    """SPEC 24 criterion 26: a transform that exists and that the migration builds."""
    project, manifest = manifest_of(TEL_002)
    (entry,) = [e for e in manifest.data["legacy"]["upstream"] if e["object"] == PROCEDURE]
    assert (entry["decision"], entry.get("target_ref")) == ("transform", SHARED)
    (found,) = project.named("transform", SHARED)
    assert found.data == shared_spec()


def test_the_shared_transform_has_one_row_per_subscriber_and_day() -> None:
    """Q-119, the decision of the owner: a snapshot by day, not a history."""
    spec = shared_spec()
    assert spec["output"]["contract"] == DAILY
    assert set(spec["grain"]) == {"snapshot_date", "subscriber_id"}
    assert (spec["pattern"], spec["snapshot_period"]) == ("fact_periodic_snapshot", "day")


def test_the_oracle_is_the_reviewed_emulation() -> None:
    """SPEC 6.6: the emulation that the owner reviewed in `legacy-oracle`, not another one."""
    path = ROOT / TEL_002.folder / "legacy" / "emulation.sql"
    assert path.is_file(), path
    assert path.read_bytes() == EMULATION.read_bytes()


def test_people_are_counted_without_tolerance() -> None:
    _, manifest = manifest_of(TEL_002)
    measures = manifest.data["parity"]["measures"]
    for name in ("ActiveAtStart", "ChurnedCount"):
        found = {key: measures[name].get(key) for key in ("abs_tolerance", "rel_tolerance")}
        assert found["abs_tolerance"] == 0, "written down, so that no profile adds one"
        assert not found["rel_tolerance"]
