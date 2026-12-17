"""`harness lint`: integrity of neutral artifacts (SPEC 11, step V2) and NEU-001."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from harness.core.lint.contracts import check_standard_document
from harness.core.lint.findings import at_line
from harness.core.lint.layout import check_layout, misplaced
from harness.core.lint.oracle import check_oracle
from harness.core.lint.references import check_references
from harness.core.lint.relations import check_relations
from harness.core.lint.schema import STANDARD_SCHEMAS, check_schema
from harness.core.lint.tool_syntax import check_tool_syntax
from harness.core.project import Artifact, Project
from harness.errors import ConfigError
from harness.interfaces import Finding

__all__ = ["LintReport", "check_artifact", "lint"]


YAML_HINT = "Text with `: `, ` #`, or a comma or quote inside braces needs quotes around it."


@dataclass(frozen=True, slots=True)
class LintReport:
    """What was checked and what was found."""

    root: Path
    checked: tuple[str, ...]
    not_checked: tuple[str, ...]
    findings: tuple[Finding, ...]

    @property
    def passed(self) -> bool:
        """Tell whether there is no error."""
        return not any(finding.severity == "error" for finding in self.findings)


def lint(root: Path, paths: Sequence[Path] = ()) -> LintReport:
    """Check the project, or some files of it. References always see the whole project."""
    root = Path(os.path.realpath(root))
    project = Project.load(root)
    chosen = [_relative(root, path) for path in paths]

    def selected(path: str) -> bool:
        return not chosen or any(
            item in (".", path) or path.startswith(f"{item}/") for item in chosen
        )

    checked = tuple(path for path in project.artifacts if selected(path))
    not_checked = tuple(path for path in project.unchecked if selected(path))
    unknown = [path for path in project.unknown if selected(path)]
    if not (checked or not_checked or unknown):
        where = ", ".join(map(str, paths)) or root
        raise ConfigError(f"No harness artifact found in {where}. The layout is in SPEC 4.1.")
    findings = [misplaced(path) for path in unknown]
    for path in checked:
        findings.extend(check_artifact(project, project.artifacts[path]))
    return LintReport(root, checked, not_checked, tuple(sorted(findings, key=_position)))


def _relative(root: Path, path: Path) -> str:
    if not path.exists():
        raise ConfigError(f"{path} does not exist.")
    real = Path(os.path.realpath(path))
    if not real.is_relative_to(root):
        raise ConfigError(f"{path} is outside the project {root}.")
    return real.relative_to(root).as_posix()


def _position(finding: Finding) -> tuple[str, int, str, str]:
    path, _, line = finding.location.rpartition(":")
    if not line.isdigit():
        path, line = finding.location, "0"
    return path, int(line), finding.rule, finding.message


def check_artifact(project: Project, artifact: Artifact) -> list[Finding]:
    """Return every finding of one artifact. The project resolves its references."""
    if artifact.error is not None:
        error = artifact.error
        hint = YAML_HINT if str(error).startswith("Invalid YAML") else ""
        return [at_line(artifact.path, error.line, "V2/syntax", str(error), hint)]
    tool_syntax = list(check_tool_syntax(artifact))
    if artifact.kind == "canonical_sql":
        return tool_syntax
    return list(dict.fromkeys([*tool_syntax, *_document_findings(project, artifact)]))


def _document_findings(project: Project, artifact: Artifact) -> Iterator[Finding]:
    yield from check_schema(artifact)
    if artifact.kind in STANDARD_SCHEMAS:
        yield from check_standard_document(artifact)
    yield from check_layout(artifact)
    yield from check_references(project, artifact)
    yield from check_relations(project, artifact)
    if artifact.kind == "manifest":
        yield from check_oracle(project, artifact)
