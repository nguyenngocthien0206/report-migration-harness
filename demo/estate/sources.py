"""Sources outside the databases: daily ad spend files and the rows of the touchpoint API."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from estate.data import Estate, Row
from estate.files import LOCAL, csv_text, write_text

DROPS = LOCAL / "drops" / "adspend"
API_DATA = LOCAL / "legacy" / "touchpoints.json"
DROP_COLUMNS = ("spend_date", "campaign_code", "spend_usd", "impressions", "clicks")


def drop_files(estate: Estate) -> dict[Path, str]:
    """Return one CSV file per day, as the ad platforms deliver them."""
    codes = {row["CampaignID"]: row["CampaignCode"] for row in estate.rows("MktDB", "Campaign")}
    days: dict[Any, list[Row]] = defaultdict(list)
    for row in estate.rows("MktDB", "AdSpendDaily"):
        days[row["SpendDate"]].append(row)
    return {
        DROPS / f"adspend_{day.isoformat()}.csv": csv_text(
            DROP_COLUMNS,
            (
                (
                    day,
                    codes[row["CampaignID"]],
                    row["SpendUSD"],
                    row["Impressions"],
                    row["Clicks"],
                )
                for row in rows
            ),
        )
        for day, rows in sorted(days.items())
    }


def api_rows(estate: Estate) -> list[Row]:
    """Return touchpoints as the web analytics API shows them."""
    return [
        {
            "touchpoint_id": row["TouchpointID"],
            "visitor_id": row["VisitorID"],
            "campaign_id": row["CampaignID"],
            "channel_code": row["ChannelCode"],
            "touched_at": f"{row['TouchedAt'].isoformat()}+07:00",
        }
        for row in estate.rows("MktDB", "Touchpoint")
    ]


def write_api_rows(root: Path, rows: list[Row]) -> None:
    """Write the rows that the running API reads."""
    write_text(root / API_DATA, json.dumps(rows) + "\n")


def read_api_rows(root: Path) -> list[Row]:
    """Read the rows of the API."""
    rows: list[Row] = json.loads((root / API_DATA).read_text(encoding="utf-8"))
    return rows
