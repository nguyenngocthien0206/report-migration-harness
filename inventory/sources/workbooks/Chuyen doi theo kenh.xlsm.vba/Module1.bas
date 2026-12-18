Attribute VB_Name = "Module1"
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
