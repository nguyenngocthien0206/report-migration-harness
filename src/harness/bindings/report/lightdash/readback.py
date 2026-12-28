"""Reads the rendered files as Lightdash would: a dashboard, its charts, and the query of each.

There is no Lightdash here. The queries are built from the files alone, by the documented meaning of
dimensions, metrics, filters and totals, so a wrong metric or a lost filter gives other numbers.
What a server really accepts is checked in the problem `lightdash-live`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from itertools import product
from pathlib import Path
from typing import Any

from harness.core.connect import open_database
from harness.core.report.compute import place, row_place
from harness.core.report.models import LANGUAGES, Cells
from harness.core.writing import parsed
from harness.interfaces import ReportOutput, ShownBlock

LAYOUT = "layout.json"
AGGREGATES = {"average": "avg"}
PARAMETER = re.compile(r"\$\{lightdash\.parameters\.([a-z0-9_]+)\}")
METRIC = re.compile(r"\$\{([a-z0-9_]+)\}")


def read_files(out: Path, database: str, parameters: Mapping[str, Any]) -> list[ReportOutput]:
    """Read every dashboard, with the given values of the parameters."""
    layout = json.loads((out / LAYOUT).read_text("utf-8"))
    engine = open_database("report", f"duckdb:///{database}", "duckdb")
    try:
        return [_Reader(out, layout, engine, parameters).read(name) for name in LANGUAGES]
    finally:
        engine.close()


class _Reader:
    def __init__(
        self, out: Path, layout: Mapping[str, Any], engine: Any, given: Mapping[str, Any]
    ) -> None:
        self.out, self.layout, self.engine = out, layout, engine
        self.given = {layout["parameters"][name]: value for name, value in given.items()}
        self.models = {}
        for path in sorted((out / "dbt").glob("*.yml")):
            for model in parsed(path.read_text("utf-8"))["models"]:
                self.models[model["name"]] = model
        self.values: dict[str, Any] = {}

    def read(self, language: str) -> ReportOutput:
        """Read the dashboard of one language."""
        name = self.layout["dashboards"][language]
        board = self._file("dashboards", name)
        saved = {key: item["value"] for key, item in board["parameters"].items()}
        self.values = saved | {key: value for key, value in self.given.items() if key in saved}
        known = {inner: outer for outer, inner in self.layout["parameters"].items()}
        tabs = sorted(board["tabs"], key=lambda tab: tab["order"])
        order = {tab["slug"]: number for number, tab in enumerate(tabs)}
        tiles = sorted(board["tiles"], key=lambda tile: (order[tile["tabSlug"]], tile["y"]))
        return ReportOutput(
            language,
            board["name"],
            {known[key]: value for key, value in self.values.items()},
            tuple(self.layout["pages"][tab["slug"]] for tab in tabs),
            tuple(self._block(tile) for tile in tiles),
        )

    def _file(self, folder: str, name: str) -> Any:
        path = self.out / "lightdash" / folder / f"{name}.yml"
        return parsed(path.read_text("utf-8"))

    def _block(self, tile: Mapping[str, Any]) -> ShownBlock:
        page, name, kind = self.layout["blocks"][tile["tileSlug"]]
        if tile["type"] == "markdown":
            text = tile["properties"]["content"]
            if missing := self.layout["missing"].get(f"{page}/{name}"):
                return ShownBlock(page, name, kind, text=text, missing=missing)
            return ShownBlock(page, name, "text", text=text)
        slug = tile["properties"]["chartSlug"]
        chart = self._file("charts", slug)
        fields = {key: name for name, key in self.layout["fields"][slug].items()}
        cells = self._cells(chart, fields, kind)
        return ShownBlock(page, name, kind, cells, labels=_labels(chart, fields))

    def _cells(self, chart: Mapping[str, Any], fields: Mapping[str, str], kind: str) -> Cells:
        query, config = chart["metricQuery"], chart["chartConfig"]["config"]
        keys = query["dimensions"]
        across = (chart.get("pivotConfig") or {}).get("columns", [])
        down = [key for key in keys if key not in across]
        shown = _shown(chart["chartConfig"], query)
        cells: Cells = {}
        if kind == "table":
            for at, row in enumerate(self._rows(query, keys), 1):
                cells |= {(row_place(at), fields[key]): row[key] for key in [*keys, *shown]}
            return cells
        per_row = bool(config.get("showRowCalculation")) and bool(across)
        per_column = bool(config.get("showColumnCalculation")) and bool(down)
        for left, top in product((True, False), repeat=2):
            if (not left and not per_column) or (not top and not per_row):
                continue
            part = [*(down if left else []), *(across if top else [])]
            for row in self._rows(query, part):
                where = place([fields[key] for key in part], [row[key] for key in part])
                cells |= {(where, fields[key]): row[key] for key in shown}
        return cells

    def _rows(self, query: Mapping[str, Any], keys: Sequence[str]) -> list[dict[str, Any]]:
        """Run the query of a chart for some of its dimensions; a total has fewer of them."""
        model = self.models[query["exploreName"]]
        columns = [f"{self._dimension(model, key)} as {_quoted(key)}" for key in keys]
        columns += [f"{self._metric(model, key)} as {_quoted(key)}" for key in query["metrics"]]
        relation = ".".join(map(_quoted, self.layout["relations"][model["name"]]))
        sql = f"select {', '.join(columns)}\nfrom {relation} as data"
        rules = (query["filters"].get("dimensions") or {}).get("and", [])
        if rules:
            tests = [
                _rule(self._dimension(model, rule["target"]["fieldId"]), rule) for rule in rules
            ]
            sql += f"\nwhere {' and '.join(tests)}"
        if keys:
            sql += "\ngroup by all"
        sorts = [item for item in query["sorts"] if item["fieldId"] in {*keys, *query["metrics"]}]
        if sorts:
            listed = [
                f"{_quoted(item['fieldId'])} {'desc' if item['descending'] else 'asc'}"
                for item in sorts
            ]
            sql += f"\norder by {', '.join(listed)}"
        found = self.engine.query(sql, max_rows=query["limit"])
        return [dict(zip(found.columns, row, strict=True)) for row in found.rows]

    def _dimension(self, model: Mapping[str, Any], key: str) -> str:
        name = key.removeprefix(f"{model['name']}_")
        for column in model["columns"]:
            meta = column["config"]["meta"]
            if column["name"] == name:
                return f"data.{_quoted(name)}"
            if name in (more := meta.get("additional_dimensions") or {}):
                return PARAMETER.sub(self._value, more[name]["sql"]).replace("${TABLE}", "data")
        raise ValueError(f"`{model['name']}` has no dimension `{name}`.")

    def _value(self, found: re.Match[str]) -> str:
        return "'" + str(self.values[found[1]]).replace("'", "''") + "'"

    def _metric(self, model: Mapping[str, Any], key: str) -> str:
        name = key.removeprefix(f"{model['name']}_")
        for column in model["columns"]:
            found = (column["config"]["meta"].get("metrics") or {}).get(name)
            if found is not None:
                made = AGGREGATES.get(found["type"], found["type"])
                return f"{made}(data.{_quoted(column['name'])})"
        ratio = ((model.get("config") or {}).get("meta") or {}).get("metrics", {}).get(name)
        if ratio is None:
            raise ValueError(f"`{model['name']}` has no metric `{name}`.")
        return METRIC.sub(
            lambda part: self._metric(model, f"{model['name']}_{part[1]}"), ratio["sql"]
        )


def _shown(config: Mapping[str, Any], query: Mapping[str, Any]) -> list[str]:
    """Return the metrics that the chart draws, which may be fewer than it asks for."""
    inner = config["config"]
    if config["type"] == "big_number":
        return [inner["selectedField"]]
    if config["type"] == "pie":
        return [inner["metricId"]]
    if config["type"] == "cartesian":
        return list(inner["layout"]["yField"])
    return [key for key in inner["columns"] if key in query["metrics"]]


def _labels(chart: Mapping[str, Any], fields: Mapping[str, str]) -> dict[str, str]:
    """Return the titles that the chart gives to its fields."""
    kind, config = chart["chartConfig"]["type"], chart["chartConfig"]["config"]
    if kind == "big_number":
        return {fields[config["selectedField"]]: config["label"]}
    if kind == "pie":
        return {fields[config["metricId"]]: chart["name"]}
    if kind == "table":
        return {fields[key]: item["name"] for key, item in config["columns"].items()}
    layout, axes = config["layout"], config["eChartsConfig"]
    across, up = axes["xAxis"][0]["name"], axes["yAxis"][0]["name"]
    x, y = (up, across) if layout["flipAxes"] else (across, up)
    return {fields[layout["xField"]]: x, fields[layout["yField"][0]]: y}


def _rule(sql: str, rule: Mapping[str, Any]) -> str:
    if rule["operator"] != "equals" or rule["values"] != [True]:
        raise ValueError(f"The filter `{rule}` is not one that the harness writes.")
    return f"({sql})"


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
