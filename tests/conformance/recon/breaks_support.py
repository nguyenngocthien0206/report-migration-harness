"""A small project whose breaks cost no load and no build: two tables written by hand."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from estate_project import Project  # noqa: E402
from recon_support import MART, STAGING, STORE, execute, recon_project  # noqa: E402
from signoff_support import (  # noqa: E402
    SOLO_EMAIL,
    SOLO_PRINCIPALS,
    SOLO_ROLES,
    Run,
    harness,
)

RECON = "rec.l2.retail.tiny"
RECON_FILE = "reconciliations/retail/tiny.recon.yaml"
SPEC = f"""\
id: {RECON}
level: L2
description: Synthetic tie-out of two small tables.
owner: retail-owner@example.com
severity: critical
left: {{ref: in.sales.orders}}
right: {{ref: mart.retail.monthly_net_revenue}}
grain: [report_month]
left_grain_expr: {{report_month: "format_year_month(order_date)"}}
counts: false
measures:
  - {{name: gross, left_expr: "sum(gross_amount)", right_expr: "sum(net_revenue)"}}
  - {{name: orders, left_expr: "count(*)", right_expr: "sum(order_count)"}}
"""
GROSS = '  - {name: gross, left_expr: "sum(gross_amount)", right_expr: "sum(net_revenue)"}\n'
ORDERS = '  - {name: orders, left_expr: "count(*)", right_expr: "sum(order_count)"}\n'
POLICY = "governance/policies/change.yaml"
CHANGE_POLICY = """\
owner: governance@example.com
review_date: "2027-12-17"
semver: {breaking: major, additive: minor, fix: patch}
deprecation_days: 90
consumer_notice_days: 30
break_sla_hours: {critical: 4, high: 24, medium: 72, low: 168}
freeze_windows: []
slo_defaults: {freshness: 0.99, successful_build: 0.98, quality_pass_rate: 0.99}
"""
LONG_AGO = "2020-01-01T00:00:00Z"
ACCEPT = ("--status", "accepted", "--role", "data_owner", "--resolution", "Known. Synthetic.")


def tiny_project(folder: Path) -> Path:
    """Two orders in January, one in February, and a mart that agrees."""
    project = recon_project(folder, estate=False)
    execute(
        project,
        f"create schema {STAGING.partition('.')[0]}",
        f"create schema {MART.partition('.')[0]}",
        f"create table {STAGING} as select * from (values"  # noqa: S608
        " (1, timestamp '2026-01-05 03:00', date '2026-01-05', 'HN', 1, 100::decimal(18,2),"
        "  'fulfilled', false),"
        " (2, timestamp '2026-01-06 03:00', date '2026-01-06', 'HN', 1, 200::decimal(18,2),"
        "  'fulfilled', false),"
        " (3, timestamp '2026-02-06 03:00', date '2026-02-06', 'HN', 1, 400::decimal(18,2),"
        "  'fulfilled', false)) t(order_id, ordered_at, order_date, region_code, customer_id,"
        " gross_amount, order_status, is_deleted)",
        f"create table {MART} as select * from (values"  # noqa: S608
        " ('2026-01', 'HN', 300::decimal(18,0), 2::bigint),"
        " ('2026-02', 'HN', 400::decimal(18,0), 1::bigint))"
        " t(report_month, region, net_revenue, order_count)",
    )
    root = project.root
    files = {
        RECON_FILE: SPEC,
        POLICY: CHANGE_POLICY,
        "governance/roles.yaml": SOLO_ROLES,
        "governance/principals.yaml": SOLO_PRINCIPALS,
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


def january(root: Path, off: int) -> dict[str, Any]:
    """Set how far the January total of the mart is off, run the recon, return its breaks."""
    statement = f"update {MART} set net_revenue = {300 + off} where report_month = '2026-01'"  # noqa: S608
    execute(Project(root), statement)
    run = harness(root, "recon", "run", "--id", RECON, code=1 if off else 0)
    found: dict[str, Any] = run.data["breaks"]
    return found


def records(root: Path) -> list[dict[str, Any]]:
    path = root / STORE
    return (
        [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        if path.is_file()
        else []
    )


def opened(root: Path, off: int = 10) -> str:
    """A January break of `gross`."""
    (name,) = january(root, off)["opened"]
    return str(name)


def current(root: Path, name: str) -> dict[str, Any]:
    """The record as the CLI shows it."""
    found: dict[str, Any] = harness(root, "breaks", "show", name).data["break"]
    return found


def update(root: Path, name: str, *args: str, code: int = 0, **more: Any) -> Run:
    return harness(root, "breaks", "update", name, *args, "--by", SOLO_EMAIL, code=code, **more)


def listed(root: Path, *args: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = harness(root, "breaks", "list", *args).data["breaks"]
    return found


def append(root: Path, name: str, **changes: Any) -> None:
    """Add a record by hand: the last one of the break with other values."""
    last = [record for record in records(root) if record["id"] == name][-1]
    unknown = set(changes) - set(last)
    assert not unknown, unknown
    with (root / STORE).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(last | changes) + "\n")


def opened_long_ago(root: Path, name: str, **changes: Any) -> None:
    """Let the current opening of a break be years old."""
    last = [record for record in records(root) if record["id"] == name][-1]
    old = {key: LONG_AGO for key in ("first_seen", "opened_at") if key in last}
    append(root, name, **old, **changes)


def moment(text: str) -> dt.datetime:
    found = dt.datetime.fromisoformat(text)
    assert found.tzinfo is not None, text
    return found


def spec_with(*changes: tuple[str, str], name: str = RECON) -> str:
    """The recon of the small project with other text. Every text must be there once."""
    text = SPEC
    for old, new in (*changes, (f"id: {RECON}\n", f"id: {name}\n")):
        assert text.count(old) == 1, (old, text.count(old))
        text = text.replace(old, new)
    return text


def write(root: Path, file: str, text: str) -> None:
    path = root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_tiny(root: Path, code: int) -> dict[str, Any]:
    """Run the recon of the small project and return it. Its breaks are under `changes`."""
    data = harness(root, "recon", "run", "--id", RECON, code=code).data
    (found,) = data["recons"]
    result: dict[str, Any] = {**found, "changes": data["breaks"]}
    return result


def staging(root: Path, select: str) -> None:
    """Replace the staging table. `{old}` is the one that was there."""
    execute(
        Project(root),
        f"create temp table old_staging as select * from {STAGING}",  # noqa: S608
        f"drop table {STAGING}",
        f"create table {STAGING} as {select.format(old='old_staging')}",
    )
