"""`harness verify <ID>`: the steps of SPEC 11 in order, and the evidence they leave (SPEC 5.10).

V1 to V5 fail fast; V6 and V7 run whenever something was built, also after a failure (Q-061).
V8 needs no build: it runs after a V4 or V5 failure too, and stops only for V1 to V3. V12 reads
files only and always runs.
Everything is written to the sandbox of the migration (`sbx_<id>_*` on the reference engine),
which is cleared first. When V4 or V5 is not selected, it still runs without a step of its own
for the steps that need it, and its failures go to the first of those steps.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.config import load_config
from harness.core.ingestion.job import compile_job as compile_ingestion
from harness.core.oracle import find_migration
from harness.core.project import Artifact, Project
from harness.core.recon.relations import Schemas
from harness.core.reference import PLATFORM
from harness.core.registry import discover_bindings, is_installed
from harness.core.report.run import Reports
from harness.core.transform.job import compile_job
from harness.core.transform.schemas import Prefixes
from harness.core.transform.state import now
from harness.core.verify.build import Built, build, build_step, equivalence_step, schema_step
from harness.core.verify.checks import quality_step
from harness.core.verify.docs import docs_step
from harness.core.verify.evidence import check_versions, compose, secret_values, write
from harness.core.verify.landing import ENV, Landed, ingest
from harness.core.verify.metric import metric_step
from harness.core.verify.parity import parity_step
from harness.core.verify.performance import performance_step
from harness.core.verify.recon import recon_step
from harness.core.verify.report import report_step
from harness.core.verify.sandbox import clear
from harness.core.verify.scope import ingestion_files, sandbox_prefix, transform_ids
from harness.core.verify.security import security_step
from harness.core.verify.static import canonical_sql, integrity, standards
from harness.core.verify.steps import FAST, ORDER, StepResult
from harness.errors import ConfigError
from harness.interfaces import Finding

BUILT = ("V5", "V5b", "V6", "V7")
# They read what was built, whatever failed before.
ON_BUILD = (
    "V6",
    "V7",
    "V9",
    "V10",
    "V11",
    "V13",
    "V14",
)
# An unselected V4 or V5 reports its failures to the first of these.
NEEDS_BUILD = (*BUILT, "V9", "V10", "V11", "V13", "V14")
ON_FIXTURES = ("V8",)  # it runs canonical SQL on fixtures: only V1 to V3 failures stop it
ON_FILES = ("V12",)  # nothing stops it
STATIC = ("V1", "V2", "V3")


@dataclass(frozen=True, slots=True)
class Outcome:
    """The evidence of a run and where it was written."""

    evidence: dict[str, Any]
    path: str

    @property
    def passed(self) -> bool:
        """Tell whether every step that ran passed."""
        return bool(self.evidence["status"] == "pass")


def run_verify(
    root: Path,
    migration: str,
    *,
    steps: Sequence[str] = ORDER,
    transform_binding: str | None = None,
    platform: str = PLATFORM,
    environ: Mapping[str, str],
    today: date | None = None,
) -> Outcome:
    """Verify a migration on the reference engine and write its evidence."""
    if platform != PLATFORM:
        raise ConfigError(
            f"verify runs on the reference engine `{PLATFORM}` only; `{platform}` comes with the "
            "problem `platform-rendering`."
        )
    started = datetime.now(UTC)
    project = Project.load(root)
    config = load_config(project.root, environ)
    manifest = find_migration(project, migration)
    check_versions(project)
    first, second = _transform_bindings(config, transform_binding)
    run = _Run(project, config, manifest, set(steps), environ, today or started.date())
    run.static()
    run.build(first, second)
    run.later()
    bindings = [("ingestion", name) for name in run.landed.bindings]
    bindings += [("transform", item.binding) for item in run.builds]
    rendered = {f"transform/{item.binding}": item.digest for item in run.builds if item.digest}
    document = compose(
        project,
        config,
        manifest,
        run.results,
        bindings,
        rendered,
        started,
        datetime.now(UTC),
        secret_values(config, environ),
        run.parity,
        run.recons,
    )
    return Outcome(document, write(project, manifest, document))


class _Run:
    """The steps of one run, with what stopped them."""

    def __init__(
        self,
        project: Project,
        config: ProjectConfig,
        manifest: Artifact,
        selected: set[str],
        environ: Mapping[str, str],
        today: date,
    ) -> None:
        self.project, self.config, self.manifest = project, config, manifest
        self.selected, self.environ, self.today = selected, environ, today
        self.results: dict[str, StepResult] = {}
        self.stopped: str | None = None
        self.landed = Landed()
        self.made: dict[str, Built] = {}
        self.run_at = now()  # one time for every binding
        self.pending: list[Finding] = []  # failures of V4 or V5 run without a step of their own
        self.base = sandbox_prefix(config, str(manifest.data.get("id")))
        self.parity: list[dict[str, Any]] = []  # the cases of V9, for the evidence
        self.recons: list[dict[str, Any]] = []  # the reconciliations of V13, too

    def step(
        self, step: str, work: Callable[[], StepResult], stops: Callable[[], bool] | None = None
    ) -> StepResult | None:
        """Run a selected step unless an earlier one stopped the run; time it.

        `stops` tells whether a failure stops the run; by default every failure of V1 to V5 does.
        """
        if step not in self.selected:
            self.results[step] = StepResult(step).skip("Not selected with --steps.")
            return None
        inherited = self.pending if step in NEEDS_BUILD else []
        if step in ON_BUILD:
            blocked = None if "first" in self.made else "nothing was built"
        elif step in ON_FIXTURES:
            blocked = f"{self.stopped} failed" if self.stopped in STATIC else None
        elif step in ON_FILES:
            blocked = None
        else:
            blocked = f"{self.stopped} failed" if self.stopped else None
        start = time.monotonic()
        if blocked and not inherited:
            self.results[step] = StepResult(step).skip(f"Not run: {blocked}.")
            return None
        result = StepResult(step) if blocked else work()
        if inherited:
            result.notes.append("Findings of V4 or V5, which this step needs, were run for it.")
            result.extend(inherited)
            self.pending = []
        result.duration_ms = int((time.monotonic() - start) * 1000)
        self.results[step] = result
        if result.status == "fail" and step in FAST and (stops is None or stops()):
            self.stopped = step
        return result

    def static(self) -> None:
        """V1 to V3: files only."""
        project, manifest = self.project, self.manifest
        self.step("V1", lambda: standards(project, manifest, self.today))
        self.step("V2", lambda: integrity(project, manifest))
        self.step("V3", lambda: canonical_sql(project, manifest))

    def build(self, first: str, second: str | None) -> None:
        """V4 to V5b, and the build that V6 and V7 read."""
        needs_build = bool(self.selected & set(NEEDS_BUILD))
        if self.stopped is None and (needs_build or "V4" in self.selected):
            clear(self.project.root, self._databases(first), self.base)

        def load() -> StepResult:
            step, self.landed = ingest(
                self.project, self.config, self.manifest, self.base, self.environ
            )
            return step

        self.step("V4", load)
        if self.stopped is None and needs_build and "V4" not in self.selected:
            landing, self.landed = ingest(
                self.project, self.config, self.manifest, self.base, self.environ, compare=False
            )
            if landing.status == "fail":
                self.pending += landing.findings
                self.stopped = "V4"

        def build_first() -> StepResult:
            self.made["first"] = self._build(first)
            return build_step(self.project, self.made["first"])

        if self.stopped is None and needs_build and "V5" not in self.selected:
            self.made["first"] = self._build(first)
            silent = build_step(self.project, self.made["first"])
            if silent.status == "fail":
                self.pending += silent.findings
        self.step(
            "V5",
            build_first,
            stops=lambda: "first" not in self.made or self.made["first"].failure is not None,
        )
        if "first" in self.made and self.made["first"].failure:
            self.stopped = self.stopped or "V5"

        def build_second() -> StepResult:
            if second is not None:
                self.made["second"] = self._build(second)
            return equivalence_step(self.project, self.made["first"], self.made.get("second"))

        self.step("V5b", build_second)

    def later(self) -> None:
        """V6, V7, V9 to V11, V13 and V14 on the build, V8 on fixtures, V12 on files."""
        project, manifest, environ = self.project, self.manifest, self.environ
        self.step("V6", lambda: schema_step(project, self.made["first"]))
        self.step("V7", lambda: quality_step(project, self.made["first"], f"{self.base}checks"))
        self.step("V8", lambda: metric_step(project, self.config, manifest))
        self.step("V9", self._parity)
        self.step("V10", lambda: security_step(project, manifest, self.made["first"], environ))
        self.step("V11", lambda: performance_step(project, manifest, self.made["first"]))
        self.step("V12", lambda: docs_step(project, manifest))
        self.step("V13", self._reconcile)
        self.step("V14", self._report)

    def _parity(self) -> StepResult:
        """V9 on the build of the first transform binding."""
        diverged = self.results.get("V5b", StepResult("V5b")).status == "fail"
        step, self.parity = parity_step(
            self.project, self.manifest, self.made["first"], self.environ, binding_diverged=diverged
        )
        return step

    def _reconcile(self) -> StepResult:
        """V13 on the sandbox: the landing of V4 and the build of the first transform binding."""
        first = self.made["first"]
        if note := self._not_built():
            return StepResult("V13").skip(note)
        binding = first.binding
        schemas = Schemas(ENV, self.base, self._prefixes(binding), binding)
        step, self.recons = recon_step(
            self.project, self.config, self.manifest, schemas, self.environ
        )
        return step

    def _report(self) -> StepResult:
        """V14 on the marts that the first transform binding built."""
        first = self.made["first"]
        if note := self._not_built():
            return StepResult("V14").skip(note)
        reports = Reports(
            self.project, self.config, ENV, first.binding, self._prefixes(first.binding)
        )
        return report_step(self.project, self.config, self.manifest, reports)

    def _not_built(self) -> str | None:
        """Why a step that reads every relation of the migration cannot run."""
        first = self.made["first"]
        wanted = transform_ids(self.project, self.manifest)
        missing = [name for name in wanted if name not in first.built]
        listed = ", ".join(f"`{name}`" for name in missing)
        return f"Not run: {listed} was not built." if missing else None

    def _prefixes(self, binding: str) -> Prefixes:
        """The schemas that a transform binding reads and writes in the sandbox."""
        return Prefixes(outputs=f"{self.base}{binding}_", tables=self.base)

    @property
    def builds(self) -> list[Built]:
        """What each transform binding built."""
        return list(self.made.values())

    def _build(self, binding: str) -> Built:
        return build(
            self.project,
            self.config,
            transform_ids(self.project, self.manifest),
            binding,
            self._prefixes(binding),
            str(self.manifest.data.get("id")),
            self.run_at,
        )

    def _databases(self, binding: str) -> list[str]:
        """The DuckDB files the sandbox may live in: landing and transform outputs."""
        found = []
        for path in ingestion_files(self.project, self.manifest):
            spec = str(self.project.artifacts[path].data.get("id"))
            found.append(compile_ingestion(self.project, self.config, spec, ENV).target.database)
        prefix = self._prefixes(binding)
        for name in transform_ids(self.project, self.manifest):
            job = compile_job(self.project, self.config, name, ENV, binding=binding, prefix=prefix)
            found.append(job.database)
        return found


def _transform_bindings(config: ProjectConfig, chosen: str | None) -> tuple[str, str | None]:
    """The binding V5 builds with, and the other full binding V5b compares it with."""
    layer = config.bindings.transform
    names = list(
        dict.fromkeys([*layer.verify_with, *layer.by_platform.get(PLATFORM, layer.default)])
    )
    if not names:
        raise ConfigError("harness.yaml names no transform binding.")
    first = chosen or names[0]
    if first not in names:
        raise ConfigError(
            f"`{first}` is no transform binding of harness.yaml. Known: {', '.join(names)}."
        )
    infos = {info.name: info for info in discover_bindings("transform")}
    others = [
        name
        for name in names
        if name != first
        and name in infos
        and infos[name].target_status == "full"
        and is_installed(infos[name])
    ]
    return first, (others[0] if others else None)
