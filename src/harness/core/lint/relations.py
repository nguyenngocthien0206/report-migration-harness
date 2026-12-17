"""References that depend on more than one field or file (SPEC 11, V2)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any

from harness.core.lint.contracts import (
    PLATFORM_KINDS,
    contract_kind,
    platform_path,
    server_platform,
)
from harness.core.lint.findings import finding
from harness.core.lint.hints import suggestion
from harness.core.lint.names import names_of
from harness.core.lint.references import RULE, missing, missing_file
from harness.core.loading import DataPath
from harness.core.project import Artifact, Project, find, texts
from harness.core.properties import harness_properties
from harness.core.registry import LAYERS
from harness.interfaces import Finding

type Check = Callable[[Project, Artifact], Iterator[Finding]]

METRIC = re.compile(r"[a-z0-9-]+/[a-z0-9_]+@\d+")
PROPERTY_TARGETS = {
    "harness.accessPolicy": "access policy",
    "harness.ingestionSpec": "ingestion spec",
    "harness.metricRef": "metric",
    "harness.replacedBy": "product",
    "harness.replaces": "product",
    "harness.retentionClass": "retention class",
    "harness.transform": "transform",
}
NODE_TARGETS = {
    "delivery": "delivery",
    "ingestion": "ingestion spec",
    "monitor": "monitor",
    "recon": "reconciliation",
    "report": "report",
    "transform": "transform",
}


def _among(
    artifact: Artifact, path: DataPath, name: Any, known: set[str], what: str, rule: str = RULE
) -> Iterator[Finding]:
    """Yield a finding when a name is not in a set that belongs to this artifact."""
    if isinstance(name, str) and name not in known:
        hint = suggestion(name, known, "Known")
        yield finding(artifact, path, rule, f"There is no {what} `{name}`.", hint)


def _properties(project: Project, artifact: Artifact) -> Iterator[Finding]:
    root: Any = artifact.kind
    for found in harness_properties(artifact.data, root):
        path = (*found.path, "value")
        value = found.value
        if found.key in PROPERTY_TARGETS and isinstance(value, str):
            yield from missing(project, artifact, path, value, PROPERTY_TARGETS[found.key])
        elif found.key == "harness.personalData":
            for _, purpose in find(value, "purpose.*"):
                yield from missing(project, artifact, path, str(purpose), "purpose")
        elif found.key == "harness.migratedFrom" and isinstance(value, str):
            name, _, version = value.partition("@")
            known = {
                f"{item}@{contract.data.get('version')}"
                for item, contract in project.by_id("contract").items()
                if item.startswith("legacy.")
            }
            if name not in project.by_id("contract") or not name.startswith("legacy."):
                yield from _among(artifact, path, value, known, "legacy contract version")
            legacy = project.by_id("contract").get(name)
            if legacy and version != legacy.data.get("version"):
                message = f"`{name}` has version {legacy.data.get('version')}, not {version}."
                yield finding(artifact, path, RULE, message, "Point to the approved version.")
        elif found.key == "harness.implementsReference" and isinstance(value, str):
            name, _, version = value.partition("@")
            known = {f"{item}@{version}" for item in project.provided("reference_contracts")}
            yield from _among(artifact, path, value, known, "reference entity")


def check_contract(project: Project, contract: Artifact) -> Iterator[Finding]:
    """Check platforms, classifications and the specs that produce the contract."""
    yield from _properties(project, contract)
    if contract_kind(contract) in PLATFORM_KINDS:
        for path, server in find(contract.data, "servers.*"):
            platform = server_platform(server)
            if platform is not None:
                where = (*path, *platform_path(server))
                yield from missing(project, contract, where, platform, "platform")
    for path, level in find(contract.data, "schema.*.properties.*.classification"):
        yield from missing(project, contract, path, str(level), "classification")
    name = contract.data.get("id")
    for key, kind, field in (
        ("harness.transform", "transform", "output.contract"),
        ("harness.ingestionSpec", "ingest", "landing.contract"),
    ):
        for found in harness_properties(contract.data, "contract"):
            spec = project.by_id(kind).get(str(found.value)) if found.key == key else None
            if spec and name not in texts(spec.data, field):
                message = f"`{found.value}` does not write `{name}`."
                hint = f"`{spec.path}` sets `{field}`. Make both agree."
                yield finding(contract, (*found.path, "value"), RULE, message, hint)


def check_product(project: Project, product: Artifact) -> Iterator[Finding]:
    """Check that ports point to contracts of the right kind (SPEC 5.2)."""
    yield from _properties(project, product)
    legacy = str(product.data.get("id", "")).startswith("legacy.")
    outputs = "legacy contract" if legacy else "mart contract"
    for pattern, target in (
        ("inputPorts.*.contractId", "in contract|land contract"),
        ("outputPorts.*.contractId", outputs),
    ):
        for path, value in find(product.data, pattern):
            yield from missing(project, product, path, str(value), target, "PRD-002")


def check_transform(project: Project, transform: Artifact) -> Iterator[Finding]:
    """Check that the SQL file is next to the spec."""
    for path, value in find(transform.data, "sql"):
        yield from missing_file(project, transform, path, value, transform.folder, "TRF-001")


def check_pipeline(project: Project, pipeline: Artifact) -> Iterator[Finding]:
    """Check nodes and edges."""
    for path, node in find(pipeline.data, "nodes.*"):
        kind, ref = (node.get("type"), node.get("ref")) if isinstance(node, dict) else (None, None)
        if not isinstance(ref, str) or kind not in NODE_TARGETS:
            continue
        where = (*path, "ref")
        domain = re.fullmatch(r"contracts:domain=(\S+)", ref)
        if kind == "monitor" and domain:
            known = project.values("contract", "domain")
            yield from _among(pipeline, where, domain[1], known, "contract domain")
        else:
            yield from missing(project, pipeline, where, ref, NODE_TARGETS[kind])
        if "binding" in node:
            yield from _node_binding(project, pipeline, path, node)
    nodes = set(texts(pipeline.data, "nodes.*.id"))
    for path, name in find(pipeline.data, "edges.*.*"):
        yield from _among(pipeline, path, name, nodes, "node")


def _node_binding(
    project: Project, pipeline: Artifact, path: DataPath, node: dict[str, Any]
) -> Iterator[Finding]:
    layers = {"recon": None, "monitor": "monitoring"}
    layer = layers.get(node["type"], node["type"])
    where = (*path, "binding")
    if layer is None:
        message = f"A `{node['type']}` node has no binding to choose."
        yield finding(pipeline, where, RULE, message, "Remove `binding`.")
    else:
        yield from missing(project, pipeline, where, str(node["binding"]), f"binding:{layer}")


def check_after(project: Project, artifact: Artifact) -> Iterator[Finding]:
    """Check that `schedule.after` is a node of the pipeline."""
    for path, name in find(artifact.data, "schedule.after"):
        pipeline = project.by_id("pipeline").get(artifact.data["schedule"].get("pipeline"))
        if pipeline:
            nodes = set(texts(pipeline.data, "nodes.*.id"))
            yield from _among(artifact, path, name, nodes, "node")


def check_recon(project: Project, recon: Artifact) -> Iterator[Finding]:
    """Check both sides: a contract, an ingestion spec or a control figure file."""
    yield from check_after(project, recon)
    known = names_of(project, "contract|ingestion spec")
    known |= {artifact.path for artifact in project.of("control_figure")}
    for side in ("left", "right"):
        for path, name in find(recon.data, f"{side}.ref"):
            what = "contract, ingestion spec or control figure file"
            yield from _among(recon, path, name, known, what)


def check_control_figure(project: Project, figures: Artifact) -> Iterator[Finding]:
    """Check the sign-off that approved the figures."""
    for path, value in find(figures.data, "sign_off"):
        yield from missing_file(project, figures, path, value, "")


def check_report(project: Project, report: Artifact) -> Iterator[Finding]:
    """Check that blocks use datasets of the report."""
    datasets = set(texts(report.data, "datasets.*.name"))
    for path, name in find(report.data, "pages.*.blocks.*.dataset"):
        yield from _among(report, path, name, datasets, "dataset")


def check_delivery(project: Project, delivery: Artifact) -> Iterator[Finding]:
    """Check that parameters are parameters of the delivered report."""
    for name in texts(delivery.data, "source.report"):
        report = project.by_id("report").get(name)
        if report:
            known = set(texts(report.data, "parameters.*.name"))
            for path, parameter in find(delivery.data, "source.parameters.@"):
                yield from _among(delivery, path, parameter, known, "report parameter")


def check_manifest(project: Project, manifest: Artifact) -> Iterator[Finding]:
    """Check files, ports and the presentation targets of a migration."""
    for field in ("ingestion", "transforms", "reports", "deliveries"):
        for path, value in find(manifest.data, f"{field}.*"):
            yield from missing_file(project, manifest, path, value, "")
    for pattern in (
        "legacy.bundle",
        "legacy.workbooks.*",
        "legacy.oracle.emulation",
        "legacy.oracle.snapshot",
        "history.*.signoff",
    ):
        for path, value in find(manifest.data, pattern):
            yield from missing_file(project, manifest, path, value, manifest.folder)
    for name in texts(manifest.data, "target.product"):
        product = project.by_id("product").get(name)
        if product:
            inputs = set(texts(product.data, "inputPorts.*.contractId"))
            outputs = set(texts(product.data, "outputPorts.*.contractId"))
            what = f"input port of `{name}` for"
            for path, value in find(manifest.data, "target.inputs.*"):
                yield from _among(manifest, path, value, inputs, what, "PRD-003")
            for path, value in find(manifest.data, "target.contract"):
                yield from _among(manifest, path, value, outputs, f"output port of `{name}` for")
    for path, value in find(manifest.data, "presentation.*.target_ref"):
        if isinstance(value, str) and METRIC.fullmatch(value):
            yield from missing(project, manifest, path, value, "metric")
        elif isinstance(value, str) and value.startswith("rpt."):
            yield from missing(project, manifest, path, value.partition("#")[0], "report")
    personas = set(texts(manifest.data, "security.personas.*.name"))
    for path, name in find(manifest.data, "uat.cases.*.persona"):
        yield from _among(manifest, path, name, personas, "persona")


def check_bundle(project: Project, bundle: Artifact) -> Iterator[Finding]:
    """Check the files next to an object bundle. Its paths start at the migration folder."""
    base = bundle.folder.removesuffix("/legacy")
    for pattern in ("object.definition_file", "workbooks.*.bundle"):
        for path, value in find(bundle.data, pattern):
            yield from missing_file(project, bundle, path, value, base)


def check_signoff(project: Project, signoff: Artifact) -> Iterator[Finding]:
    """Check the evidence files. Those in `build/` are not in Git."""
    for path, value in find(signoff.data, "approvals.*.evidence.*.path"):
        if not str(value).startswith("build/"):
            yield from missing_file(project, signoff, path, value, "")


def check_evidence(project: Project, evidence: Artifact) -> Iterator[Finding]:
    """Check the bindings that were used."""
    layers = set(LAYERS)
    for path, binding in find(evidence.data, "versions.bindings.*"):
        layer = binding.get("layer") if isinstance(binding, dict) else None
        if layer in layers:
            name = str(binding.get("name"))
            yield from missing(project, evidence, (*path, "name"), name, f"binding:{layer}")
        else:
            yield from _among(evidence, (*path, "layer"), layer, layers, "binding layer")


def check_config(project: Project, config: Artifact) -> Iterator[Finding]:
    """Check binding names per layer and the standards folder."""
    bindings = config.data.get("bindings")
    for layer, value in bindings.items() if isinstance(bindings, dict) else ():
        if layer not in set(LAYERS):
            continue  # the schema reports it
        depth = "*." if layer == "ingestion" else ""
        for pattern in ("default.*", "by_platform.*.*", "verify_with.*", "render.*", "export.*"):
            for path, name in find(value, depth + pattern):
                where = ("bindings", layer, *path)
                yield from missing(project, config, where, str(name), f"binding:{layer}")
        for path, name in find(value, f"{depth}by_platform.@"):
            where = ("bindings", layer, *path)
            yield from missing(project, config, where, name, "enabled platform")
    for path, value in find(config.data, "standards"):
        if isinstance(value, str) and not (project.root / value).is_dir():
            message = f"Folder `{value}` does not exist."
            yield finding(config, path, RULE, message, "Use `standards/`.")


def check_metric(project: Project, metric: Artifact) -> Iterator[Finding]:
    """Check entity, related metrics and fixture files, all inside the same pack."""
    pack = metric.path.split("/")[1]
    entities = {name for name in project.provided("reference_contracts")}
    for path, name in find(metric.data, "entity"):
        known = {item.partition("/")[2] for item in entities if item.startswith(f"{pack}/")}
        yield from _among(metric, path, name, known, f"reference entity of pack `{pack}`")
    siblings = {
        str(item.data.get("id")) for item in project.of("metric") if item.path.split("/")[1] == pack
    }
    for field in ("numerator", "denominator"):
        for path, name in find(metric.data, field):
            yield from _among(metric, path, name, siblings, f"metric of pack `{pack}`")
    for path, value in find(metric.data, "fixtures.*"):
        yield from missing_file(project, metric, path, value, metric.folder)


def check_fixture(project: Project, fixture: Artifact) -> Iterator[Finding]:
    """Check that the folder names a metric and that the inputs are reference entities."""
    _, pack, *_, metric, _ = fixture.path.split("/")
    if f"packs/{pack}/metrics/{metric}.yaml" not in project.artifacts:
        message = f"There is no metric `{metric}` in pack `{pack}`."
        yield finding(fixture, (), RULE, message, "The folder name is the metric id.")
    prefix = f"{pack}/"
    provided = project.provided("reference_contracts")
    known = {item.removeprefix(prefix) for item in provided if item.startswith(prefix)}
    for path, name in find(fixture.data, "inputs.@"):
        yield from _among(fixture, path, name, known, f"reference entity of pack `{pack}`")


def check_refdata(project: Project, refdata: Artifact) -> Iterator[Finding]:
    """Check that the data file is next to the spec."""
    for path, value in find(refdata.data, "data_file"):
        yield from missing_file(project, refdata, path, value, refdata.folder)


def check_waivers(project: Project, waivers: Artifact) -> Iterator[Finding]:
    """Check that each waiver names an artifact, and a column of it after `#`."""
    known = {
        name: artifact
        for artifact in project.artifacts.values()
        for name in (artifact.path, artifact.data.get("id"))
        if isinstance(name, str)
    }
    for path, value in find(waivers.data, "waivers.*.target"):
        name, _, part = str(value).partition("#")
        yield from _among(waivers, path, name, set(known), "artifact")
        target = known.get(name)
        if part and target and target.kind == "contract":
            columns = set(texts(target.data, "schema.*.properties.*.name"))
            yield from _among(waivers, path, part, columns, f"column of `{name}` called")


CHECKS: dict[str, Check] = {
    "bundle": check_bundle,
    "config": check_config,
    "contract": check_contract,
    "control_figure": check_control_figure,
    "delivery": check_delivery,
    "evidence": check_evidence,
    "manifest": check_manifest,
    "metric": check_metric,
    "metric_fixture": check_fixture,
    "monitor": check_after,
    "pipeline": check_pipeline,
    "product": check_product,
    "recon": check_recon,
    "refdata": check_refdata,
    "report": check_report,
    "signoff": check_signoff,
    "transform": check_transform,
    "waivers": check_waivers,
}


def check_relations(project: Project, artifact: Artifact) -> Iterator[Finding]:
    """Yield broken references of one artifact that need more than a name lookup."""
    check = CHECKS.get(artifact.kind)
    if check:
        yield from check(project, artifact)
