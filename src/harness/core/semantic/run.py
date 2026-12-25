"""`harness metrics test`: every fixture of a metric through every full semantic binding.

A metric passes when each binding gives the fixture's `expected` rows and the bindings agree with
each other on every fixture (SPEC 10, 15.3, 24 criterion 7). Bindings run on the reference engine,
in a DuckDB file per fixture under the work folder.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.core.project import Project
from harness.core.registry import load, require
from harness.core.semantic.fixtures import Row, compare, load_inputs, rows_of
from harness.core.semantic.job import semantic_job
from harness.core.semantic.metrics import Fixture, ResolvedMetric
from harness.core.semantic.models import SemanticJob
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import ExecContext

PLATFORM = "duckdb"
LAYER = "semantic"
FIXTURE_SCHEMA = "main"


@dataclass(frozen=True, slots=True)
class CaseResult:
    """One fixture of one metric through one binding."""

    metric: str
    case: str
    binding: str
    rows: tuple[Row, ...]
    problems: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """True when the rows are the fixture's `expected` ones."""
        return not self.problems


@dataclass(frozen=True, slots=True)
class Disagreement:
    """Two bindings that give different rows for the same fixture."""

    metric: str
    case: str
    bindings: tuple[str, str]
    problems: tuple[str, ...]


@dataclass(slots=True)
class MetricsReport:
    """Every case and every disagreement between bindings."""

    bindings: tuple[str, ...]
    cases: list[CaseResult] = field(default_factory=list)
    disagreements: list[Disagreement] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True when every case passed and the bindings agree."""
        return all(case.passed for case in self.cases) and not self.disagreements

    def as_mapping(self) -> dict[str, Any]:
        """The report for `--json`."""
        return {
            "passed": self.passed,
            "bindings": list(self.bindings),
            "cases": [
                {
                    "metric": case.metric,
                    "case": case.case,
                    "binding": case.binding,
                    "passed": case.passed,
                    "problems": list(case.problems),
                }
                for case in self.cases
            ],
            "disagreements": [
                {
                    "metric": item.metric,
                    "case": item.case,
                    "bindings": list(item.bindings),
                    "problems": list(item.problems),
                }
                for item in self.disagreements
            ],
        }


def check_bindings(names: Sequence[str]) -> None:
    """Raise ConfigError when a binding is unknown, not installed, not built or not full."""
    for name in names:
        info = require(LAYER, name)
        if info.target_status != "full":
            raise ConfigError(
                f"`{name}` is {info.target_status}: it runs no fixture. "
                f"Use `harness metrics render <pack>/<id> --binding {name}`."
            )


def render_metric(
    project: Project,
    metric: ResolvedMetric,
    binding: str,
    out: Path,
    relations: Mapping[str, str] | None = None,
) -> tuple[Any, SemanticJob]:
    """Render one metric with one binding into `out`, a fresh folder; return the binding and job."""
    job = semantic_job(project, metric, PLATFORM, relations)
    tool = load(LAYER, binding)()
    _clear(tool, out, binding)
    tool.render(job.model_dump(mode="json"), {"name": PLATFORM}, out)
    problems = tool.validate(out)
    if problems:
        raise CheckFailedError(f"`{binding}` rendered {metric.ref} badly: {problems[0].message}")
    return tool, job


def _clear(tool: Any, out: Path, binding: str) -> None:
    """Empty `out` for a new render: only an empty folder or an earlier render of the binding.

    A folder that holds a valid render is the harness's own: it is removed whole, also any file
    someone added to it.
    """
    if out.exists() and not out.is_dir():
        raise ConfigError(f"{out} is a file, not a folder to render into.")
    if out.is_dir() and any(out.iterdir()):
        if tool.validate(out):
            raise ConfigError(
                f"{out} is not empty and holds no render of `{binding}`; the harness clears only "
                "its own renders. Choose an empty folder."
            )
        shutil.rmtree(out)


def run_fixture(
    project: Project, tool: Any, out: Path, job: SemanticJob, fixture: Fixture, database: Path
) -> list[Row]:
    """Load the fixture into a new database and read the metric through the rendered binding."""
    database.unlink(missing_ok=True)
    database.parent.mkdir(parents=True, exist_ok=True)
    load_inputs(database, job, fixture.data, fixture.path)
    context = ExecContext(env="test", sandbox=f"duckdb:///{database}", root=project.root)
    return rows_of(tool.query(out, context, job.metric))


def test_metrics(
    project: Project, metrics: Sequence[ResolvedMetric], bindings: Sequence[str], work: Path
) -> MetricsReport:
    """Run every fixture of every metric through every binding, then compare the bindings."""
    check_bindings(bindings)
    report = MetricsReport(tuple(bindings))
    for metric in metrics:
        found: dict[str, dict[str, list[Row]]] = {}
        # With the schema: DuckDB looks for the tables of a view in the schema of the view first,
        # so a view `metrics.conversions` that reads `conversions` would read itself.
        tables = {name: f"{FIXTURE_SCHEMA}.{name}" for name in metric.entities()}
        for binding in bindings:
            folder = work / binding / f"{metric.pack}__{metric.metric.id}"
            tool, job = render_metric(project, metric, binding, folder / "render", tables)
            for fixture in metric.fixtures:
                database = folder / "data" / f"{fixture.case}.duckdb"
                rows = run_fixture(project, tool, folder / "render", job, fixture, database)
                found.setdefault(fixture.case, {})[binding] = rows
                problems = compare(fixture.data.expected, rows, job.metric, fixture.data.tolerance)
                report.cases.append(
                    CaseResult(metric.ref, fixture.case, binding, tuple(rows), tuple(problems))
                )
        report.disagreements.extend(_disagreements(metric, found))
    return report


def _disagreements(
    metric: ResolvedMetric, found: dict[str, dict[str, list[Row]]]
) -> list[Disagreement]:
    """The fixtures on which a binding gives other rows than the first binding."""
    tolerances = {fixture.case: fixture.data.tolerance for fixture in metric.fixtures}
    disagreements = []
    for case, by_binding in found.items():
        names = list(by_binding)
        first = names[0]
        for other in names[1:]:
            problems = compare(
                by_binding[first], by_binding[other], metric.metric.id, tolerances[case]
            )
            if problems:
                disagreements.append(
                    Disagreement(metric.ref, case, (first, other), tuple(problems))
                )
    return disagreements
