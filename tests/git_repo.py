"""A temporary Git repository with the example project, for the tests of `oracle-protection`.

The user's own Git configuration is never read: no signing, no hooks, no aliases, fixed author.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

FOLDER = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{FOLDER}/migration.yaml"
BUNDLE = f"{FOLDER}/legacy/bundle.yaml"
LEGACY_SQL = f"{FOLDER}/legacy/vw_ExportMonthlyRevenue.sql"
WORKBOOK = f"{FOLDER}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml"
ANALYSIS = f"{FOLDER}/analysis.md"
EVIDENCE = f"{FOLDER}/evidence/summary.json"
SIGNOFF = f"{FOLDER}/signoffs/G4.yaml"
LEGACY = "catalog/contracts/legacy/legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml"
SYSTEM = "catalog/contracts/system/sys.sales.sales_order.odcs.yaml"
LANDING = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
INPUT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
TARGET = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
REFERENCE = "catalog/contracts/reference/ref.telco.recharge_channel_map.odcs.yaml"
INGEST = "ingestion/salesdb/sales_order.ingest.yaml"
STAGING = "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
MART = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
PIPELINE = "pipelines/retail_daily.pipeline.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"
REPORT = "reports/retail/monthly_net_revenue.report.yaml"
RECON_L2 = "reconciliations/retail/l2_monthly_net_revenue.recon.yaml"
RECON_L4 = "reconciliations/retail/finance_close.recon.yaml"
FIGURES = "reconciliations/control_figures/finance_close/2026-02.yaml"
REFDATA = "reference_data/telco/recharge_channel_map.refdata.yaml"
REFDATA_CSV = "reference_data/telco/recharge_channel_map.csv"
METRIC = "packs/retail-ecommerce/metrics/net_revenue.yaml"
FIXTURE = "packs/retail-ecommerce/metrics/fixtures/net_revenue/basic.yaml"
ROLES = "governance/roles.yaml"
WAIVERS = "standards/waivers.yaml"
# A space and a Vietnamese letter: Git quotes such a path in its normal output.
SOURCE = "inventory/sources/workbooks/Doanh thu theo tháng.xlsx"
EVAL_ANSWER = "evals/reference/RET-001/answer.yaml"

# Files the example project does not have, but the protection rules mention.
EXTRA = {
    SOURCE: b"PK\x03\x04 synthetic \x00\xff workbook\r\n",
    EVAL_ANSWER: b"answer: synthetic\n",
    "docs/SPEC.md": b"# Spec\n",
    "docs/DECISIONS.md": b"# Decisions\n",
}

# Set by Claude Code for the commands an agent runs. The tests act as a human unless they say so.
AGENT_VARIABLES = ("CLAUDE_CODE_CHILD_SESSION", "HARNESS_AGENT")
PRIVATE = ("GIT_", "HARNESS_", "CLAUDE_CODE_CHILD_SESSION")

NEXT = {"approved": "shadow", "shadow": "cut_over", "cut_over": "retired"}


def isolate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the code under test a clean Git and harness environment."""
    for name in list(os.environ):
        if name.startswith(PRIVATE):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")


def clean_env() -> dict[str, str]:
    """Return the environment without any setting of Git or the harness."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE)}
    return {**env, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}


def replace_once(path: Path, old: str, new: str) -> None:
    """Replace a text that occurs exactly once, and keep the line endings of the file."""
    text = path.read_bytes().decode("utf-8")
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    path.write_bytes(text.replace(old, new).encode("utf-8"))


def append_history(root: Path, to: str, extra: str = "") -> None:
    """Write a state change by hand: the status line and one more history entry."""
    path = root / MANIFEST
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    status = next(i for i, line in enumerate(lines) if line.startswith("status: "))
    last = max(i for i, line in enumerate(lines) if line.startswith("  - {from: "))
    before = lines[status].split()[1]
    lines[status] = f"status: {to}\n"
    entry = f'  - {{from: {before}, to: {to}, at: "2026-12-24T01:00:00Z", by: harness{extra}}}\n'
    lines.insert(last + 1, entry)
    path.write_text("".join(lines), encoding="utf-8")


def put_at_state(root: Path, state: str) -> None:
    """Move the example migration, which is `approved`, to another state of the main path."""
    path = root / MANIFEST
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    entries = [i for i, line in enumerate(lines) if line.startswith("  - {from: ")]
    last = next((i for i in entries if f" to: {state}," in lines[i]), None)
    if last is not None:
        dropped = {i for i in entries if i > last}
        kept = [line for i, line in enumerate(lines) if i not in dropped]
        text = "".join(f"status: {state}\n" if s.startswith("status: ") else s for s in kept)
        path.write_text(text, encoding="utf-8")
        return
    current = "approved"
    while current != state:
        current = NEXT[current]
        append_history(root, current)


@dataclass(frozen=True)
class GitRepo:
    """A repository whose approved base is `main` and whose work happens on branch `work`."""

    root: Path

    def git(self, *args: str) -> str:
        """Run Git and return its output."""
        when = "2026-12-24T00:00:00+00:00"
        env = {**clean_env(), "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        options = ("commit.gpgsign=false", "user.name=Test", "user.email=test@example.com")
        config = [part for option in options for part in ("-c", option)]
        result = subprocess.run(
            ["git", *config, *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, f"git {' '.join(args)}: {result.stderr}"
        return result.stdout

    def commit(self) -> None:
        """Commit everything in the working tree, ignored files excepted."""
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def commit_to_base(self) -> None:
        """Commit everything and make it the approved base."""
        self.commit()
        self.git("branch", "-f", "main", "HEAD")

    def edit(self, file: str, old: str, new: str) -> None:
        """Replace a text that occurs once."""
        replace_once(self.root / file, old, new)

    def append(self, file: str, data: bytes = b"# changed\n") -> None:
        """Change a file by adding a line."""
        path = self.root / file
        path.write_bytes(path.read_bytes() + data)

    def write(self, file: str, text: str) -> None:
        """Write a file and the folders above it."""
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@dataclass
class Bases:
    """Builds one repository per state and hands out copies."""

    examples: Path
    folder: Path
    built: dict[str, Path] = field(default_factory=dict)

    def copy(self, state: str, target: Path) -> GitRepo:
        """Return a fresh repository whose base has the example migration in this state."""
        if state not in self.built:
            self.built[state] = self._build(state)
        return GitRepo(Path(shutil.copytree(self.built[state], target, symlinks=True)))

    def _build(self, state: str) -> Path:
        root = Path(shutil.copytree(self.examples, self.folder / state))
        for file, data in EXTRA.items():
            (root / file).parent.mkdir(parents=True, exist_ok=True)
            (root / file).write_bytes(data)
        put_at_state(root, state)
        repo = GitRepo(root)
        repo.git("init", "-q", "-b", "main", "--template=")
        repo.commit()
        repo.git("checkout", "-q", "-b", "work")
        return root
