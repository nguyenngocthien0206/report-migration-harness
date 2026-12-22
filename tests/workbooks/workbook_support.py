"""Helpers of the tests of `excel-logic-extraction`: projects, commands and workbook files.

The tables here are written by hand from SPEC 15.5, `demo/README.md` and
`demo/estate/workbooks/books.py`. Never fill them from the output of the extractor.
Every command runs in this process with `--json`, as a human, and nothing talks to a network.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from openpyxl.xml.functions import fromstring
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "tests" / "fixtures" / "examples"
GOLDEN = ROOT / "tests" / "golden" / "workbooks"
FOLDER = "inventory/sources/workbooks"
WORKBOOKS = ROOT / FOLDER

# SPEC 15.5: the workbook of each report, its export object, and the slug of its bundle.
FILES = {
    "RET-001": "Doanh thu theo thang.xlsx",
    "RET-002": "Top san pham.xlsx",
    "RET-003": "Vong quay ton kho.xlsm",
    "TEL-001": "ARPU.xlsx",
    "TEL-002": "Churn.xlsx",
    "TEL-003": "Nap tien theo kenh.xlsx",
    "MKT-001": "ROAS.xls",
    "MKT-002": "Chuyen doi theo kenh.xlsm",
}
OBJECTS = {
    "RET-001": "SalesDB.dbo.vw_ExportMonthlyRevenue",
    "RET-002": "SalesDB.dbo.usp_ExportTopProducts",
    "RET-003": "SalesDB.dbo.usp_ExportInventoryTurnover",
    "TEL-001": "BssDB.dbo.vw_ExportArpu",
    "TEL-002": "BssDB.dbo.usp_ExportChurn",
    "TEL-003": "BssDB.dbo.vw_ExportRechargeDaily",
    "MKT-001": "MktDB.dbo.usp_ExportCampaignSpendRevenue",
    "MKT-002": "MktDB.dbo.vw_ExportTouchpointConversions",
}
SLUGS = {
    "RET-001": "doanh_thu_theo_thang",
    "RET-002": "top_san_pham",
    "RET-003": "vong_quay_ton_kho",
    "TEL-001": "arpu",
    "TEL-002": "churn",
    "TEL-003": "nap_tien_theo_kenh",
    "MKT-001": "roas",
    "MKT-002": "chuyen_doi_theo_kenh",
}
# demo/README.md "Workbooks": the workbooks with a pivot, and its name.
PIVOTS = {
    "RET-001": "pvtRevenue",
    "RET-002": "pvtProducts",
    "TEL-001": "pvtArpu",
    "TEL-003": "pvtChannel",
    "MKT-002": "pvtChannel",
}
MACROS = {"RET-003": "XoaCuaHangDong", "MKT-002": "XoaTrung"}
# Never-used objects of demo/README.md "Objects without a report".
NEVER_USED = (
    "SalesDB.dbo.vw_ExportMonthlyRevenue_OLD",
    "SalesDB.dbo.usp_ExportCustomerList_2019",
    "BssDB.dbo.vw_ExportPlanMix_TEST",
    "MktDB.dbo.usp_ExportEmailStats_2018",
)
# The core properties of every demo workbook say it was saved on this day.
SAVED_ON = "2026-07-03"

HAS_SOFFICE = shutil.which("soffice") is not None
NO_SOFFICE = "LibreOffice (`soffice`) is not installed; `.xls` needs it (D-040)"
needs_soffice = pytest.mark.skipif(not HAS_SOFFICE, reason=NO_SOFFICE)
# CI installs LibreOffice for this folder; there a skip would hide that `.xls` was never read.
if os.environ.get("HARNESS_REQUIRE_SOFFICE") == "1" and not HAS_SOFFICE:
    raise RuntimeError(f"HARNESS_REQUIRE_SOFFICE=1, but {NO_SOFFICE}")

HUMAN: dict[str, str | None] = {
    "HARNESS_AGENT": None,
    "CLAUDE_CODE_CHILD_SESSION": None,
    "AGENT_CMD": None,
    "SALESDB_URL": None,
    "BSSDB_URL": None,
    "MKTDB_URL": None,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def report_ids(*, xls: bool = True) -> list[Any]:
    """The 8 reports as parameters; MKT-001 (`.xls`) skips without LibreOffice."""
    marks = {"MKT-001": [needs_soffice]} if xls else {}
    return [pytest.param(i, id=i, marks=marks.get(i, [])) for i in FILES]


@dataclass(frozen=True, slots=True)
class Done:
    """A finished command: exit code, what `--json` printed, and all the text."""

    code: int
    data: Any
    text: str

    def ok(self) -> Any:
        """The JSON of a command that must have worked."""
        assert self.code == 0, f"exit {self.code}: {self.text}"
        return self.data

    @property
    def message(self) -> str:
        """The error message, from the JSON or the text."""
        if isinstance(self.data, dict) and isinstance(self.data.get("error"), dict):
            return str(self.data["error"].get("message", ""))
        return self.text


def harness(root: Path, *args: str, env: Mapping[str, str | None] | None = None) -> Done:
    """Run `harness <args> --root <root> --json` in this process. A crash fails the test."""
    from typer.testing import CliRunner

    from harness.cli import app

    result = CliRunner().invoke(
        app, [*args, "--root", str(root), "--json"], env={**HUMAN, **(env or {})}
    )
    crashed = result.exception is not None and not isinstance(result.exception, SystemExit)
    assert not crashed, f"{args} raised {result.exception!r}\n{result.output}"
    try:
        data = json.loads(result.stdout) if result.stdout.strip() else None
    except ValueError:
        data = None
    return Done(result.exit_code, data, result.output)


def load(path: Path) -> Any:
    """Read a YAML file as plain data."""
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def edit_yaml(path: Path, change: Callable[[Any], None]) -> None:
    """Change a YAML file as a person would."""
    yaml = YAML()
    yaml.width = 4096
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


# --- projects -------------------------------------------------------------------------------------


def base_project(target: Path, workbooks: bool = True) -> Path:
    """The demo estate without inventory or migrations: scripts, usage and the 8 workbooks."""
    ignore = shutil.ignore_patterns("waivers.yaml", "__pycache__")
    for folder in ("packs", "platforms", "standards"):
        shutil.copytree(EXAMPLES / folder, target / folder, ignore=ignore)
    shutil.copy(EXAMPLES / "harness.yaml", target / "harness.yaml")
    shutil.copytree(
        ROOT / "inventory" / "sources" / "sqlserver", target / "inventory/sources/sqlserver"
    )
    shutil.copytree(ROOT / "inventory" / "usage", target / "inventory" / "usage")
    if workbooks:
        # copy2 keeps the times of the files; the tests never rely on them.
        shutil.copytree(WORKBOOKS, target / FOLDER)
    return target


def scanned_project(target: Path) -> Path:
    """A project without workbooks after `inventory scan`: `workbook extract` reads its catalog."""
    root = base_project(target, workbooks=False)
    harness(root, "inventory", "scan", "--source", "sqlserver").ok()
    return root


def scan(root: Path, folder: str = FOLDER, env: Mapping[str, str | None] | None = None) -> Done:
    """`harness inventory scan --source sqlserver --workbooks <folder>`."""
    return harness(
        root, "inventory", "scan", "--source", "sqlserver", "--workbooks", folder, env=env
    )


def inventory(root: Path) -> Any:
    """`inventory/inventory.yaml`."""
    return load(root / "inventory" / "inventory.yaml")


def entries(root: Path) -> dict[str, Any]:
    """Workbook entries of the inventory by file name."""
    found = inventory(root)["workbooks"]
    assert isinstance(found, list), f"`workbooks` is {found!r}, not a list"
    return {Path(entry["file"]).name: entry for entry in found}


def scaffold(root: Path) -> None:
    """`inventory plan`, fill what people write, `inventory plan --create` (ids of SPEC 15.5)."""
    harness(root, "inventory", "plan").ok()
    reports = {name: report for report, name in OBJECTS.items()}
    packs = {"RET": "retail-ecommerce", "TEL": "telco", "MKT": "marketing"}

    def change(data: Any) -> None:
        for entry in data["migrations"]:
            report = reports[entry["object"]]
            entry.update(
                id=report,
                title=f"Synthetic report {report}",
                pack=packs[report[:3]],
                owner=f"{report[:3].lower()}-owner@example.com",
                reviewers=["platform-owner@example.com"],
                priority="medium",
                regulatory=False,
            )

    edit_yaml(root / "inventory" / "plan.yaml", change)
    created = harness(root, "inventory", "plan", "--create").ok()
    assert created["skipped"] == [], created


def migration(root: Path, report: str) -> Path:
    """Folder of a migration."""
    found = sorted((root / "migrations").glob(f"{report}-*"))
    assert len(found) == 1, f"expected one folder for {report}, found {found}"
    return found[0]


# --- workbook files -------------------------------------------------------------------------------

MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DOC_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def sheet_part(package: zipfile.ZipFile, sheet: str) -> str:
    """The part name of a sheet, through `xl/workbook.xml` and its relationships."""
    book = fromstring(package.read("xl/workbook.xml"))
    rels = fromstring(package.read("xl/_rels/workbook.xml.rels"))
    targets = {rel.get("Id"): rel.get("Target", "") for rel in rels.iter(f"{REL_NS}Relationship")}
    for item in book.iter(f"{MAIN_NS}sheet"):
        if item.get("name") == sheet:
            target = targets[item.get(DOC_REL)].lstrip("/")
            return target if target.startswith("xl/") else f"xl/{target}"
    raise AssertionError(f"no sheet {sheet!r}")


def rewrite(source: Path, target: Path, changes: Mapping[str, Callable[[bytes], bytes]]) -> Path:
    """Copy a zip package with some parts changed; order and every other part stay."""
    out = io.BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for info in old.infolist():
            data = old.read(info)
            if info.filename in changes:
                data = changes[info.filename](data)
            new.writestr(info, data)
    target.write_bytes(out.getvalue())
    return target


def cell_value(xml: bytes, cell: str) -> str:
    """The `<v>` of a numeric cell in sheet XML."""
    found = re.findall(rf'<c r="{cell}"[^>]*><v>([^<]*)</v></c>'.encode(), xml)
    assert len(found) == 1, f"{cell} is not one numeric cell"
    return found[0].decode()


def set_cell(cell: str, value: str) -> Callable[[bytes], bytes]:
    """A change of one numeric cell of sheet XML."""

    def change(xml: bytes) -> bytes:
        new, count = re.subn(
            rf'(<c r="{cell}"[^>]*><v>)[^<]*(</v></c>)'.encode(),
            rb"\g<1>" + value.encode() + rb"\2",
            xml,
        )
        assert count == 1, f"{cell} is not one numeric cell"
        return new

    return change


def set_saved_on(day: str) -> Callable[[bytes], bytes]:
    """A change of `dcterms:modified` in `docProps/core.xml`."""

    def change(xml: bytes) -> bytes:
        new, count = re.subn(
            rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)",
            rb"\g<1>" + f"{day}T09:00:00Z".encode() + rb"\2",
            xml,
        )
        assert count == 1
        return new

    return change


def bundle(standalone: Mapping[str, Any], report: str) -> Any:
    """The bundle that `workbook extract` wrote for a report; fails when it did not."""
    done, data = standalone[report]
    assert done.code == 0, f"workbook extract of {report} gives {done.code}: {done.text}"
    assert data is not None, f"workbook extract of {report} wrote no {SLUGS[report]}.workbook.yaml"
    return data


# --- odd files, built from bytes ------------------------------------------------------------------

XLSB_MAIN = "application/vnd.ms-excel.sheet.binary.macroEnabled.main"
VBA_TYPE = "application/vnd.ms-office.vbaProject"
VBA_RELATION = "http://schemas.microsoft.com/office/2006/relationships/vbaProject"
FILEPASS = 0x002F


def xlsb_package(path: Path) -> Path:
    """A binary workbook: a zip whose main part is `xl/workbook.bin`."""
    types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/xl/workbook.bin" ContentType="{XLSB_MAIN}"/></Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="xl/workbook.bin" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/officeDocument"/></Relationships>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", types)
        package.writestr("_rels/.rels", rels)
        package.writestr("xl/workbook.bin", b"\x83\x01\x00\x84\x01\x00")  # BrtBeginBook, BrtEndBook
    return path


def encrypted_ooxml(path: Path) -> Path:
    """A password-protected OOXML workbook: a compound file with the two streams of MS-OFFCRYPTO."""
    from estate.workbooks.cfb import compound_file

    info = b"\x04\x00\x04\x00\x40\x00\x00\x00" + bytes(64)  # agile encryption, version 4.4
    package = (1024).to_bytes(8, "little") + bytes(range(256)) * 4
    path.write_bytes(compound_file({"EncryptionInfo": info, "EncryptedPackage": package}))
    return path


def xls_with_password(path: Path) -> Path:
    """ROAS.xls with a FILEPASS record (MS-XLS 2.4.117) right after the BOF of the globals."""
    import olefile

    from estate.workbooks.cfb import compound_file

    with olefile.OleFileIO(WORKBOOKS / "ROAS.xls") as ole:
        stream = ole.openstream("Workbook").read()
    size = int.from_bytes(stream[2:4], "little")
    body = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") * 2 + bytes(48)  # RC4
    record = FILEPASS.to_bytes(2, "little") + len(body).to_bytes(2, "little") + body
    path.write_bytes(compound_file({"Workbook": stream[: 4 + size] + record + stream[4 + size :]}))
    return path


def clean_xlsx(path: Path) -> Path:
    """A plain workbook written by openpyxl."""
    import openpyxl

    workbook = openpyxl.Workbook()
    workbook.worksheets[0].append(["Synthetic", 1])
    workbook.save(path)
    return path


def with_parts(
    source: Path,
    target: Path,
    parts: Mapping[str, bytes],
    changes: Mapping[str, Callable[[bytes], bytes]],
) -> Path:
    """Copy a package, change some parts and add others."""
    rewrite(source, target, changes)
    with zipfile.ZipFile(target, "a", zipfile.ZIP_DEFLATED) as package:
        for name, data in parts.items():
            package.writestr(name, data)
    return target


def insert_before(marker: str, text: str) -> Callable[[bytes], bytes]:
    """A change that inserts XML before the last `marker`."""

    def change(xml: bytes) -> bytes:
        decoded = xml.decode("utf-8")
        at = decoded.rindex(marker)
        return (decoded[:at] + text + decoded[at:]).encode("utf-8")

    return change
