"""The bundle name of a workbook file (SPEC 5.4.1: `legacy/workbooks/<name>.workbook.yaml`)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePath

SUFFIXES = (".xlsx", ".xlsm", ".xls", ".xlsb")
FOLDER = "legacy/workbooks"


def slug_of(name: str) -> str:
    """Return the bundle name of a workbook file: no accents, lower case, `_` between words."""
    stem = PurePath(name).name
    for suffix in SUFFIXES:
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    plain = unicodedata.normalize("NFKD", stem.replace("đ", "d").replace("Đ", "D"))
    ascii_text = plain.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_") or "workbook"


def bundle_path(file: str) -> str:
    """Return where the bundle of a workbook file goes, relative to the migration folder."""
    return f"{FOLDER}/{slug_of(file)}.workbook.yaml"
