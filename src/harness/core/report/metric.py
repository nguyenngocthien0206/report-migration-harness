"""A dataset `from: metric`: the mart column that holds the metric, as canonical SQL (Q-131).

A pack metric reaches a report through the mart column that names it (`harness.metricRef`), so the
report shows the numbers that parity and V8 checked. Rows are added up only when that is right: a
simple sum or count, over a column that is no period. Everything else is an error, never a guess.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from harness.core.artifacts.reporting import Dataset, MetricRequest
from harness.core.project import Project, custom_property, find
from harness.core.semantic.metrics import resolve
from harness.core.sql.expressions import column_names as names_in
from harness.core.transform.lookup import column_names, contract_of
from harness.errors import ConfigError

METRIC_REF = "harness.metricRef"
TARGET = "catalog/products/target/"
ADDITIVE = ("sum", "count")
PERIODS = ("month", "date", "quarter", "year", "week", "day")  # alone, or after a `_`
TIMES = ("date", "timestamp")
METRIC = "metric"


@dataclass(frozen=True, slots=True)
class Port:
    """An output port of a target product, with its contract."""

    ref: str
    name: str
    contract: str


def target_ports(project: Project) -> dict[str, Port]:
    """Return the output ports of the target products by `<product>/<port>`."""
    found = {}
    for product in project.of("product"):
        if not product.path.startswith(TARGET):
            continue
        for _, port in find(product.data, "outputPorts.*"):
            if isinstance(port, dict) and port.get("name") and port.get("contractId"):
                ref = f"{product.data.get('id')}/{port['name']}"
                found[ref] = Port(ref, str(port["name"]), str(port["contractId"]))
    return found


def metric_dataset(project: Project, report: str, dataset: Dataset) -> tuple[Port, str]:
    """Return the port that holds the metrics of a request, and the SQL over it."""
    request = dataset.request
    if request is None:
        raise ConfigError(f"{report}: the dataset `{dataset.name}` asks for no metric.")
    where = f"{report}, dataset `{dataset.name}`"
    if request.grain is not None:
        raise ConfigError(
            f"{where}: `grain` is not supported yet (Q-131). Keep the period of the mart in "
            "`dimensions` and add up in the block."
        )
    port, columns = _holder(project, where, request)
    contract = contract_of(project, port.contract)
    keys = _keys(contract)
    dropped = [key for key in keys if key not in request.dimensions]
    if dropped:
        periods = [name for name, kind in keys.items() if _is_period(name, kind)]
        _check_adds_up(project, where, request, dropped, periods)
        chosen = [f"sum({column}) as {column}" for column in columns]
    else:
        chosen = columns
    text = f"select {', '.join([*request.dimensions, *chosen])}\nfrom {port.name}"
    if request.filters:
        text += "\nwhere " + "\n  and ".join(f"({item})" for item in request.filters)
    if dropped and request.dimensions:
        text += f"\ngroup by {', '.join(request.dimensions)}"
    return port, text


def _keys(contract: Mapping[str, Any]) -> dict[str, str]:
    """Return the key columns with their logical types."""
    return {
        str(item.get("name")): str(item.get("logicalType"))
        for _, item in find(contract, "schema.*.properties.*")
        if isinstance(item, dict) and item.get("primaryKey") is True
    }


def _is_period(name: str, kind: str) -> bool:
    return kind in TIMES or name.rpartition("_")[2] in PERIODS


def _holder(project: Project, where: str, request: MetricRequest) -> tuple[Port, list[str]]:
    """Find the one port whose contract holds every metric, dimension and filter column."""
    needed = {*request.dimensions, *(name for text in request.filters for name in names_in(text))}
    found = []
    for _, port in sorted(target_ports(project).items()):
        contract = contract_of(project, port.contract)
        holders = {
            str(ref): str(column.get("name"))
            for _, column in find(contract, "schema.*.properties.*")
            if (ref := custom_property(column, METRIC_REF)) is not None
        }
        if set(request.metrics) <= set(holders) and needed <= set(column_names(contract)):
            found.append((port, [holders[ref] for ref in request.metrics]))
    if len(found) == 1:
        return found[0]
    listed = ", ".join(f"`{ref}`" for ref in request.metrics)
    if not found:
        raise ConfigError(
            f"{where}: no output port of a target product holds {listed} with "
            f"{', '.join(f'`{name}`' for name in sorted(needed)) or 'no dimension'}."
        )
    ports = ", ".join(f"`{port.ref}`" for port, _ in found)
    raise ConfigError(f"{where}: {listed} is in {ports}. Read one of them with `select`.")


def _check_adds_up(
    project: Project, where: str, request: MetricRequest, dropped: list[str], periods: list[str]
) -> None:
    if lost := [name for name in dropped if name in periods]:
        raise ConfigError(
            f"{where}: keep `{lost[0]}` in `dimensions`. A stock, such as subscribers at the "
            "start of a month, does not add up over periods."
        )
    for ref in request.metrics:
        metric = resolve(project, ref).metric
        if metric.type != "simple" or metric.measure is None or metric.measure.agg not in ADDITIVE:
            kind = metric.measure.agg if metric.measure else metric.type
            raise ConfigError(
                f"{where}: `{ref}` is a {kind} metric, which does not add up over "
                f"`{dropped[0]}`. Add it to `dimensions`, or show a `ratio` of two sums."
            )
