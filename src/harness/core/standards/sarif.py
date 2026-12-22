"""SARIF 2.1.0 output of `harness standards check`, for code scanning (SPEC 19, `standards.yml`).

Paths are relative to `%SRCROOT%`, the top of the repository, which is how GitHub resolves them.

Field names follow the OASIS SARIF 2.1.0 standard; sources in docs/REFERENCES.md.
"""

from __future__ import annotations

from typing import Any

from harness import __version__
from harness.core.standards.engine import StandardsFinding, StandardsReport

SCHEMA = (
    "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
)
VERSION = "2.1.0"
TOOL = "harness-standards"
SRCROOT = "%SRCROOT%"
LEVELS = {"error": "error", "warning": "warning", "info": "note"}


def to_sarif(report: StandardsReport, prefix: str = "") -> dict[str, Any]:
    """Return one SARIF log with one run: the rules of every layer and the findings.

    `prefix` is the project folder inside the repository, so that paths resolve from its top.
    """
    rules = [_rule_entry(rule_id, report) for rule_id in report.rules]
    known = {entry["id"] for entry in rules}
    for item in report.findings:
        rule_id = item.finding.rule
        if rule_id not in known:  # V2 integrity findings of `lint`
            known.add(rule_id)
            rules.append(_plain_rule(rule_id))
    index = {entry["id"]: position for position, entry in enumerate(rules)}
    return {
        "$schema": SCHEMA,
        "version": VERSION,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": TOOL,
                        "semanticVersion": __version__,
                        "rules": rules,
                    }
                },
                "results": [_result(item, index, prefix) for item in report.findings],
            }
        ],
    }


def _rule_entry(rule_id: str, report: StandardsReport) -> dict[str, Any]:
    effective = report.rules[rule_id]
    rule = effective.rule
    return {
        "id": rule_id,
        "name": rule_id.replace("-", ""),
        "shortDescription": {"text": rule.title},
        "fullDescription": {"text": rule.rationale},
        "help": {"text": rule.fix_hint},
        "defaultConfiguration": {"level": LEVELS[rule.severity]},
        "properties": {"layer": effective.layer, "checked_by": effective.checked_by},
    }


def _plain_rule(rule_id: str) -> dict[str, Any]:
    return {
        "id": rule_id,
        "name": rule_id.replace("/", "").replace("-", ""),
        "shortDescription": {"text": f"Integrity check {rule_id} (SPEC 11, V2)."},
        "fullDescription": {
            "text": "Schemas, places, references and oracle hashes (harness lint)."
        },
        "help": {"text": "Run `harness lint` and follow its hint."},
        "defaultConfiguration": {"level": "error"},
        "properties": {"layer": "core", "checked_by": "harness lint"},
    }


def _result(item: StandardsFinding, index: dict[str, int], prefix: str) -> dict[str, Any]:
    finding = item.finding
    path, _, line = finding.location.rpartition(":")
    if not line.isdigit():
        path, line = finding.location, ""
    uri = f"{prefix}{path}"
    physical: dict[str, Any] = {"artifactLocation": {"uri": uri, "uriBaseId": SRCROOT}}
    if line:
        physical["region"] = {"startLine": int(line)}
    result: dict[str, Any] = {
        "ruleId": finding.rule,
        "ruleIndex": index[finding.rule],
        # GitHub code scanning ignores `suppressions`, so a waived finding is only a note there.
        "level": "note" if item.waived_by else LEVELS[finding.severity],
        "message": {"text": f"{finding.message} {finding.hint}".strip()},
        "locations": [{"physicalLocation": physical}],
        "properties": {"layer": item.layer},
    }
    if item.waived_by:
        result["suppressions"] = [
            {"kind": "external", "status": "accepted", "justification": f"waiver {item.waived_by}"}
        ]
    return result
