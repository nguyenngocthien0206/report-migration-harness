"""Governance, recon, delivery and report rules: GOV-002 to GOV-004, REC-002, DLV-002, RPT-001."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date, timedelta

from harness.core.artifacts.knowledge import Rule
from harness.core.artifacts.platform import CanonicalFunction
from harness.core.governance.codeowners import PATH as CODEOWNERS
from harness.core.governance.codeowners import differs
from harness.core.governance.model import has_governance, load_governance
from harness.core.project import custom_property
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of
from harness.core.standards.registry import Context, Hit, number, rule, text
from harness.core.standards.rules.common import contract_id, contracts, documents, hit
from harness.errors import ConfigError

POLICIES = (
    "access_policy",
    "ai_usage_policy",
    "change_policy",
    "classification_policy",
    "purposes_policy",
    "residency_policy",
    "retention_policy",
)
RECON_INPUT = "recon_input"


@rule("GOV-002")
def retention_class(context: Context, item: Rule) -> Iterator[Hit]:
    """Every contract has a retention class (`lint` checks that the class exists)."""
    for contract, _ in contracts(context, item):
        if not text(custom_property(contract.data, "harness.retentionClass")):
            path = ("customProperties",) if "customProperties" in contract.data else ()
            yield hit(contract, path, contract=contract_id(contract))


@rule("GOV-003")
def review_dates(context: Context, item: Rule) -> Iterator[Hit]:
    """A policy past its review date is a warning, and an error after the grace period."""
    grace = timedelta(days=number(item, "grace_days", 30))
    for kind in POLICIES:
        for policy in documents(context, kind):
            due = _date(policy.data.get("review_date"))
            if due is None or context.today <= due:
                continue  # the schema reports a missing date
            late = context.today - due
            yield Hit(
                f"{policy.path}:{policy.document.line(('review_date',)) or 1}"
                if policy.document
                else policy.path,
                {"file": policy.path, "review_date": due.isoformat(), "days": late.days},
                target=policy.path,
                severity="error" if late > grace else "warning",
            )


def _date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


@rule("GOV-004")
def codeowners(context: Context, item: Rule) -> Iterator[Hit]:
    """CODEOWNERS is the file generated from `governance/roles.yaml`."""
    if not has_governance(context.project):
        return
    try:
        governance = load_governance(context.project)
    except (ConfigError, ValueError) as error:
        detail = f"CODEOWNERS cannot be compared, because the governance files are broken: {error}"
        hint = "Fix the governance files (`harness lint governance`), then regenerate CODEOWNERS."
        yield Hit(CODEOWNERS, {"detail": detail}, hint=hint)
        return
    path = context.root / CODEOWNERS
    current = path.read_text("utf-8") if path.is_file() else None
    if differs(current, governance):
        detail = "CODEOWNERS is not the file generated from governance/roles.yaml."
        yield Hit(CODEOWNERS, {"detail": detail})


@rule("REC-002")
def recon_rules(context: Context, item: Rule) -> Iterator[Hit]:
    """Tolerances above zero have reasons; filters and bridge predicates are canonical SQL."""
    try:
        functions = catalog_of(context.project)
    except ConfigError:
        functions = {}
    for recon in documents(context, "recon"):
        name = recon.data.get("id", recon.path)
        for index, measure in enumerate(recon.data.get("measures") or []):
            if not isinstance(measure, dict):
                continue
            loose = any(
                isinstance(measure.get(key), int | float) and measure[key] > 0
                for key in ("abs_tolerance", "rel_tolerance")
            )
            if loose and not text(measure.get("reason")):
                problem = (
                    f"measure '{measure.get('name')}' has a tolerance above 0 without a reason"
                )
                yield hit(recon, ("measures", index), recon=name, problem=problem)
        for path, predicate in _predicates(recon.data):
            for finding in _not_canonical(predicate, functions):
                problem = f"`{predicate}` is not canonical SQL: {finding}"
                yield hit(recon, path, recon=name, problem=problem)


def _predicates(data: dict[str, object]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    for side in ("left", "right"):
        value = data.get(side)
        if isinstance(value, dict) and isinstance(value.get("filter"), str):
            yield (side, "filter"), value["filter"]
    bridge = data.get("bridge")
    for index, entry in enumerate(bridge if isinstance(bridge, list) else []):
        if isinstance(entry, dict) and isinstance(entry.get("predicate"), str):
            yield ("bridge", index, "predicate"), entry["predicate"]


def _not_canonical(predicate: str, functions: Mapping[str, CanonicalFunction]) -> list[str]:
    """Check a predicate as the WHERE clause of a query over one input alias."""
    context = SqlContext(
        path="predicate",
        layer="recon",
        aliases=frozenset({RECON_INPUT}),
        parameters=frozenset(),
        functions=functions,
    )
    # Only parsed and checked, never executed.
    query = f"select 1 as found from {RECON_INPUT} where {predicate}"  # noqa: S608
    return [finding.message for finding in check_sql(query, context)]


@rule("DLV-002")
def group_recipients(context: Context, item: Rule) -> Iterator[Hit]:
    """Delivery recipients are governance groups, never addresses."""
    prefix = str(item.params.get("prefix", "group:"))
    for delivery in documents(context, "delivery"):
        recipients = delivery.data.get("recipients")
        for index, recipient in enumerate(recipients if isinstance(recipients, list) else []):
            if not str(recipient).startswith(prefix):
                name = delivery.data.get("id", delivery.path)
                yield hit(delivery, ("recipients", index), delivery=name, recipient=recipient)


@rule("RPT-001")
def report_sources(context: Context, item: Rule) -> Iterator[Hit]:
    """Report datasets read output ports of target products, or metrics."""
    ports = _output_ports(context)
    for report in documents(context, "report"):
        datasets = report.data.get("datasets")
        for index, dataset in enumerate(datasets if isinstance(datasets, list) else []):
            if not isinstance(dataset, dict):
                continue
            source = dataset.get("from")
            values = {"report": report.data.get("id"), "dataset": dataset.get("name")}
            if source == "metric" or source in ports:
                continue
            problem = f"`{source}` is not an output port of a target product"
            yield hit(report, ("datasets", index, "from"), **values, problem=problem)


def _output_ports(context: Context) -> set[str]:
    found: set[str] = set()
    for product in documents(context, "product"):
        if not product.path.startswith("catalog/products/target/"):
            continue
        ports = product.data.get("outputPorts")
        for port in ports if isinstance(ports, list) else []:
            if isinstance(port, dict) and isinstance(port.get("name"), str):
                found.add(f"{product.data.get('id')}/{port['name']}")
    return found
