"""Checks: the standards, and the verification pipeline with its hints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.oracle import find_migration
from harness.core.standards import check_standards as check
from harness.core.verify import ORDER, parse_steps, run_verify
from harness.core.verify.scope import migration_files


@tool()
def check_standards(call: Call, migration: str | None = None) -> dict[str, Any]:
    """Check the rules of the organization, for the whole project or the files of one migration."""
    paths = []
    if migration is not None:
        manifest = find_migration(call.project, migration)
        paths = [call.root / path for path in migration_files(call.project, manifest)]
    report = check(call.root, paths, today=datetime.now(UTC).date(), env=call.environ)
    return {
        "status": "pass" if report.passed else "fail",
        "findings": [
            {
                "rule": item.finding.rule,
                "severity": item.finding.severity,
                "layer": item.layer,
                "location": item.finding.location,
                "message": item.finding.message,
                "hint": item.finding.hint,
                "waived_by": item.waived_by,
            }
            for item in report.findings
        ],
    }


@tool(writes=True)
def verify(call: Call, migration: str, steps: str | None = None) -> dict[str, Any]:
    """Build a migration in its sandbox and compare it with the legacy: the steps V1 to V14.

    Run it after each meaningful change and read the hints in order. `steps` limits the run, such
    as `V1-V7` or `V5,V9`. It writes the evidence, which nobody edits by hand.
    """
    chosen = ORDER if steps is None else parse_steps(steps)
    outcome = run_verify(call.root, migration, steps=chosen, environ=call.environ)
    evidence = outcome.evidence
    return {
        "migration": migration,
        "status": evidence["status"],
        "evidence": outcome.path,
        "steps": evidence["steps"],
        "parity": evidence["parity"],
        "reconciliation": evidence["reconciliation"],
    }
