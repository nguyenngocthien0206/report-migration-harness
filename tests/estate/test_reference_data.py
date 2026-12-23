"""The reference tables of the demo agree with the demo estate (SPEC 33.3).

Solved when: SPEC 24 criterion 20 runs on the demo data: the channel map of TEL-003, the test SIM
prefixes of TEL-001, the exchange rates of MKT-001 and the gift categories of RET-002. In the
legacy they live in a table, on two sheets and in a pivot filter. A value typed wrong here would
change every report that is migrated with it, so each table is compared with what the estate is
built from. The columns are read from the contracts, by the rows' own headers.
"""

from __future__ import annotations

import csv
import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from estate_support import ROOT, built
from ruamel.yaml import YAML

from estate.catalog import FIRST_DAY, LAST_DAY
from estate.data_retail import CATEGORIES
from estate.data_telco import CHANNELS, TEST_PREFIXES, UNMAPPED, UTC7
from estate.expected import report

CHANNEL_MAP = "ref.telco.recharge_channel_map"
TEST_SIMS = "ref.telco.test_sim_prefix"
RATES = "ref.marketing.fx_rate_monthly"
GIFTS = "ref.retail.gift_category"
TABLES = (CHANNEL_MAP, TEST_SIMS, RATES, GIFTS)

type Row = dict[str, str]


def files(name: str) -> str:
    """The path of a table without the endings of its files."""
    _, domain, table = name.split(".")
    return f"reference_data/{domain}/{table}"


def load(path: str) -> Any:
    return YAML(typ="safe", pure=True).load((ROOT / path).read_text(encoding="utf-8"))


def rows(name: str) -> list[Row]:
    with (ROOT / f"{files(name)}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def on(row: Row, day: dt.date) -> bool:
    """Whether a row applies on a day. Both ends of its range count."""
    return row["valid_from"] <= day.isoformat() and (
        not row["valid_to"] or day.isoformat() <= row["valid_to"]
    )


def on_every_day(name: str, first: dt.date, value: Callable[[Row], Any]) -> set[Any]:
    """The values of a table, which must be the same on every day of the demo data."""
    found = [
        {value(row) for row in rows(name) if on(row, first + dt.timedelta(days=n))}
        for n in range((LAST_DAY - first).days + 1)
    ]
    assert all(values == found[0] for values in found), f"{name} changes during the demo"
    return found[0]


@pytest.mark.parametrize("name", TABLES)
def test_each_table_has_a_spec_a_data_file_and_a_contract(name: str) -> None:
    spec = load(f"{files(name)}.refdata.yaml")
    contract = load(f"catalog/contracts/reference/{name}.odcs.yaml")
    assert (spec["id"], spec["contract"], contract["id"]) == (name, name, name)
    assert spec["data_file"] == f"{files(name).rpartition('/')[2]}.csv"
    assert spec["approval"]["all_of"] == ["data_steward"]
    columns = [item["name"] for item in contract["schema"][0]["properties"]]
    found = rows(name)
    assert found, f"{name} is empty"
    assert list(found[0]) == columns
    assert {*spec["key"]} <= {*columns}


def test_the_channel_map_is_the_one_of_the_billing_system() -> None:
    """From the day of the first recharge. The two unknown codes stay out, so they are OTHER."""
    recharges = built().rows("BssDB", "Recharge")
    first = min((row["RechargedAtUtc"] + UTC7).date() for row in recharges)
    found = on_every_day(CHANNEL_MAP, first, lambda row: (row["source_code"], row["channel"]))
    assert dict(found) == CHANNELS
    assert len(found) == len(CHANNELS)
    assert not {code for code, _ in found} & set(UNMAPPED)


def test_the_test_sim_prefixes_are_those_of_the_analyst() -> None:
    first = min(row["ActivationDate"] for row in built().rows("BssDB", "Subscriber"))
    found = on_every_day(TEST_SIMS, first, lambda row: row["msisdn_prefix"])
    assert found == set(TEST_PREFIXES)


def test_the_monthly_rates_are_those_of_the_first_day_of_each_month() -> None:
    wanted = {
        row["RateDate"].isoformat(): row["RateVND"]
        for row in built().rows("MktDB", "FxRateDaily")
        if row["RateDate"].day == 1 and row["CurrencyCode"] == "USD"
    }
    assert len(wanted) == 6
    found = rows(RATES)
    assert {row["currency_code"] for row in found} == {"USD"}
    assert {row["rate_month"]: Decimal(row["rate_vnd"]) for row in found} == wanted
    assert len(found) == len(wanted)


def test_the_gift_categories_are_what_the_workbook_hides() -> None:
    """RET-002 with the hidden rule off shows the category that the pivot filter leaves out."""
    found = on_every_day(GIFTS, FIRST_DAY, lambda row: row["category_code"])
    assert found == {"GIFT"}
    assert found <= set(CATEGORIES)
    place = report(built(), "RET-002", "q2_2026").columns.index("CategoryCode")
    shown = {row[place] for row in report(built(), "RET-002", "q2_2026").rows}
    every = {
        row[place] for row in report(built(), "RET-002", "q2_2026", off=["gift_excluded"]).rows
    }
    assert every - shown == found
