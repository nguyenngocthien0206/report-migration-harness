"""The control figures of the telco migrations are the numbers of the demo estate (SPEC 25.3).

Solved when (`telco-pack`): "TEL-001, TEL-002 and TEL-003 with ... control figures". A figure is an
oracle: it comes from the business and never from a mart. Here the business is synthetic, so its
numbers are computed a second time in Python from the source rows (`telco_answers.py`). A wrong
figure would make a right mart fail L4, or the owner sign a wrong number.

March and April have no parity case of their own month (TEL-001, TEL-003) or none at all (TEL-002).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from estate_support import GOLDEN, ROOT
from ruamel.yaml import YAML
from telco_answers import arpu_rows, churn_rows, month_ends, read_csv, recharge_rows

type Row = dict[str, Any]

FIGURES = ROOT / "reconciliations" / "control_figures"


@dataclass(frozen=True, slots=True)
class Close:
    """One control figure file and the mart that it is compared with."""

    file: str
    migration: str
    rows: Callable[[], list[Row]]
    keys: frozenset[str]  # what may be in `grain`: the keys and dates of the mart, or its month
    measures: Mapping[str, str | None]  # measures that the file must have -> currency

    @property
    def period(self) -> str:
        """The month that the file closes."""
        return self.file.rpartition("/")[2].removesuffix(".yaml")

    def expected(self) -> list[Row]:
        """The rows of the mart in the period."""
        return [row for row in self.rows() if row["report_month"] == self.period]


CLOSES = {
    close.file: close
    for close in (
        Close(
            "revenue_close/2026-03.yaml",
            "TEL-001",
            arpu_rows,
            frozenset({"report_month", "msisdn_prefix"}),
            {"revenue": "VND"},
        ),
        Close(
            "churn_report/2026-04.yaml",
            "TEL-002",
            churn_rows,
            frozenset({"report_month", "month_end_date", "subscription_type"}),
            {"opening_active_subscribers": None, "churned_subscribers": None},
        ),
        Close(
            "recharge_close/2026-03.yaml",
            "TEL-003",
            recharge_rows,
            frozenset({"report_month", "recharge_date", "channel"}),
            {"recharge_amount": "VND"},
        ),
    )
}


def load(file: str) -> Any:
    path = FIGURES / file
    assert path.is_file(), f"{path.relative_to(ROOT)} is missing"
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def in_grain(row: Row, grain: Mapping[str, Any]) -> bool:
    """The row belongs to the figure. Dates compare as text, quoted or not."""
    return all(str(row[name]) == str(value) for name, value in grain.items())


@pytest.mark.parametrize("file", CLOSES)
def test_a_figure_equals_the_number_of_the_demo_estate(file: str) -> None:
    close, data = CLOSES[file], load(file)
    rows = close.expected()
    assert rows
    for figure in data["figures"]:
        grain, measure = figure["grain"], str(figure["measure"])
        assert set(grain) <= close.keys, figure
        mine = [row for row in rows if in_grain(row, grain)]
        assert mine, f"{file}: nothing in the estate has the grain {grain}"
        assert measure in mine[0], figure
        added = sum((Decimal(row[measure]) for row in mine), Decimal(0))
        assert Decimal(str(figure["value"])) == added, f"{file}: {figure}"


@pytest.mark.parametrize("file", CLOSES)
def test_the_figures_of_a_measure_cover_the_whole_month_once(file: str) -> None:
    """A figure that is left out would hide a wrong prefix, type or channel."""
    close, data = CLOSES[file], load(file)
    rows = close.expected()
    measures = {str(figure["measure"]) for figure in data["figures"]}
    assert set(close.measures) <= measures, sorted(measures)
    for measure in measures:
        grains = [f["grain"] for f in data["figures"] if f["measure"] == measure]
        for row in rows:
            found = [grain for grain in grains if in_grain(row, grain)]
            assert len(found) == 1, f"{file}: {measure} has {len(found)} figures for {row}"


@pytest.mark.parametrize("file", CLOSES)
def test_a_figure_file_names_its_month_its_unit_and_the_record_of_its_migration(file: str) -> None:
    close, data = CLOSES[file], load(file)
    source, _, _ = file.partition("/")
    assert (data["source"], str(data["period"])) == (source, close.period)
    assert str(data["provided_by"]).endswith("@example.com"), "synthetic people only"
    provided = dt.datetime.fromisoformat(str(data["provided_at"]))
    (end,) = [day for day in month_ends() if day.strftime("%Y-%m") == close.period]
    assert provided.date() > end, "a month is closed after its last day"
    for figure in data["figures"]:
        assert str(figure["unit"]).strip(), figure
        if (currency := close.measures.get(str(figure["measure"]))) is not None:
            assert figure["unit"] == currency, figure
    (folder,) = (ROOT / "migrations").glob(f"{close.migration}-*")
    assert data["sign_off"] == f"migrations/{folder.name}/signoffs/G2.yaml"


def test_the_second_computation_equals_the_legacy_answers() -> None:
    """The helper itself, against the golden answers of the legacy objects."""
    arpu = {(row["report_month"], row["msisdn_prefix"]): row for row in arpu_rows()}
    golden = [
        row
        for row in read_csv(GOLDEN / "TEL-001" / "h1_2026.oracle.csv")
        if row["MsisdnPrefix"] not in ("840098", "840099")
    ]
    assert len(arpu) == len(golden) == 18
    for row in golden:
        mine = arpu[row["ReportMonth"], row["MsisdnPrefix"]]
        assert mine["revenue"] == Decimal(row["RevenueVND"])
        assert mine["average_daily_active_subscribers"] == Decimal(row["AvgDailyActives"])
    churn = {(str(row["month_end_date"]), row["subscription_type"]): row for row in churn_rows()}
    assert len(churn) == 12, "two types in six months"
    for case in ("feb_2026", "jun_2026"):
        for row in read_csv(GOLDEN / "TEL-002" / f"{case}.oracle.csv"):
            mine = churn[row["MonthEnd"], row["SubscriptionType"]]
            assert mine["opening_active_subscribers"] == int(row["ActiveAtStart"])
            assert mine["churned_subscribers"] == int(row["ChurnedCount"])
            assert mine["churn_rate"] == Decimal(row["ChurnRate"])
    days: dict[tuple[str, str], list[Any]] = {}
    for row in recharge_rows():
        found = days.setdefault((str(row["recharge_date"]), row["channel"]), [0, Decimal(0)])
        found[0] += row["recharge_count"]
        found[1] += row["recharge_amount"]
    for row in read_csv(GOLDEN / "TEL-003" / "h1_2026.report.csv"):
        assert days.pop((row["RechargeDate"], row["Channel"])) == [
            int(row["RechargeCount"]),
            Decimal(row["AmountVND"]),
        ]
    assert days, "recharges of 2025, outside every parity case"
    assert {day[:4] for day, _ in days} == {"2025"}
