"""Pure functions of the `excel_workbook` extractor: R1C1 patterns, M steps and slugs.

R1C1 (SPEC 5.4.1 "formulas grouped by pattern, R1C1-normalized"): a relative offset is written in
brackets and left out when it is zero; `$` makes a row or column absolute. Structured references
stay, and `tbl[[#This Row],[X]]` is written `tbl[@X]`. Text in quotes is never changed.
"""

from __future__ import annotations

import pytest

from estate.workbooks.books import RECHARGE_QUERY


def to_r1c1(formula: str, cell: str) -> str:
    from harness.extractors.excel_workbook.formulas import to_r1c1 as convert

    return convert(formula, cell)


@pytest.mark.parametrize(
    ("formula", "cell", "expected"),
    [
        pytest.param("=B2*2", "C2", "=RC[-1]*2", id="relative-column"),
        pytest.param("=C3", "C5", "=R[-2]C", id="relative-row"),
        pytest.param("=D7+1", "B5", "=R[2]C[2]+1", id="down-and-right"),
        pytest.param("=$A$1", "C5", "=R1C1", id="absolute"),
        pytest.param("=$A1", "C5", "=R[-4]C1", id="absolute-column"),
        pytest.param("=A$1", "C5", "=R1C[-2]", id="absolute-row"),
        pytest.param("=AA10", "AB12", "=R[-2]C[-1]", id="two-letter-columns"),
        pytest.param("=SUM(B2:B10)", "B11", "=SUM(R[-9]C:R[-1]C)", id="range"),
        pytest.param("='Ty gia'!$A$2:$B$10", "G2", "='Ty gia'!R2C1:R10C2", id="quoted-sheet"),
        pytest.param("=Data!B2", "C2", "=Data!RC[-1]", id="sheet"),
        pytest.param(
            "=E2*VLOOKUP(A2,'Ty gia'!$A$2:$B$7,2,FALSE)",
            "G2",
            "=RC[-2]*VLOOKUP(RC[-6],'Ty gia'!R2C1:R7C2,2,FALSE)",
            id="mkt-001-lookup",
        ),
        pytest.param(
            '=IF(G2=0,"",F2/G2)', "H2", '=IF(RC[-1]=0,"",RC[-2]/RC[-1])', id="mkt-001-roas"
        ),
        pytest.param('=IF(B2="A1","A1",B2)', "C2", '=IF(RC[-1]="A1","A1",RC[-1])', id="text-stays"),
        pytest.param("=LOG10(B2)", "C2", "=LOG10(RC[-1])", id="function-name-is-no-cell"),
        pytest.param(
            "=ROUND(tblData[[#This Row],[NetRevenueRaw]],0)",
            "E2",
            "=ROUND(tblData[@NetRevenueRaw],0)",
            id="ret-001-this-row",
        ),
        pytest.param(
            "=tblData[[#This Row],[RevenueVND]]/1000",
            "E9",
            "=tblData[@RevenueVND]/1000",
            id="tel-001-this-row",
        ),
        pytest.param("=SUM(tblData[OrderCount])", "H2", "=SUM(tblData[OrderCount])", id="column"),
        pytest.param("=B2", "B2", "=RC", id="itself"),
    ],
)
def test_to_r1c1(formula: str, cell: str, expected: str) -> None:
    assert to_r1c1(formula, cell) == expected


def test_same_formula_down_a_column_is_one_pattern() -> None:
    found = {
        to_r1c1(f"=E{row}*VLOOKUP(A{row},'Ty gia'!$A$2:$B$7,2,FALSE)", f"G{row}")
        for row in range(2, 40)
    }
    assert len(found) == 1


def test_different_columns_are_different_patterns() -> None:
    assert to_r1c1("=B2*2", "C2") != to_r1c1("=A2*2", "C2")


# --- Power Query steps ----------------------------------------------------------------------------


def split(text: str) -> list[dict[str, object]]:
    from harness.extractors.excel_workbook.mashup import split_steps

    return [dict(step) for step in split_steps(text)]


def test_steps_of_the_tel_003_query() -> None:
    steps = split(RECHARGE_QUERY.text)
    assert [step["name"] for step in steps] == [
        "Source",
        "Export",
        "HalfYear",
        "LocalHour",
        "LocalDay",
    ]
    kinds = {str(step["name"]): step["transformation"] for step in steps}
    assert kinds["Source"] is None
    assert kinds["Export"] in (None, "other"), "navigation to the view is no transformation"
    assert kinds["HalfYear"] == "filter"
    assert kinds["LocalHour"] == "timezone_shift", "adding #duration(0, 7, 0, 0) moves UTC to UTC+7"
    assert kinds["LocalDay"] == "added_column"
    texts = {str(step["name"]): str(step["text"]) for step in steps}
    assert "Sql.Database" in texts["Source"]
    assert "#duration(0, 7, 0, 0)" in texts["LocalHour"]
    assert "#datetime(2026, 6, 30, 16, 0, 0)" in texts["HalfYear"], "a step spanning two lines"
    assert "LocalHour" not in texts["HalfYear"]


SYNTHETIC_M = """let
    Source = Csv.Document(File.Contents("C:\\synthetic\\a.csv"), [Delimiter=","]),
    #"Changed Type" = Table.TransformColumnTypes(Source, {{"Amount", type number}}),
    Kept = Table.SelectRows(#"Changed Type", each [Note] <> "a, b = c"),
    Joined = Table.NestedJoin(Kept, {"Code"}, Channels, {"Code"}, "Map", JoinKind.LeftOuter),
    Inner = Table.Join(Joined, "Code", Other, "Code"),
    Local = Table.TransformColumns(Inner, {{"At", each DateTimeZone.SwitchZone(_, 7)}}),
    Later = Table.AddColumn(Local, "AtPlus", each [At] + #duration(0, 7, 0, 0)),
    Upper = Table.AddColumn(Later, "CodeUpper", each Text.Upper([Code])),
    Sorted = Table.Sort(Upper, {{"At", Order.Ascending}})
in
    Sorted
"""


def test_steps_are_split_at_top_level_commas_only() -> None:
    steps = split(SYNTHETIC_M)
    names = [str(step["name"]) for step in steps]
    assert len(names) == 9, names
    assert names[1] in ("Changed Type", '#"Changed Type"')
    assert [n for n in names if n != names[1]] == [
        "Source", "Kept", "Joined", "Inner", "Local", "Later", "Upper", "Sorted",
    ]  # fmt: skip
    kept = next(step for step in steps if step["name"] == "Kept")
    assert '"a, b = c"' in str(kept["text"])


def test_transformations_are_flagged() -> None:
    kinds = [step["transformation"] for step in split(SYNTHETIC_M)]
    assert kinds == [
        None,
        "type_change",
        "filter",
        "merge",
        "merge",
        "timezone_shift",
        "timezone_shift",
        "added_column",
        "other",
    ]


# --- slugs ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Doanh thu theo thang.xlsx", "doanh_thu_theo_thang"),
        ("Chuyen doi theo kenh.xlsm", "chuyen_doi_theo_kenh"),
        ("ROAS.xls", "roas"),
        ("ARPU.xlsx", "arpu"),
        ("Nạp tiền theo kênh.xlsx", "nap_tien_theo_kenh"),
        ("Đơn hàng - tháng 7.xlsx", "don_hang_thang_7"),
        ("Top san pham - v2.xlsx", "top_san_pham_v2"),
    ],
)
def test_slug_of(name: str, slug: str) -> None:
    from harness.extractors.excel_workbook import slug_of

    assert slug_of(name) == slug
