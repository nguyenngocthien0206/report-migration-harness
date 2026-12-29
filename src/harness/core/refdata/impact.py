"""What a change of reference data moves: every affected mart built twice (SPEC 33.2).

Both builds use the SQL and the contracts of the working tree and the same landing tables, so the
difference comes from the reference data alone. They go to sandbox schemas that are dropped
afterwards; nothing in `dev` is written.
"""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from harness.core.artifacts.config import ProjectConfig
from harness.core.git import project_at
from harness.core.project import Project, texts
from harness.core.refdata.compare import MartImpact, compare
from harness.core.refdata.data import read_spec
from harness.core.refdata.lineage import Consumers, consumers_of
from harness.core.refdata.load import checked_table
from harness.core.refdata.versions import (
    base_commit,
    copy_at,
    copy_with,
    files_at,
    files_now,
    slug_of,
)
from harness.core.reference import PLATFORM, open_target
from harness.core.transform.graph import build_order
from harness.core.transform.job import compile_job
from harness.core.transform.lookup import builder_of, inputs_of
from harness.core.transform.models import TransformJob
from harness.core.transform.run import check_output
from harness.core.transform.schemas import Prefixes, default_binding
from harness.core.verify.build import Built, build
from harness.core.verify.sandbox import clear, columns_of
from harness.errors import CheckFailedError, ConfigError

ENV = "dev"


@dataclass(slots=True)
class Impact:
    """The result of one comparison."""

    refdata: str
    base: str
    new: bool
    consumers: Consumers
    marts: list[MartImpact] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def control_figures_moved(self) -> bool:
        """Tell whether a mart that a control figure is compared with has other rows now."""
        return any(mart.moved and self.consumers.has_figures(mart.contract) for mart in self.marts)


def impact_of(
    project: Project, config: ProjectConfig, name: str, ref: str, run_at: datetime
) -> Impact:
    """Compare every mart that uses a reference table, with its data on the base and now.

    Raise `CheckFailedError` when the new data is wrong, or when a mart cannot be built with it.
    """
    read_spec(project, name)
    commit = base_commit(project.root, ref)
    checked_table(project, name)
    old = files_at(project_at(project.root, commit), commit, name)
    consumers = consumers_of(project, name)
    result = Impact(name, commit, not old, consumers)
    if not consumers.marts:
        result.notes.append(
            "Transforms read this table, but no mart does yet, so no total can move."
            if consumers.transforms
            else "Nothing reads this table yet, so no total can move."
        )
        return result
    if str(config.environments.dev.platform) != PLATFORM:
        raise ConfigError("The impact is computed on DuckDB, the reference engine.")
    pairs = _Pairs(project, config, name, run_at, [transform for transform, _ in consumers.marts])
    pairs.check_landing()
    try:
        pairs.clear()
        now = pairs.build_now()
        before = pairs.build_before(old, commit, result.notes) if old else {}
        if not old:
            result.notes.append("The table is new, so there is nothing to compare its marts with.")
        for mart in pairs.marts:
            result.marts.append(pairs.compare(before.get(mart), now[mart], result.notes))
    finally:
        pairs.clear()
    return result


@dataclass(slots=True)
class _Pairs:
    """Both builds of the affected marts, in the sandbox schemas of this reference table."""

    project: Project
    config: ProjectConfig
    name: str
    run_at: datetime
    marts: Sequence[str]
    databases: set[str] = field(default_factory=set)

    @property
    def base(self) -> str:
        slug = f"refdata_{slug_of(self.name)}"
        return f"{self.config.sandbox.pattern.format(id_lower=slug)}_"

    def _prefixes(self, side: str) -> Prefixes:
        tables = str(self.config.environments.dev.schema_prefix)
        return Prefixes(outputs=f"{self.base}{side}_", tables=tables)

    def clear(self) -> None:
        clear(self.project.root, self.databases, self.base)

    def compare(
        self, before: TransformJob | None, after: TransformJob, notes: list[str]
    ) -> MartImpact:
        if before is not None and before.grain != after.grain:
            notes.append(
                f"`{after.id}` has another grain on the base, so its rows are not matched."
            )
            before = None
        database = open_target(self.project.root, after.database)
        try:
            return compare(database, before, after)
        finally:
            database.close()

    def check_landing(self) -> None:
        """Refuse to start while a landing table is missing: an empty report would mislead."""
        binding = default_binding(self.config, PLATFORM)
        for transform in build_order(self.project, self.marts):
            job = compile_job(
                self.project,
                self.config,
                transform,
                ENV,
                binding=binding,
                prefix=self._prefixes("after"),
            )
            self.databases.add(job.database)
            spec = self.project.by_id("transform").get(transform)
            targets = inputs_of(spec.data) if spec is not None else {}
            for item in job.inputs:
                target = targets[item.alias]
                if builder_of(self.project, target) is not None:
                    continue
                file = self.project.root / job.database
                if not file.is_file() or not columns_of(
                    self.project.root, job.database, item.schema_name, item.name
                ):
                    raise ConfigError(
                        f"{transform} reads {item.relation}, which is not there. "
                        f"Run: {_loading(self.project, target)}"
                    )

    def build_now(self) -> dict[str, TransformJob]:
        """Build with the data of the working tree. What fails here is what the change breaks."""
        with tempfile.TemporaryDirectory(prefix="harness-refdata-") as folder:
            copy = copy_with(
                self.project, Path(folder), self.name, files_now(self.project, self.name)
            )
            built = self._build(copy, "after", self.marts)
            if problem := _problem(copy.root, built, self.marts):
                raise CheckFailedError(f"With the new data of `{self.name}`, {problem}")
        return built.jobs

    def build_before(
        self, old: dict[str, bytes], commit: str, notes: list[str]
    ) -> dict[str, TransformJob]:
        """Build with the data of the base, or with the whole base when they no longer fit."""
        with tempfile.TemporaryDirectory(prefix="harness-refdata-") as folder:
            problem, jobs = self._try(copy_with(self.project, Path(folder), self.name, old))
        if problem is None:
            return jobs
        self._clear_before()
        with tempfile.TemporaryDirectory(prefix="harness-refdata-") as folder:
            copy = copy_at(self.project.root, Path(folder), commit)
            there = [mart for mart in self.marts if mart in copy.ids("transform")]
            later, jobs = self._try(copy, there)
        if later is None:
            notes.append(
                "The old data does not fit the current SQL or contract, so the numbers before "
                "come from the whole project of the base. Other changes of the branch are in the "
                f"difference too. ({problem})"
            )
            return jobs
        notes.append(f"The marts could not be built with the data of the base: {later}")
        self._clear_before()
        return {}

    def _try(
        self, copy: Project, marts: Sequence[str] | None = None
    ) -> tuple[str | None, dict[str, TransformJob]]:
        """Build the old side. Say what is wrong instead of failing: the change may be the fix."""
        wanted = self.marts if marts is None else marts
        if not wanted:
            return None, {}
        try:
            built = self._build(copy, "before", wanted)
            return _problem(copy.root, built, wanted), built.jobs
        except (CheckFailedError, ConfigError) as error:
            return str(error), {}

    def _build(self, copy: Project, side: str, marts: Sequence[str]) -> Built:
        binding = default_binding(self.config, PLATFORM)
        return build(
            copy,
            self.config,
            list(marts),
            binding,
            self._prefixes(side),
            f"refdata-{side}",
            self.run_at,
        )

    def _clear_before(self) -> None:
        clear(self.project.root, self.databases, f"{self.base}before_")


def _problem(root: Path, built: Built, marts: Sequence[str]) -> str | None:
    """Return why a build cannot be compared: a transform that failed, or that broke its grain."""
    if built.failure:
        return built.failure
    for name in built.jobs:
        if name in built.left_out:
            detail = built.errors.get(name)
            if name in built.problems:
                detail = built.problems[name][0].message
            return f"`{name}` cannot be built: {detail or built.left_out[name]}"
    for name in built.built:
        _, checks = check_output(built.jobs[name], root)
        for check in checks:
            if not check.passed:
                return f"`{name}` breaks its contract ({check.check}): {check.detail}"
    return None


def _loading(project: Project, contract: str) -> str:
    """The command that loads a landing table."""
    for name, spec in sorted(project.by_id("ingest").items()):
        if contract in texts(spec.data, "landing.contract"):
            return f"harness ingest run {name}"
    return "harness ingest run (no ingestion spec lands this contract yet)"
