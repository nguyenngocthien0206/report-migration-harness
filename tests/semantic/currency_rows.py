"""The entities, rows and definitions that `currency_metrics.py` builds its metrics from.

The rates are the entity `bank_rates`: nothing may depend on the name `fx_rates`. Amounts are in
the entities `payments` (a currency per row) and `fees` (always dollars).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from semantic_support import (
    EXAMPLE_PACK,
    PACK,
    add_metric,
    metric,
    read_yaml,
    with_root_catalog,
    write_yaml,
)

RATES = "bank_rates"
PERIOD = "period_start"
JAN, FEB, JUL = "2026-01-01", "2026-02-01", "2026-07-01"
CENTS = {"decimals": 2, "apply": "after_aggregation"}

type Row = dict[str, Any]
type Definition = tuple[dict[str, Any], dict[str, dict[str, Any]]]

ENTITIES: dict[str, dict[str, str]] = {
    "payments": {
        "payment_id": "integer",
        "paid_on": "date",
        "paid_at": "timestamp",
        "touched_at": "timestamp",
        "amount": "number",
        "currency_code": "string",
        "is_cancelled": "boolean",
    },
    # `rate` is a share of the amount here, not the rate of a currency.
    "fees": {"fee_id": "integer", "charged_on": "date", "amount": "number", "rate": "number"},
    RATES: {
        "rate_date": "date",
        "from_currency": "string",
        "to_currency": "string",
        "rate_type": "string",
        "rate": "number",
    },
}


def convert(rate_date: str = "month_start") -> dict[str, str]:
    """To dong, by the rates of the first day of a month or of the day itself."""
    return {"to": "VND", "entity": RATES, "rate_type": "FIRST_DAY", "rate_date": rate_date}


BY_MONTH = {"column": "currency_code", "convert": convert()}
BY_DAY = {"column": "currency_code", "convert": convert("day")}
DOLLARS = {"const": "USD", "convert": convert()}


def paid(
    day: str,
    amount: float | None,
    code: str = "USD",
    *,
    at: str = "12:00:00",
    touched: str | None = None,
    cancelled: bool = False,
) -> Row:
    """One row of `payments`; `touched` is a whole timestamp."""
    return {
        "payment_id": 1,
        "paid_on": day,
        "paid_at": f"{day}T{at}",
        "touched_at": touched,
        "amount": amount,
        "currency_code": code,
        "is_cancelled": cancelled,
    }


def fee(day: str, amount: float, share: float = 1) -> Row:
    """One row of `fees`, in dollars."""
    return {"fee_id": 1, "charged_on": day, "amount": amount, "rate": share}


def rate(
    day: str, value: float, source: str = "USD", to: str = "VND", kind: str = "FIRST_DAY"
) -> Row:
    """One row of `bank_rates`: dong for one dollar unless it says otherwise."""
    return {
        "rate_date": day,
        "from_currency": source,
        "to_currency": to,
        "rate_type": kind,
        "rate": value,
    }


USUAL = (rate(JAN, 25000), rate(FEB, 26000))
# None of them is the rate of a dollar in dong on the first day of January 2026.
NOISE = (
    rate(JAN, 24000, kind="CLOSING"),
    rate(JAN, 0.9, to="EUR"),
    rate(JAN, 0.00004, source="VND", to="USD"),
    rate(JAN, 27000, source="EUR"),
    rate("2026-01-05", 99999),
    rate("2025-01-01", 88888),
    rate("2025-12-01", 77777),
)


def case(
    description: str,
    time: str,
    name: str,
    values: Mapping[str, float | None],
    *,
    payments: Sequence[Row] | None = None,
    fees: Sequence[Row] | None = None,
    rates: Sequence[Row] | None = USUAL,
) -> dict[str, Any]:
    """A fixture; an entity that is None is not mentioned in it."""
    inputs = {"payments": payments, "fees": fees, RATES: rates}
    return {
        "description": description,
        "inputs": {k: [dict(row) for row in v] for k, v in inputs.items() if v is not None},
        "expected": [{time: period, name: value} for period, value in values.items()],
        "tolerance": {"abs": 0},
    }


def payments(name: str, currency: Mapping[str, Any] | None, **fields: Any) -> dict[str, Any]:
    """A simple sum of the payments that are not cancelled."""
    base: dict[str, Any] = {
        "entity": "payments",
        "time_dimension": "paid_on",
        "measure": {"agg": "sum", "expr": "amount"},
        "filters": ["not is_cancelled"],
    }
    if currency:
        base |= {"unit": "currency", "currency": dict(currency)}
    kind = str(fields.pop("kind", "simple"))
    return metric(name, kind, **(base | fields))


def fees(name: str, expr: str) -> dict[str, Any]:
    """A simple sum over the fees, converted from dollars."""
    return metric(
        name,
        "simple",
        entity="fees",
        time_dimension="charged_on",
        measure={"agg": "sum", "expr": expr},
        unit="currency",
        currency=DOLLARS,
        rounding=CENTS,
    )


def of(definition: dict[str, Any], **cases: tuple[Any, ...]) -> Definition:
    """A metric with its fixtures: `case=(description, expected, rows by entity)`."""
    name = str(definition["id"])
    time = str(definition["time_dimension"])
    return definition, {
        key: case(text, time, name, values, **rows) for key, (text, values, rows) in cases.items()
    }


def currency_ref(metric_id: str) -> str:
    """`<pack>/<id>@1` of a synthetic metric."""
    return f"{EXAMPLE_PACK}/{metric_id}@1"


def build(project: Path, metrics: Mapping[str, Definition]) -> None:
    """Add the entities and these metrics to a copy of the example project."""
    with_root_catalog(project)
    for name, columns in ENTITIES.items():
        contract = {
            "apiVersion": "v3.2.0",
            "kind": "DataContract",
            "id": f"ref.{EXAMPLE_PACK}.{name}",
            "name": name,
            "version": "1.0.0",
            "status": "active",
            "schema": [
                {
                    "name": name,
                    "physicalType": "table",
                    "properties": [
                        {"name": column, "logicalType": kind} for column, kind in columns.items()
                    ],
                }
            ],
        }
        write_yaml(project / PACK / "reference-contracts" / f"{name}.odcs.yaml", contract)
    manifest = project / PACK / "pack.yaml"
    data = read_yaml(manifest)
    data["provides"]["reference_contracts"].extend(ENTITIES)
    write_yaml(manifest, data)
    for definition, fixtures in metrics.values():
        add_metric(project, definition, fixtures)
