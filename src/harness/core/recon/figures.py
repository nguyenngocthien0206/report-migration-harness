"""Control figures: the business gives them and the data owner signs them (SPEC 25.3)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import PurePosixPath

from pydantic import ValidationError

from harness.core.artifacts.governance import Signoff
from harness.core.artifacts.operations import ControlFigures
from harness.core.governance.evidence import GATE_STATE, digest
from harness.core.governance.gate import project_judge
from harness.core.governance.rules import approving
from harness.core.project import Artifact, Project
from harness.errors import CheckFailedError, ConfigError

FOLDER = "reconciliations/control_figures/"
ROLE = "data_owner"
GATES = tuple(gate for gate in GATE_STATE if gate != "G1")  # G2 or later


def read_figures(project: Project, path: str) -> ControlFigures:
    """Return a control figure file, or explain why it cannot be used."""
    found = project.artifacts.get(path)
    if found is None or found.kind != "control_figure":
        raise ConfigError(f"There is no control figure file `{path}`.")
    try:
        return ControlFigures.model_validate(found.data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not valid. Run: harness lint") from error


def record_of(project: Project, figures: Artifact) -> tuple[str, Artifact | None, str]:
    """Return the path of the record that signs figures, the record and its gate."""
    path = str(figures.data.get("sign_off") or "")
    return path, project.artifacts.get(path), PurePosixPath(path).stem


def coverage_problem(project: Project, figures: Artifact) -> str | None:
    """Return why no record covers the figures as they are, None when one does.

    It reads files only. Whether the approval itself counts is what `check_signed` judges.
    """
    path, artifact, gate = record_of(project, figures)
    if artifact is None:
        return f"the sign-off record `{path}` does not exist"
    if gate not in GATES:
        return f"`{path}` is no record of {GATES[0]} or a later gate"
    try:
        record = Signoff.model_validate(artifact.data)
    except ValidationError:
        return f"`{path}` is no valid sign-off record"
    seen = {
        evidence.sha256
        for approval in approving(record)
        if approval.role == ROLE
        for evidence in approval.evidence
        if evidence.path == figures.path
    }
    if not seen:
        return f"no `{ROLE}` approved it in `{path}`"
    if digest(project, figures.path) not in seen:
        return f"it changed after the `{ROLE}` approved it in `{path}`"
    return None


def check_signed(project: Project, path: str, environ: Mapping[str, str]) -> None:
    """Refuse figures that no valid sign-off of the data owner covers."""
    figures = project.artifacts[path]
    problem = coverage_problem(project, figures)
    if problem is None:
        problem = "; ".join(_record_problems(project, figures, environ))
    if problem:
        raise CheckFailedError(
            f"The control figure `{path}` does not count: {problem.rstrip('.')}. The "
            f"{ROLE} signs it with {GATES[0]} or a later gate."
        )


def _record_problems(
    project: Project, figures: Artifact, environ: Mapping[str, str]
) -> Iterator[str]:
    path, _, gate = record_of(project, figures)
    folder = path.rpartition("/signoffs/")[0]
    manifest = project.artifacts.get(f"{folder}/migration.yaml")
    if manifest is None:
        yield f"`{path}` belongs to no migration"
        return
    verdict = project_judge(project, environ, datetime.now(UTC)).verdict(manifest, gate)
    if verdict is None or not verdict.valid:
        reasons = " ".join(verdict.problems) if verdict else ""
        yield f"the sign-off `{path}` is not valid. {reasons}"


type FigureRow = dict[str, object]


def rows_of(figures: ControlFigures, measure: str) -> list[FigureRow]:
    """Return the figures of one measure as rows: the grain, `value` and `unit`."""
    return [
        {
            **{name: _grain(value) for name, value in item.grain.items()},
            "value": Decimal(str(item.value)),
            "unit": item.unit,
        }
        for item in figures.figures
        if item.measure == measure
    ]


def _grain(value: object) -> str | None:
    if isinstance(value, bool):
        return str(value).lower()
    return None if value is None else str(value)
