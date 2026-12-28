"""Saves a workbook so that the same content always gives the same bytes.

openpyxl writes the time of saving into the properties and into every member of the package, and has
no switch for it (`docs/REFERENCES.md`, "Report layer").
"""

from __future__ import annotations

import datetime as dt
import io
import re
import zipfile

from openpyxl import Workbook

MOMENT = dt.datetime(2000, 1, 1)
ZIP_MOMENT = (2000, 1, 1, 0, 0, 0)
MODIFIED = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:)")
CORE = "docProps/core.xml"


def content(book: Workbook) -> bytes:
    """Return the bytes of the workbook, without the time it was saved."""
    saved = io.BytesIO()
    book.save(saved)
    out = io.BytesIO()
    stamp = MOMENT.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    with (
        zipfile.ZipFile(saved) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            data = source.read(item)
            if item.filename == CORE:
                data = MODIFIED.sub(rb"\g<1>" + stamp + rb"\g<2>", data)
            info = zipfile.ZipInfo(item.filename, ZIP_MOMENT)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            info.create_system = 3  # the same on every machine
            target.writestr(info, data)
    return out.getvalue()
