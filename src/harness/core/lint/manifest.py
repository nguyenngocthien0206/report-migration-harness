"""References of a migration manifest that need more than one field or file (SPEC 5.3, 34.2, 39)."""

from __future__ import annotations

import re
from collections.abc import Iterator

from harness.core.lint.references import among, missing, missing_file
from harness.core.project import Artifact, Project, find, texts
from harness.interfaces import Finding

METRIC = re.compile(r"[a-z0-9-]+/[a-z0-9_]+@\d+")
# First part of a `target_ref` -> what it names. Other texts are free.
TARGETS = {
    "in": "in contract",
    "mart": "mart contract",
    "ref": "ref contract",
    "rpt": "report",
    "tr": "transform",
}


def check_manifest(project: Project, manifest: Artifact) -> Iterator[Finding]:
    """Check files, ports and the presentation targets of a migration."""
    for field in ("ingestion", "transforms", "reports", "deliveries"):
        for path, value in find(manifest.data, f"{field}.*"):
            yield from missing_file(project, manifest, path, value, "")
    for pattern in (
        "legacy.bundle",
        "legacy.workbooks.*",
        "legacy.oracle.emulation",
        "legacy.oracle.snapshot",
        "history.*.signoff",
    ):
        for path, value in find(manifest.data, pattern):
            yield from missing_file(project, manifest, path, value, manifest.folder)
    for name in texts(manifest.data, "target.product"):
        product = project.by_id("product").get(name)
        if product:
            inputs = set(texts(product.data, "inputPorts.*.contractId"))
            outputs = set(texts(product.data, "outputPorts.*.contractId"))
            what = f"input port of `{name}` for"
            for path, value in find(manifest.data, "target.inputs.*"):
                yield from among(manifest, path, value, inputs, what, "PRD-003")
            for path, value in find(manifest.data, "target.contract"):
                yield from among(manifest, path, value, outputs, f"output port of `{name}` for")
    for path, value in find(manifest.data, "presentation.*.target_ref"):
        if isinstance(value, str) and METRIC.fullmatch(value):
            yield from missing(project, manifest, path, value, "metric")
        elif isinstance(value, str) and " " not in value:
            name, _, part = value.partition("#")
            kind = TARGETS.get(name.partition(".")[0]) if "." in name else None
            if kind:
                yield from missing(project, manifest, path, name, kind)
            report = project.by_id("report").get(name)
            if part and report:
                pages = set(texts(report.data, "pages.*.name"))
                yield from among(manifest, path, part, pages, f"page of `{name}` called")
    for name in texts(manifest.data, "target.contract"):
        contract = project.by_id("contract").get(name)
        columns = set(texts(contract.data, "schema.*.properties.*.name")) if contract else set()
        for pattern in ("parity.keys.*", "parity.attributes.*", "parity.measures.*.column"):
            for path, value in find(manifest.data, pattern) if columns else ():
                yield from among(manifest, path, value, columns, f"column of `{name}` called")
    personas = set(texts(manifest.data, "security.personas.*.name"))
    for path, name in find(manifest.data, "uat.cases.*.persona"):
        yield from among(manifest, path, name, personas, "persona")
