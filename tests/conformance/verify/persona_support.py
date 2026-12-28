"""RET-001 with a stored procedure that has a region parameter, for the persona tests of V10.

No demo report has row-level security. Here the export object becomes a synthetic PROCEDURE that
returns the rows of the regions a user may see. The cases ask for every region (`%`), so V1 to V9
give the same numbers as the view. A persona narrows the parameter.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

import duckdb
from estate_project import Project
from verify_support import FOLDER, MANIFEST, TARGET, mart_in

PROCEDURE = "usp_ExportMonthlyRevenueByRegion"
PROCEDURE_SQL = """-- Synthetic legacy export procedure (test). `%` returns every region.
CREATE PROCEDURE dbo.usp_ExportMonthlyRevenueByRegion
    @Region varchar(3)
AS
SELECT
    CONVERT(char(7), o.OrderDate, 120)      AS ReportMonth,
    RTRIM(o.RegionCode)                     AS Region,
    SUM(o.AmountVND / 1.1)                  AS NetRevenueRaw,
    COUNT(*)                                AS OrderCount
FROM dbo.SalesOrder AS o WITH (NOLOCK)
WHERE o.Status <> 'C'
  AND o.IsDeleted = 0
  AND RTRIM(o.RegionCode) LIKE @Region
GROUP BY CONVERT(char(7), o.OrderDate, 120), RTRIM(o.RegionCode);
"""

type Persona = dict[str, Any]


def persona(name: str, region: str, target_filter: str | None) -> Persona:
    """A user whose legacy report shows one region."""
    found: Persona = {"name": name, "params": {"Region": region}}
    return found if target_filter is None else {**found, "target_filter": target_filter}


HANOI = persona("hanoi_manager", "HN", "region = 'HN'")
WRONG_REGION = persona("wrong_region", "HN", "region = 'HCM'")
NO_FILTER = persona("no_filter", "HN", None)
NOBODY = persona("nobody", "XX", "region = 'XX'")


def with_personas(project: Project, personas: Sequence[Persona]) -> None:
    """Only the `security` block, on the view of the repository."""

    def change(data: Any) -> None:
        data["security"] = {"personas": [dict(item) for item in personas]}

    project.edit(MANIFEST, change)


def as_procedure(project: Project, personas: Sequence[Persona]) -> None:
    """Replace the view of RET-001 by the procedure, and name the personas."""
    text = PROCEDURE_SQL.encode()
    (project.root / FOLDER / f"legacy/{PROCEDURE}.sql").write_bytes(text)

    def bundle(data: Any) -> None:
        data["object"].update(
            name=PROCEDURE,
            type="procedure",
            definition_file=f"legacy/{PROCEDURE}.sql",
            definition_sha256=hashlib.sha256(text).hexdigest(),
        )
        data["parameters"] = [{"name": "@Region", "type": "varchar(3)"}]

    def manifest(data: Any) -> None:
        data["legacy"]["object"] = f"SalesDB.dbo.{PROCEDURE}"
        for case in data["parity"]["cases"]:
            case["legacy_params"] = {"Region": "%"}

    project.edit(f"{FOLDER}/legacy/bundle.yaml", bundle)
    project.edit(MANIFEST, manifest)
    with_personas(project, personas)


def mart_values(project: Project, column: str) -> set[str]:
    """The distinct values of one column of the mart that verify built, as whole numbers."""
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        rows = connection.execute(
            f"select distinct cast({column} as bigint) from {mart_in('plain_sql')}"  # noqa: S608
        ).fetchall()
    return {str(row[0]) for row in rows}


def text_of(step: Mapping[str, Any]) -> str:
    """Everything that a step tells the reader, digits without separators."""
    texts = [f"{f['message']} {f['hint']} {f['location']}" for f in step["findings"]]
    return " ".join([*texts, step.get("note") or ""]).replace(",", "").replace("_", "")
