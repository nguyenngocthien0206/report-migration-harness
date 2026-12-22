"""Convert a BIFF8 `.xls` workbook to `.xlsx` with LibreOffice headless (D-040, SPEC 5.4.1).

LibreOffice runs with a new profile in a temporary folder, so no setting of the person who runs
the harness applies. Its defaults let imported VBA run, so the profile turns macros off first:
macro execution disabled, the highest macro security, and VBA neither loaded nor executable.
Flags and settings: `docs/REFERENCES.md`, "LibreOffice headless conversion" (Q-069).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from harness.core.oracle import file_digest
from harness.errors import CheckFailedError, InfrastructureError

TIMEOUT = 120
CONVERTER = "LibreOffice"
FILTER = "xlsx:Calc MS Excel 2007 XML"
NO_MACROS = (
    ("/org.openoffice.Office.Common/Security/Scripting", "DisableMacrosExecution", "true"),
    ("/org.openoffice.Office.Common/Security/Scripting", "MacroSecurityLevel", "3"),
    ("/org.openoffice.Office.Calc/Filter/Import/VBA", "Load", "false"),
    ("/org.openoffice.Office.Calc/Filter/Import/VBA", "Executable", "false"),
)
_VERSION = re.compile(r"LibreOffice\s+(\S+)")


@dataclass(frozen=True, slots=True)
class Converted:
    """The `.xlsx` copy of a workbook, and how it was made."""

    path: Path
    converter: str
    converter_version: str
    sha256: str


def soffice() -> str:
    """Return the LibreOffice program, or say how to get it."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found is None:
        raise InfrastructureError(
            "LibreOffice (`soffice`) is not installed, so `.xls` workbooks cannot be read. "
            "Install it (on Ubuntu: `sudo apt install libreoffice-calc-nogui`) and run again."
        )
    return found


def version(program: str) -> str:
    """Return the version that `soffice --version` prints."""
    try:
        done = subprocess.run(  # noqa: S603  # a fixed program and fixed flags
            [program, "--version"], capture_output=True, text=True, timeout=TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise InfrastructureError(f"`{program} --version` did not run: {error}.") from error
    found = _VERSION.search(done.stdout)
    return found[1] if found else done.stdout.strip() or "unknown"


def settings() -> str:
    """Return `registrymodifications.xcu` that turns every macro off."""
    items = "".join(
        f'<item oor:path="{path}"><prop oor:name="{name}" oor:op="fuse">'
        f"<value>{value}</value></prop></item>\n"
        for path, name, value in NO_MACROS
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
        'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        f"{items}</oor:items>\n"
    )


def convert(original: Path, work: Path) -> Converted:
    """Write `<work>/<stem>.xlsx` from the `.xls` file and return it."""
    program = soffice()
    profile = work / "profile"
    (profile / "user").mkdir(parents=True, exist_ok=True)
    (profile / "user" / "registrymodifications.xcu").write_text(settings(), encoding="utf-8")
    out = work / "out"
    out.mkdir(parents=True, exist_ok=True)
    copy = work / f"input{original.suffix.lower()}"
    shutil.copyfile(original, copy)  # LibreOffice never sees the folder of the original
    command = [
        program,
        f"-env:UserInstallation={profile.resolve().as_uri()}",
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--nodefault",
        "--nologo",
        "--convert-to",
        FILTER,
        "--outdir",
        str(out),
        str(copy),
    ]
    try:
        done = subprocess.run(  # noqa: S603  # a fixed program and fixed flags
            command, capture_output=True, text=True, timeout=TIMEOUT, check=False, cwd=work
        )
    except subprocess.TimeoutExpired as error:
        raise InfrastructureError(
            f"LibreOffice did not convert {original.name} within {TIMEOUT} seconds."
        ) from error
    except OSError as error:
        raise InfrastructureError(f"LibreOffice did not start: {error}.") from error
    result = out / f"{copy.stem}.xlsx"
    if done.returncode != 0 or not result.is_file():
        detail = (done.stderr or done.stdout).strip()[-500:]
        raise CheckFailedError(f"LibreOffice could not convert {original.name}: {detail}")
    return Converted(result, CONVERTER, version(program), file_digest(result))
