"""V12 docs: every section of the analysis says something, and what is built is described (SPEC 11).

DOC-001 and the contract rules ask in V1 that the headings and most descriptions exist. V12 looks at
the migration as a whole: a heading without a text below, or a column nobody describes, fails it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from harness.core.project import Artifact, Project
from harness.core.standards.layers import effective_rules
from harness.core.standards.registry import text
from harness.core.standards.rules.text_rules import FENCE, HEADING
from harness.core.verify.scope import migration_files, transform_files
from harness.core.verify.steps import StepResult
from harness.errors import ConfigError
from harness.interfaces import Finding

RULE = "DOC-001"  # its parameter `sections` lists what an analysis needs
DESCRIBED = tuple(f"catalog/contracts/{kind}/" for kind in ("input", "landing", "target"))
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
PLACEHOLDER = re.compile(r"\W*(todo|tbd|fixme|to be (done|written))?\W*", re.IGNORECASE)
ANALYSIS_HINT = "Write what you found. If there is nothing, say `none found` and how you looked."
DESCRIPTION_HINT = "Say what the value means, with its unit or currency."


def docs_step(project: Project, manifest: Artifact) -> StepResult:
    """Run V12 on the files of a migration."""
    step = StepResult("V12")
    step.extend(list(_analysis(project, manifest)))
    step.extend(list(_descriptions(project, manifest)))
    return step


def _analysis(project: Project, manifest: Artifact) -> Iterator[Finding]:
    file = f"{manifest.folder}/analysis.md"
    if not project.has_file(file):
        yield _finding("V12/analysis", f"`{file}` is missing.", ANALYSIS_HINT, manifest.path)
        return
    found = sections((project.root / file).read_text(encoding="utf-8"))
    for name in _required(project):
        body = found.get(name.lower())
        if body is None:
            message = f"The analysis has no section `{name}`."
            yield _finding("V12/analysis", message, ANALYSIS_HINT, file)
        elif is_empty(body):
            message = f"The section `{name}` of the analysis is empty."
            yield _finding("V12/analysis", message, ANALYSIS_HINT, file)


def _required(project: Project) -> list[str]:
    rule = effective_rules(project).get(RULE)
    names = rule.rule.params.get("sections") if rule is not None else None
    if not isinstance(names, list) or not names:
        raise ConfigError(f"The rule {RULE} names no `sections`, so V12 cannot check the analysis.")
    return [str(name) for name in names]


def sections(document: str) -> dict[str, str]:
    """Return the text below each `##` heading, by the heading in lower case."""
    found: dict[str, list[str]] = {}
    lines: list[str] | None = None
    fenced = False
    for line in COMMENT.sub("", document).splitlines():
        if FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else HEADING.match(line)
        if heading and len(heading.group(1)) <= 2:
            title = heading.group(2).lower()
            lines = found.setdefault(title, []) if len(heading.group(1)) == 2 else None
        elif heading is None and lines is not None:  # a `###` alone is no content
            lines.append(line)
    return {title: "\n".join(body) for title, body in found.items()}


def is_empty(body: str) -> bool:
    """Tell whether a text says nothing: blank, or placeholders only."""
    return all(PLACEHOLDER.fullmatch(line) for line in body.splitlines())


def _descriptions(project: Project, manifest: Artifact) -> Iterator[Finding]:
    for path in migration_files(project, manifest):
        artifact = project.artifacts.get(path)
        if artifact is not None and path.startswith(DESCRIBED):
            yield from _contract(artifact)
    for path in transform_files(project, manifest):
        spec = project.artifacts[path]
        if is_empty(text(spec.data.get("description"))):
            message = f"The transform `{spec.data.get('id')}` has no description."
            yield _finding("V12/description", message, "Say what the relation holds.", path)


def _contract(contract: Artifact) -> Iterator[Finding]:
    name = contract.data.get("id") or contract.path
    described = contract.data.get("description")
    purpose = described.get("purpose") if isinstance(described, dict) else None
    if is_empty(text(purpose)):
        message = f"The contract `{name}` has no `description.purpose`."
        yield _finding("V12/description", message, "Say what the data is for.", contract.path)
    for item in contract.data.get("schema") or []:
        for prop in (item.get("properties") or []) if isinstance(item, dict) else []:
            if isinstance(prop, dict) and is_empty(text(prop.get("description"))):
                message = f"The column `{prop.get('name')}` of `{name}` has no description."
                yield _finding("V12/description", message, DESCRIPTION_HINT, contract.path)


def _finding(rule: str, message: str, hint: str, location: str) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=location)
