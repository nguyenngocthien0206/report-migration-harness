"""The dimensions, metrics and parameters that the charts read, as dbt and Lightdash YAML.

Lightdash writes its own queries, so a chart cannot hold the SELECT of a dataset. The condition of
the dataset becomes a hidden dimension that is true for its rows, and every chart filters on it. The
values of the reader reach that condition as Lightdash parameters.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ruamel.yaml.scalarstring import SingleQuotedScalarString

from harness.core.artifacts.reporting import Aggregated, KpiBlock, TableBlock, TextBlock
from harness.core.report.fields import block_fields
from harness.core.report.models import BlockJob, DatasetJob, ParameterJob, ReportJob
from harness.core.sql.shape import Shape

MARK = re.compile(r"'__param_([a-z][a-z0-9_]*)__'")
CASTS = {"integer": "integer", "number": "decimal(38, 10)", "boolean": "boolean"}
AMBIGUOUS = re.compile(r"(?i)(?:y|yes|n|no|on|off|true|false|null|~|[-+.]?\d.*)\Z")
KINDS = {"integer": "number", "number": "number", "date": "date", "boolean": "boolean"}
METRICS = {"sum": "sum", "avg": "average", "min": "min", "max": "max", "count": "count"}
LANGUAGE = "en"  # Lightdash has one label per field; the charts put their own language over it


class CannotShow(Exception):
    """A block that Lightdash has no words for."""


@dataclass(slots=True)
class Model:
    """What the report needs from one dbt model."""

    name: str
    dimensions: dict[str, dict[str, Any]] = field(default_factory=dict)
    metrics: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)  # by column
    ratios: dict[str, dict[str, Any]] = field(default_factory=dict)
    filters: dict[str, str] = field(default_factory=dict)

    def as_yaml(self) -> dict[str, Any]:
        """Return the model for a dbt properties file."""
        columns = []
        for number, name in enumerate(sorted({*self.dimensions, *self.metrics})):
            meta: dict[str, Any] = {"dimension": self.dimensions.get(name, {"hidden": True})}
            if name in self.metrics:
                meta["metrics"] = dict(sorted(self.metrics[name].items()))
            if number == 0 and self.filters:
                meta["additional_dimensions"] = {
                    key: {"type": "boolean", "hidden": True, "sql": sql}
                    for key, sql in sorted(self.filters.items())
                }
            columns.append({"name": name, "config": {"meta": meta}})
        found: dict[str, Any] = {"name": self.name, "columns": columns}
        if self.ratios:
            found["config"] = {"meta": {"metrics": dict(sorted(self.ratios.items()))}}
        return found


@dataclass(frozen=True, slots=True)
class Query:
    """What a chart asks from its model: field ids by the name of the report."""

    model: str
    dimensions: dict[str, str]
    metrics: dict[str, str]
    filter: str | None
    sorts: tuple[tuple[str, bool], ...]


class Metadata:
    """Collects the models while the charts are written."""

    def __init__(self, job: ReportJob) -> None:
        self.job = job
        self.models: dict[str, Model] = {}

    def query(self, block: BlockJob) -> Query:
        """Return the query of a block, and note the fields that it needs."""
        spec = block.spec
        if isinstance(spec, TextBlock):
            raise CannotShow("a text has no query")
        data = self.job.dataset(spec.dataset)
        if block.query is not None:
            raise CannotShow("it filters its dataset")
        if data.shape is None:
            raise CannotShow(f"the dataset `{data.name}` is more than columns, sums and a filter")
        model = self.models.setdefault(data.source.name, Model(data.source.name))
        dimensions, metrics = {}, {}
        if isinstance(spec, TableBlock):
            for name in spec.columns or list(data.shape.fields):
                made = data.shape.fields[name].aggregation
                if made is None:
                    dimensions[name] = self._dimension(model, data, name)
                else:
                    metrics[name] = self._metric(model, data.shape, name, made)
        else:
            keys, values = block_fields(block)
            dimensions = {name: self._dimension(model, data, name) for name in keys}
            for name, how in values:
                metrics[name] = self._value(model, data.shape, name, how)
        flag = None
        if data.shape.condition is not None:
            key = f"{self.job.slug}_{data.name}_rows"
            model.filters[key] = self.bound(data.shape.condition)
            flag = f"{model.name}_{key}"
        shown = dimensions | metrics
        if isinstance(spec, TableBlock):
            sorts = _sorts(data.shape.order, shown)
        else:
            keys = [] if isinstance(spec, KpiBlock) else list(dimensions.values())
            sorts = [(key, False) for key in keys]
        return Query(model.name, dimensions, metrics, flag, tuple(sorts))

    def bound(self, condition: str) -> str:
        """Put the parameters of Lightdash, which are always quoted text, into a condition."""
        types = {item.name: item.type for item in self.job.parameters}

        def swap(found: re.Match[str]) -> str:
            text = f"${{lightdash.parameters.{self.parameter(found[1])}}}"
            kind = CASTS.get(types[found[1]])
            return f"cast({text} as {kind})" if kind else text

        return MARK.sub(swap, condition)

    def parameter(self, name: str) -> str:
        """Return the name of a parameter in a project that holds many reports."""
        return f"{self.job.slug}_{name}"

    def parameters(self) -> dict[str, Any]:
        """Return the parameters for `lightdash.config.yml`."""
        return {self.parameter(item.name): self._parameter(item) for item in self.job.parameters}

    def _parameter(self, item: ParameterJob) -> dict[str, Any]:
        kind = {"integer": "number", "number": "number", "date": "date"}.get(item.type, "string")
        labels = [self.job.label(item.name, language) for language in ("en", "vi")]
        found: dict[str, Any] = {
            "label": " / ".join(dict.fromkeys(labels)),
            "type": kind,
            "default": item.default if kind == "number" else str(item.default),
        }
        if item.options is not None:
            data = self.job.dataset(item.options[0])
            if data.shape is not None:
                model = self.models.setdefault(data.source.name, Model(data.source.name))
                self._dimension(model, data, item.options[1])
                column = data.shape.fields[item.options[1]].column
                found["options_from_dimension"] = {"model": model.name, "dimension": column}
                return found
        return found | {"allow_custom_values": True}

    def _dimension(self, model: Model, data: DatasetJob, name: str) -> str:
        assert data.shape is not None  # noqa: S101 - `query` and `_parameter` checked it
        source = data.shape.fields[name]
        if source.aggregation is not None:
            raise CannotShow(f"it puts the {source.aggregation} `{name}` on an axis")
        kinds = {column.name: column.kind for column in data.columns}
        kind = KINDS.get(str(kinds.get(name)), "string")
        found: dict[str, Any] = {"type": kind, "label": self.job.label(name, LANGUAGE)}
        if kind == "date":
            found["time_intervals"] = "OFF"
        found |= self._format(name)
        model.dimensions.setdefault(source.column, found)
        return f"{model.name}_{source.column}"

    def _value(self, model: Model, shape: Shape, name: str, how: Aggregated) -> str:
        if how.aggregation != "ratio":
            made = "max" if how.aggregation == "none" else how.aggregation  # one row, any will do
            return self._metric(model, shape, name, made)
        parts = [
            self._metric(model, shape, str(part), "sum").removeprefix(f"{model.name}_")
            for part in (how.numerator, how.denominator)
        ]
        ratio = {
            "type": "number",
            "label": self.job.label(name, LANGUAGE),
            "sql": f"${{{parts[0]}}} / nullif(${{{parts[1]}}}, 0)",
            **self._format(name),
        }
        columns = self._columns(model)
        taken = {*columns, *(f"{made}_{column}" for made in METRICS for column in columns)}
        key, number = name, 1
        while key in taken or model.ratios.get(key, ratio) != ratio:
            number += 1
            key = f"{name}_{number}"
        model.ratios[key] = ratio
        return f"{model.name}_{key}"

    def _columns(self, model: Model) -> set[str]:
        """Return every column of the model that the report uses, now or in a later block."""
        sources = [data.source for data in self.job.datasets if data.source.name == model.name]
        return {column for source in sources for column in source.columns}

    def _metric(self, model: Model, shape: Shape, name: str, made: str) -> str:
        source = shape.fields[name]
        if shape.grouped and (source.aggregation != made or made not in ("sum", "min", "max")):
            raise CannotShow(f"`{name}` is a {made} over rows that are grouped already")
        metric = f"{made}_{source.column}"
        if metric in self._columns(model):
            raise CannotShow(f"the mart has a column `{metric}`, the name of its {made}")
        model.metrics.setdefault(source.column, {})[metric] = {
            "type": METRICS[made],
            "label": self.job.label(name, LANGUAGE),
            **self._format(name),
        }
        return f"{model.name}_{metric}"

    def _format(self, name: str) -> dict[str, str]:
        found = self.job.formatting.numbers.get(name)
        return {"format": found} if found else {}


def _sorts(order: Sequence[tuple[str, bool]], shown: Mapping[str, str]) -> list[tuple[str, bool]]:
    """Return the order of a table, which may read only what the table shows."""
    found: list[tuple[str, bool]] = []
    for name, down in order:
        if len(found) == len(shown):
            break  # every shown column is in the order, so the rest decides nothing
        if name not in shown:
            raise CannotShow(f"its order reads `{name}`, which it does not show")
        found.append((shown[name], down))
    return found


def for_dbt(data: Any) -> Any:
    """Quote every text that YAML 1.1, which dbt reads, takes for something else, such as OFF."""
    if isinstance(data, dict):
        return {for_dbt(key): for_dbt(value) for key, value in data.items()}
    if isinstance(data, list):
        return [for_dbt(value) for value in data]
    return (
        SingleQuotedScalarString(data) if isinstance(data, str) and AMBIGUOUS.match(data) else data
    )


def listed(models: dict[str, Model]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield the dbt properties file of every model."""
    for name, model in sorted(models.items()):
        yield name, {"version": 2, "models": [model.as_yaml()]}
