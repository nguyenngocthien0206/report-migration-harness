Attribute VB_Name = "Module1"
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
