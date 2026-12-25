"""Pack metrics with what a semantic binding needs: their parts, entity and fixtures (SPEC 15.2)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.knowledge import CurrencyConversion, Grain, Metric, MetricFixture
from harness.core.project import Artifact, Project
from harness.core.sql.expressions import column_names
from harness.errors import ConfigError

REFERENCE = "reference_contract"
GRAINS = ("day", "week", "month", "quarter", "year")  # from fine to coarse


@dataclass(frozen=True, slots=True)
class Entity:
    """A reference entity of a pack: its name and the logical type of each column."""

    name: str
    columns: dict[str, str]
    version: str = ""


@dataclass(frozen=True, slots=True)
class Fixture:
    """One fixture of a metric, with its case name (the file stem)."""

    case: str
    path: str
    data: MetricFixture


@dataclass(frozen=True, slots=True)
class ResolvedMetric:
    """A metric of a pack with the metrics it is built from, its entity and its fixtures.

    `parts` holds the sibling metrics of a ratio or derived metric, by id, resolved too. `rates` is
    the entity that a metric with `currency.convert` takes its exchange rates from.
    """

    pack: str
    path: str
    metric: Metric
    entity: Entity | None
    parts: dict[str, ResolvedMetric] = field(default_factory=dict)
    fixtures: tuple[Fixture, ...] = ()
    rates: Entity | None = None

    @property
    def conversion(self) -> CurrencyConversion | None:
        """How this metric converts its own amounts, if it does; not its parts."""
        currency = self.metric.currency
        return currency.convert if currency else None

    @property
    def ref(self) -> str:
        """`<pack>/<id>@<major>`, as `harness.metricRef` names it."""
        return f"{self.pack}/{self.metric.id}@{self.metric.version.split('.')[0]}"

    @property
    def time_dimension(self) -> str:
        """The time column of the result; ratio and derived metrics take their parts' one.

        Parts that count by different dates need a name for the period of the result.
        """
        if self.metric.time_dimension:
            return self.metric.time_dimension
        names = sorted({part.time_dimension for part in self.parts.values()})
        if len(names) == 1:
            return names[0]
        if names:
            raise ConfigError(
                f"{self.path}: the parts of `{self.metric.id}` count by {', '.join(names)}, so it "
                "needs its own `time_dimension`, the name of the period."
            )
        raise ConfigError(f"{self.path}: `{self.metric.id}` names no `time_dimension`.")

    def entities(self) -> dict[str, Entity]:
        """Every entity the metric reads, through its parts too."""
        found = {entity.name: entity for entity in (self.entity, self.rates) if entity}
        for part in self.parts.values():
            found |= part.entities()
        return found

    def rate_entities(self) -> set[str]:
        """The entities that only hold exchange rates, through its parts too."""
        found = {self.rates.name} if self.rates else set()
        for part in self.parts.values():
            found |= part.rate_entities()
        return found


def metric_artifacts(project: Project) -> list[Artifact]:
    """Every metric file of every pack, in path order."""
    return project.of("metric")


def parse_ref(ref: str) -> tuple[str, str, str | None]:
    """Split `<pack>/<id>[@<major>]` into its parts."""
    name, _, major = ref.partition("@")
    pack, slash, metric = name.partition("/")
    if not slash or not pack or not metric:
        raise ConfigError(f"`{ref}` is no metric reference; write `<pack>/<id>`, e.g. core/x.")
    return pack, metric, major or None


def resolve(project: Project, ref: str) -> ResolvedMetric:
    """Return one metric by `<pack>/<id>[@<major>]`, with its parts, entity and fixtures."""
    pack, name, major = parse_ref(ref)
    return _resolve(project, pack, name, major, ())


def resolve_all(project: Project) -> list[ResolvedMetric]:
    """Every metric of every pack, sorted by reference."""
    found = []
    for artifact in metric_artifacts(project):
        pack = artifact.path.split("/")[1]
        found.append(_resolve(project, pack, str(artifact.data.get("id")), None, ()))
    return sorted(found, key=lambda item: item.ref)


def _resolve(
    project: Project, pack: str, name: str, major: str | None, seen: tuple[str, ...]
) -> ResolvedMetric:
    path = f"packs/{pack}/metrics/{name}.yaml"
    artifact = project.artifacts.get(path)
    if artifact is None or not artifact.document:
        known = sorted(f"{a.path.split('/')[1]}/{a.data.get('id')}" for a in project.of("metric"))
        raise ConfigError(
            f"There is no metric `{pack}/{name}` ({path}). Known: {', '.join(known) or 'none'}."
        )
    metric = _model(Metric, artifact.data, path)
    if major is not None and metric.version.split(".")[0] != major:
        raise ConfigError(f"{path} is version {metric.version}, not @{major}.")
    if name in seen:
        raise ConfigError(f"{path}: the metrics refer to each other: {' -> '.join(seen)}.")
    parts = {
        part: _at_grain(_resolve(project, pack, part, None, (*seen, name)), metric.grain, path)
        for part in _part_names(project, pack, metric)
    }
    entity = _entity(project, pack, metric.entity, path) if metric.entity else None
    convert = metric.currency.convert if metric.currency else None
    rates = _entity(project, pack, convert.entity, path) if convert else None
    fixtures = _fixtures(project, pack, metric)
    return ResolvedMetric(pack, path, metric, entity, parts, fixtures, rates)


def _at_grain(part: ResolvedMetric, grain: Grain, where: str) -> ResolvedMetric:
    """The same metric by a coarser period, computed again from its rows (Q-111).

    So a quarterly ratio divides quarterly totals, never an average or a sum of finer results.
    """
    own = part.metric.grain
    if own == grain:
        return part
    if GRAINS.index(own) > GRAINS.index(grain):
        raise ConfigError(
            f"{where}: part `{part.metric.id}` is by {own}, which is coarser than {grain}."
        )
    if part.metric.type == "cumulative":
        raise ConfigError(
            f"{where}: part `{part.metric.id}` is cumulative by {own}; a cumulative part needs "
            f"the grain of the metric, {grain}."
        )
    return replace(
        part,
        metric=part.metric.model_copy(update={"grain": grain}),
        parts={name: _at_grain(item, grain, where) for name, item in part.parts.items()},
    )


def _part_names(project: Project, pack: str, metric: Metric) -> list[str]:
    """The sibling metrics of a ratio (numerator, denominator) or a derived metric."""
    if metric.type == "ratio":
        return [str(metric.numerator), str(metric.denominator)]
    if metric.type != "derived" or not metric.expression:
        return []
    siblings = {
        str(item.data.get("id")) for item in project.of("metric") if item.path.split("/")[1] == pack
    }
    used = [word for word in names_in(metric.expression) if word in siblings]
    if not used:
        raise ConfigError(
            f"packs/{pack}/metrics/{metric.id}.yaml: `expression` names no metric of pack "
            f"`{pack}`. Known: {', '.join(sorted(siblings))}."
        )
    return used


def names_in(expression: str) -> list[str]:
    """The column names of one canonical expression, in order and without repeats."""
    return column_names(expression)


def _entity(project: Project, pack: str, name: str, where: str) -> Entity:
    path = f"packs/{pack}/reference-contracts/{name}.odcs.yaml"
    artifact = project.artifacts.get(path)
    if artifact is None or not artifact.document:
        raise ConfigError(f"{where}: the reference entity `{name}` has no contract ({path}).")
    columns: dict[str, str] = {}
    for item in artifact.data.get("schema") or []:
        for prop in (item or {}).get("properties") or []:
            if isinstance(prop, Mapping) and isinstance(prop.get("name"), str):
                columns[prop["name"]] = str(prop.get("logicalType") or "string")
    if not columns:
        raise ConfigError(f"{path} declares no columns.")
    return Entity(name, columns, str(artifact.data.get("version") or ""))


def _fixtures(project: Project, pack: str, metric: Metric) -> tuple[Fixture, ...]:
    found = []
    for relative in metric.fixtures:
        path = f"packs/{pack}/metrics/{relative}"
        artifact = project.artifacts.get(path)
        if artifact is None or not artifact.document:
            raise ConfigError(f"packs/{pack}/metrics/{metric.id}.yaml: no fixture {path}.")
        case = relative.rsplit("/", 1)[-1].removesuffix(".yaml")
        found.append(Fixture(case, path, _model(MetricFixture, artifact.data, path)))
    return tuple(found)


def _model[T: (Metric, MetricFixture)](model: type[T], data: Any, path: str) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not valid: {error}") from error
