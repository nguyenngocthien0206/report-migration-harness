"""Right answers of every report, computed from the source rows without SQL or Excel.

`oracle` is what the SQL object returns, `report` what people read after the workbook logic.
`off` switches hidden rules off, by the ids of `catalog.REPORTS`, to show what each one changes.
"""

from __future__ import annotations

from collections.abc import Callable

from estate import expected_marketing, expected_retail, expected_telco
from estate.catalog import REPORTS, Case
from estate.data import Estate
from estate.tables import Off, Table

type Answer = Callable[[Estate, Case, Off], Table]

ORACLES: dict[str, Answer] = {
    "RET-001": expected_retail.revenue_oracle,
    "RET-002": expected_retail.products_oracle,
    "RET-003": expected_retail.turnover_oracle,
    "TEL-001": expected_telco.arpu_oracle,
    "TEL-002": expected_telco.churn_oracle,
    "TEL-003": expected_telco.recharge_oracle,
    "MKT-001": expected_marketing.spend_oracle,
    "MKT-002": expected_marketing.conversions_oracle,
}
REPORT_VIEWS: dict[str, Answer] = {
    "RET-001": expected_retail.revenue_report,
    "RET-002": expected_retail.products_report,
    "RET-003": expected_retail.turnover_report,
    "TEL-001": expected_telco.arpu_report,
    "TEL-002": expected_telco.churn_oracle,  # the workbook changes nothing
    "TEL-003": expected_telco.recharge_report,
    "MKT-001": expected_marketing.spend_report,
    "MKT-002": expected_marketing.conversions_report,
}


def _answer(
    answers: dict[str, Answer], estate: Estate, report_id: str, case: str, off: Off
) -> Table:
    known = REPORTS[report_id]
    unknown = set(off) - {quirk.id for quirk in known.quirks}
    if unknown:
        raise ValueError(f"{report_id} has no quirk {', '.join(sorted(unknown))}")
    return answers[report_id](estate, known.case(case), off)


def oracle(estate: Estate, report_id: str, case: str, off: Off = ()) -> Table:
    """Return what the SQL object returns for a case."""
    return _answer(ORACLES, estate, report_id, case, off)


def report(estate: Estate, report_id: str, case: str, off: Off = ()) -> Table:
    """Return what people read for a case."""
    return _answer(REPORT_VIEWS, estate, report_id, case, off)
