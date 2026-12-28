"""Charts and dashboards as code: one dashboard per language, one tab per page."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence
from decimal import Decimal
from typing import Any

from harness.bindings.report.lightdash.metadata import CannotShow, Metadata, Query
from harness.core.artifacts.reporting import ChartBlock, KpiBlock, PivotBlock, TextBlock
from harness.core.report.compute import key_text, row_place
from harness.core.report.models import BlockJob, PageJob, ReportJob, Results, View

LIMIT = 5000  # rows of a query
WIDTH = 36
HEIGHTS = {"text": 5, "kpi": 6, "table": 14, "pivot": 14, "chart": 14}
SERIES = {"bar": "bar", "column": "bar", "line": "line", "area": "line", "scatter": "scatter"}
COLORS = {"good": "#2f9e44", "warning": "#f08c00", "bad": "#e03131"}
OPERATORS = {
    "<": "lessThan",
    "<=": "lessThanOrEqual",
    ">": "greaterThan",
    ">=": "greaterThanOrEqual",
    "=": "equals",
    "<>": "notEquals",
}
MISSING = {
    "en": "This block cannot be shown in Lightdash.",
    "vi": "Lightdash không hiển thị được phần này.",
}


def slug(*parts: str) -> str:
    """Return a slug: small letters, digits and hyphens."""
    return "-".join(parts).replace("_", "-")


def tiles(job: ReportJob) -> dict[str, str]:
    """Return a slug for every block. `a/b_c` and `a_b/c` are two blocks with one slug."""
    found: dict[str, str] = {}
    for block in job.blocks:
        first = name = slug(block.page, block.name)
        number = 1
        while name in found.values():
            number += 1
            name = f"{first}-{number}"
        found[block.path] = name
    return found


def space(job: ReportJob) -> str:
    """Return the space of a report: its domain."""
    return slug(job.id.split(".")[1])


class Writer:
    """Writes the charts and the dashboard of one language."""

    def __init__(self, job: ReportJob, results: Results, metadata: Metadata, language: str) -> None:
        self.job, self.results, self.metadata = job, results, metadata
        self.language = language
        self.slug = slug(job.slug, language)
        self.tiles = tiles(job)
        self.charts: dict[str, dict[str, Any]] = {}
        self.fields: dict[str, dict[str, str]] = {}  # field ids of a chart by the report's names
        self.problems: dict[str, str] = {}

    def dashboard(self) -> dict[str, Any]:
        """Return the dashboard, after writing its charts."""
        tiles = [tile for page in self.job.pages for tile in self._tiles(page)]
        return {
            "contentType": "dashboard",
            "name": self.job.titles[self.language],
            "slug": self.slug,
            "spaceSlug": space(self.job),
            "version": 1,
            "tabs": [
                {"name": page.titles[self.language], "slug": slug(page.name), "order": number}
                for number, page in enumerate(self.job.pages)
            ],
            "tiles": tiles,
            "parameters": {
                name: {"parameterName": name, "value": value}
                for item in self.job.parameters
                for name, value in [(self.metadata.parameter(item.name), _plain(item.value))]
            },
        }

    def _tiles(self, page: PageJob) -> Iterator[dict[str, Any]]:
        y = 0
        for block in page.blocks:
            height = HEIGHTS[block.spec.type]
            place = {"x": 0, "y": y, "w": WIDTH, "h": height}
            y += height
            yield {
                **self._content(block),
                "tileSlug": self.tiles[block.path],
                "tabSlug": slug(page.name),
                **place,
            }

    def _content(self, block: BlockJob) -> dict[str, Any]:
        if isinstance(block.spec, TextBlock):
            return _markdown(str(getattr(block.spec, f"text_{self.language}")))
        name = f"{self.slug}-{self.tiles[block.path]}"
        try:
            self.charts[name] = self._chart(block, name)
        except CannotShow as problem:
            self.problems[block.path] = str(problem)
            return _markdown(MISSING[self.language])
        return {"type": "saved_chart", "properties": {"chartSlug": name}}

    def _chart(self, block: BlockJob, name: str) -> dict[str, Any]:
        view = self.results.views[block.path]
        query = self.metadata.query(block)
        self._check(block, view, query)
        ids = [*query.dimensions.values(), *query.metrics.values()]
        config, across = self._config(block, view, query)
        self.fields[name] = query.dimensions | query.metrics
        found: dict[str, Any] = {
            "contentType": "chart",
            "name": self._title(block),
            "slug": name,
            "dashboardSlug": self.slug,
            "spaceSlug": space(self.job),
            "version": 1,
            "tableName": query.model,
            "metricQuery": {
                "exploreName": query.model,
                "dimensions": list(query.dimensions.values()),
                "metrics": list(query.metrics.values()),
                "filters": _filters(query),
                "sorts": [{"fieldId": key, "descending": down} for key, down in query.sorts],
                "limit": LIMIT,
                "tableCalculations": [],
            },
            "chartConfig": config,
            "tableConfig": {"columnOrder": ids},
        }
        if across:
            down = [key for key in query.dimensions.values() if key not in across]
            found["pivotConfig"] = {"columns": across, "rows": down}
        return found

    def _check(self, block: BlockJob, view: View, query: Query) -> None:
        if len(view.down) * max(len(view.across), 1) > LIMIT:
            raise CannotShow(f"it has more than {LIMIT} rows")
        if block.spec.type != "table":
            return
        rows = {
            tuple(key_text(view.cells[(row_place(at), name)]) for name in query.dimensions)
            for at in range(1, len(view.down) + 1)
        }
        if len(rows) < len(view.down):
            raise CannotShow("it repeats a row, and Lightdash shows equal rows once")

    def _title(self, block: BlockJob) -> str:
        """Return the name of a chart. Only a KPI has one of its own in the spec."""
        spec = block.spec
        if isinstance(spec, KpiBlock):
            return str(getattr(spec, f"label_{self.language}"))
        fields = [spec.y] if isinstance(spec, ChartBlock) else []
        if isinstance(spec, PivotBlock):
            fields = [item.field for item in spec.values]
        if fields:
            return ", ".join(self.job.label(name, self.language) for name in fields)
        return self.job.titles[self.language]

    def _config(
        self, block: BlockJob, view: View, query: Query
    ) -> tuple[dict[str, Any], list[str]]:
        """Return the chart itself, and the fields whose values become columns or series."""
        spec = block.spec
        if isinstance(spec, KpiBlock):
            label = {"label": self._title(block), "selectedField": query.metrics[spec.value]}
            return {"type": "big_number", "config": label | {"showBigNumberLabel": True}}, []
        if isinstance(spec, ChartBlock):
            across = [query.dimensions[spec.series]] if spec.series else []
            if spec.chart == "pie":
                config = {
                    "groupFieldIds": list(query.dimensions.values()),
                    "metricId": query.metrics[spec.y],
                    "showLegend": True,
                }
                return {"type": "pie", "config": config}, []
            return self._cartesian(spec, view, query), across
        shown = {
            key: {"name": self.job.label(name, self.language)}
            for name, key in (query.dimensions | query.metrics).items()
        }
        table: dict[str, Any] = {"columns": shown, "hideRowNumbers": True, "showTableNames": False}
        if rules := list(self._rules(query)):
            table["conditionalFormattings"] = rules
        if not isinstance(spec, PivotBlock):
            return {"type": "table", "config": table}, []
        table["showColumnCalculation"] = spec.totals.columns
        table["showRowCalculation"] = spec.totals.rows and bool(spec.columns)
        return {"type": "table", "config": table}, [query.dimensions[n] for n in spec.columns]

    def _cartesian(self, spec: ChartBlock, view: View, query: Query) -> dict[str, Any]:
        x, y = query.dimensions[spec.x], query.metrics[spec.y]
        groups: Sequence[tuple[Any, ...]] = view.across if spec.series else ((),)
        series: list[dict[str, Any]] = []
        for group in groups:
            shown: dict[str, Any] = {"field": y}
            if spec.series:
                key = query.dimensions[spec.series]
                shown["pivotValues"] = [{"field": key, "value": _plain(group[0])}]
            one: dict[str, Any] = {
                "type": SERIES[spec.chart],
                "encode": {"xRef": {"field": x}, "yRef": shown},
            }
            series.append(one | ({"areaStyle": {}} if spec.chart == "area" else {}))
        axes = [{"name": self.job.label(name, self.language)} for name in (spec.x, spec.y)]
        flipped = spec.chart == "bar"
        return {
            "type": "cartesian",
            "config": {
                "layout": {"xField": x, "yField": [y], "flipAxes": flipped},
                "eChartsConfig": {
                    "series": series,
                    "xAxis": [axes[1 if flipped else 0]],
                    "yAxis": [axes[0 if flipped else 1]],
                },
            },
        }

    def _rules(self, query: Query) -> Iterator[dict[str, Any]]:
        shown = query.dimensions | query.metrics
        for rule in self.job.formatting.conditional:
            if rule.column not in shown:
                continue
            sign = rule.when.rstrip("0123456789.- ")
            number = float(rule.when.removeprefix(sign))
            yield {
                "target": {"fieldId": shown[rule.column]},
                "color": COLORS[rule.style],
                "rules": [
                    {"id": f"{rule.column}-{rule.style}", "operator": OPERATORS[sign]}
                    | {"values": [int(number) if number.is_integer() else number]}
                ],
            }


def _markdown(text: str) -> dict[str, Any]:
    return {"type": "markdown", "properties": {"title": "", "content": text.strip()}}


def _filters(query: Query) -> dict[str, Any]:
    if query.filter is None:
        return {}
    rule = {"target": {"fieldId": query.filter}, "operator": "equals", "values": [True]}
    return {"dimensions": {"and": [rule]}}


def _plain(value: Any) -> Any:
    """Return a value as YAML and Lightdash know it."""
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value) if isinstance(value, bool) else value
