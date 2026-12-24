"""What uses a reference table, read from the specs alone (SPEC 33.2)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from harness.core.artifacts.governance import RefdataApproval
from harness.core.project import Project, custom_property, find, texts
from harness.core.transform.graph import build_order, upstream

FIGURES = "reconciliations/control_figures/"


@dataclass(frozen=True, slots=True)
class Consumers:
    """Everything downstream of a reference table, each list sorted, `transforms` in build order."""

    transforms: tuple[str, ...] = ()
    marts: tuple[tuple[str, str], ...] = ()  # transform and output contract
    metrics: tuple[str, ...] = ()
    reports: tuple[str, ...] = ()
    control_figures: tuple[str, ...] = ()
    figures_of: tuple[tuple[str, str], ...] = ()  # output contract and control figure

    def has_figures(self, contract: str) -> bool:
        """Tell whether a control figure is compared with this mart."""
        return any(name == contract for name, _ in self.figures_of)


def consumers_of(project: Project, name: str) -> Consumers:
    """Follow a reference table through transforms to marts, metrics, reports and figures."""
    reached = {name}
    for transform in build_order(project):
        if reached.intersection(upstream(project, transform)):
            reached.add(transform)
    transforms = tuple(t for t in build_order(project, reached - {name}) if t in reached - {name})
    specs = project.by_id("transform")
    marts = tuple(
        sorted(
            (transform, str((specs[transform].data.get("output") or {}).get("contract")))
            for transform in transforms
            if specs[transform].data.get("layer") == "mart"
        )
    )
    contracts = {contract for _, contract in marts}
    metrics = _metrics(project, contracts)
    figures = tuple(sorted(set(_figures(project, contracts))))
    return Consumers(
        transforms=transforms,
        marts=marts,
        metrics=tuple(sorted(metrics)),
        reports=tuple(sorted(_reports(project, contracts, metrics))),
        control_figures=tuple(sorted({figure for _, figure in figures})),
        figures_of=figures,
    )


def unlike_impact(project: Project, name: str, record: RefdataApproval) -> list[str]:
    """Return why the impact in a record cannot be the one of the project as it is now.

    This needs no data, so it also holds where nobody can compute the totals again, as in CI.
    """
    used = consumers_of(project, name)
    now = {contract for _, contract in used.marts}
    seen = {mart.contract for mart in record.impact.marts}
    found = []
    if now != seen:
        names = ", ".join(sorted(now ^ seen))
        found.append(f"The marts that read the table are not those of the record: {names}.")
    behind = sorted(
        mart.contract
        for mart in record.impact.marts
        if used.has_figures(mart.contract)
        and (mart.rows_added or mart.rows_removed or mart.rows_changed)
    )
    if behind and not record.impact.control_figures_moved:
        found.append(
            f"Rows of {', '.join(behind)} moved, which a control figure is compared with, but the "
            "record says that no control figure moved."
        )
    return found


def _metrics(project: Project, contracts: set[str]) -> set[str]:
    """The metrics that columns of these marts hold (`harness.metricRef`)."""
    found = set()
    for name in contracts:
        contract = project.by_id("contract").get(name)
        for _, column in find(contract.data if contract else {}, "schema.*.properties.*"):
            if isinstance(ref := custom_property(column, "harness.metricRef"), str):
                found.add(ref)
    return found


def _reports(project: Project, contracts: set[str], metrics: set[str]) -> Iterator[str]:
    """The reports whose datasets read a port of one of these marts, or one of the metrics."""
    ports = {
        f"{product.data.get('id')}/{port.get('name')}"
        for product in project.of("product")
        for _, port in find(product.data, "outputPorts.*")
        if isinstance(port, dict) and port.get("contractId") in contracts
    }
    for report in project.of("report"):
        read = set(texts(report.data, "datasets.*.from"))
        asked = set(texts(report.data, "datasets.*.request.metrics.*"))
        if read & ports or asked & metrics:
            yield str(report.data.get("id"))


def _figures(project: Project, contracts: set[str]) -> Iterator[tuple[str, str]]:
    """The control figures that an L4 reconciliation compares with one of these marts."""
    for recon in project.of("recon"):
        if recon.data.get("level") != "L4":
            continue
        refs = {*texts(recon.data, "left.ref"), *texts(recon.data, "right.ref")}
        for contract in refs & contracts:
            for figure in refs:
                if figure.startswith(FIGURES):
                    yield contract, figure
