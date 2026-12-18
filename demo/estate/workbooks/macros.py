"""VBA of the two macro workbooks. It is evidence to read and is never run."""

from __future__ import annotations

from estate.workbooks.vba import Module

CLOSED_STORES = """
Option Explicit

' Run after pasting the export into sheet Data.
' Copies it to sheet Bao cao and drops the stores that are closed.
Public Sub XoaCuaHangDong()
    Dim wsData As Worksheet
    Dim wsReport As Worksheet
    Dim i As Long

    Set wsData = ThisWorkbook.Worksheets("Data")
    Set wsReport = ThisWorkbook.Worksheets("Bao cao")

    wsReport.Cells.Clear
    wsData.Range("A1").CurrentRegion.Copy wsReport.Range("A1")

    For i = wsReport.Cells(wsReport.Rows.Count, 1).End(xlUp).Row To 2 Step -1
        If wsReport.Cells(i, 3).Value = "CLOSED" Then
            wsReport.Rows(i).Delete
        End If
    Next i
End Sub
"""

DUPLICATES = """
Option Explicit

' Run after pasting the export into sheet Data.
' The web tag sometimes fires twice, so keep one row per order.
Public Sub XoaTrung()
    Dim wsData As Worksheet
    Dim wsClean As Worksheet

    Set wsData = ThisWorkbook.Worksheets("Data")
    Set wsClean = ThisWorkbook.Worksheets("Khong trung")

    wsClean.Cells.Clear
    wsData.Range("A1").CurrentRegion.Copy wsClean.Range("A1")
    wsClean.Range("A1").CurrentRegion.RemoveDuplicates Columns:=1, Header:=xlYes

    ThisWorkbook.Worksheets("Bao cao").PivotTables("pvtChannel").RefreshTable
End Sub
"""


def standard_module(code: str) -> Module:
    """Return the module that holds the macro."""
    return Module("Module1", code)


def modules(code: str, sheets: int) -> list[Module]:
    """Return the modules of a workbook: one per document and the macro."""
    documents = [Module("ThisWorkbook", "", "workbook")]
    documents += [Module(f"Sheet{number}", "", "sheet") for number in range(1, sheets + 1)]
    return [*documents, standard_module(code)]
