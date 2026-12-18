"""MKT-001, an old `.xls`: the sheet converts USD with a rate that somebody typed in."""

from __future__ import annotations

from estate.catalog import REPORTS
from estate.data import Estate
from estate.expected import oracle
from estate.expected_marketing import rates
from estate.workbooks import biff
from estate.workbooks.biff import Cell, Formula, Sheet

RATES = "Ty gia"
MONTH, USD, REVENUE, VND = 0, 4, 5, 6  # columns of `Data`


def _spend_vnd(row: int, months: int) -> bytes:
    """`=E2*VLOOKUP(A2,'Ty gia'!$A$2:$B$7,2,FALSE)`."""
    table = biff.area(1, (1, 0), (months, 1))
    looked_up = biff.cell(row, MONTH) + table + biff.whole(2) + biff.FALSE
    return biff.cell(row, USD) + looked_up + biff.call(biff.VLOOKUP, 4) + biff.TIMES


def _roas(row: int) -> bytes:
    """`=IF(G2=0,"",F2/G2)`."""
    spend = biff.cell(row, VND)
    return biff.if_else(
        spend + biff.whole(0) + biff.EQUALS,
        biff.EMPTY_TEXT,
        biff.cell(row, REVENUE) + spend + biff.DIVIDE,
    )


def roas_workbook(estate: Estate) -> bytes:
    """Return the workbook with the pasted export of June."""
    table = oracle(estate, "MKT-001", REPORTS["MKT-001"].cases[0].name)
    by_month = rates(estate)
    data: list[list[Cell]] = [[*table.columns, "SpendVND", "ROAS"]]
    for number, (month, code, name, status, usd, revenue) in enumerate(table.rows, start=1):
        vnd = usd * by_month[month]
        data.append(
            [
                *(month, code, name, status, float(usd), float(revenue)),
                Formula(_spend_vnd(number, len(by_month)), float(vnd)),
                Formula(_roas(number), float(revenue / vnd) if vnd else None),
            ]
        )
    kept: list[list[Cell]] = [["Thang", "USD/VND"]]
    kept += [[month, float(rate)] for month, rate in by_month.items()]
    plain, two = biff.GENERAL, biff.DECIMALS
    return biff.xls(
        [
            Sheet(
                "Data",
                data,
                formats=[*[plain] * 4, two, biff.WHOLE, biff.WHOLE, two],
                widths=[12, 15, 32, 12, 12, 16, 16, 10],
            ),
            Sheet(RATES, kept, formats=[plain, two], widths=[12, 14]),
        ]
    )
