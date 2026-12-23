"""The Ossie export lists unsupported constructs (Solved when 2; SPEC 10, 12, 24.7; D-004).

`ossie` is render_only, pinned to 0.1.1. Ossie 0.1.1 holds datasets of fields and metrics that are
one aggregate SQL expression each, so the export folds filters, rounding, parts and parameter
defaults into that expression and lists in `unsupported.yaml` whatever it cannot hold:
`{unsupported: [{metric: <ref>, construct, detail}]}`. Nothing may be dropped silently: every
construct of the canonical definition is either visible in the expression or listed.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from ruamel.yaml import YAML
from semantic_metrics import build_synthetic
from semantic_support import ROOT, Done, example_copy, harness, root_copy

from harness.core.project import Project
from harness.core.registry import load
from harness.core.semantic.job import semantic_job
from harness.core.semantic.metrics import ResolvedMetric, resolve_all

OSSIE = "ossie"
EXPORT = "ossie.yaml"
UNSUPPORTED = "unsupported.yaml"
SCHEMA = ROOT / "src/harness/bindings/semantic/ossie/osi-schema-0.1.1.json"
SCHEMA_SHA256 = "c1e9adec39562786aa78809665fba568797b15f4c53a0847d9cbcf2dead1bc94"
PARAMETER = re.compile(r":([a-z_][a-z0-9_]*)")


@dataclass(frozen=True, slots=True)
class Export:
    """One metric rendered with `ossie`."""

    metric: ResolvedMetric
    project: Project
    out: Path
    done: Done

    @property
    def document(self) -> Any:
        return YAML(typ="safe").load((self.out / EXPORT).read_text(encoding="utf-8"))

    @property
    def entries(self) -> list[dict[str, str]]:
        data = YAML(typ="safe").load((self.out / UNSUPPORTED).read_text(encoding="utf-8")) or {}
        return list(data.get("unsupported") or [])

    def constructs(self, ref: str) -> set[str]:
        return {str(item["construct"]) for item in self.entries if item["metric"] == ref}


def render_all(root: Path, folder: Path) -> dict[str, Export]:
    """Render every metric of a project with `ossie`, each into a folder of its own."""
    project = Project.load(root)
    found: dict[str, Export] = {}
    for item in resolve_all(project):
        out = folder / f"{item.pack}__{item.metric.id}"
        done = harness(root, "metrics", "render", item.ref, "--binding", OSSIE, "--out", str(out))
        found[item.ref] = Export(item, project, out, done)
    return found


@pytest.fixture(scope="module")
def core(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Export]]:
    folder = tmp_path_factory.mktemp("ossie-core")
    root = root_copy(folder / "project")
    exports = render_all(root, folder / "out")
    yield {ref: item for ref, item in exports.items() if ref.startswith("core/")}


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Export]]:
    folder = tmp_path_factory.mktemp("ossie-synthetic")
    root = example_copy(folder / "project")
    build_synthetic(root)
    yield render_all(root, folder / "out")


def schema() -> Any:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def own_parameters(item: ResolvedMetric) -> set[str]:
    """Parameters that the metric's own filters, measure or expression use."""
    definition = item.metric
    texts = [*definition.filters, definition.expression or ""]
    texts.append(definition.measure.expr if definition.measure else "")
    used = {name for text in texts for name in PARAMETER.findall(text)}
    return used & set(definition.parameters)


def job_items(export: Export) -> list[ResolvedMetric]:
    """The metric and its parts, parts first, as the job orders them."""
    job = semantic_job(export.project, export.metric, "duckdb")
    by_id: dict[str, ResolvedMetric] = {}

    def visit(item: ResolvedMetric) -> None:
        for part in item.parts.values():
            visit(part)
        by_id.setdefault(item.metric.id, item)

    visit(export.metric)
    return [by_id[item.id] for item in job.metrics]


def all_exports(core: dict[str, Export], synthetic: dict[str, Export]) -> list[Export]:
    return [*core.values(), *synthetic.values()]


# --- the export is valid Ossie 0.1.1 --------------------------------------------------------------


def test_the_vendored_schema_is_the_pinned_one() -> None:
    assert hashlib.sha256(SCHEMA.read_bytes()).hexdigest() == SCHEMA_SHA256


def test_core_has_metrics_to_export(core: dict[str, Export]) -> None:
    types = {item.metric.metric.type for item in core.values()}
    assert types == {"simple", "ratio", "derived", "cumulative"}, types


def test_every_metric_renders_with_exit_0_and_both_files(
    core: dict[str, Export], synthetic: dict[str, Export]
) -> None:
    for export in all_exports(core, synthetic):
        assert export.done.code == 0, (export.metric.ref, export.done.text)
        assert sorted(export.done.data["files"]) == sorted([EXPORT, UNSUPPORTED])
        first = (export.out / EXPORT).read_text(encoding="utf-8").splitlines()[0]
        assert first.startswith("#") and "generated by harness metrics render" in first


def test_every_export_validates_against_the_ossie_0_1_1_schema(
    core: dict[str, Export], synthetic: dict[str, Export]
) -> None:
    validator = jsonschema.Draft202012Validator(schema())
    for export in all_exports(core, synthetic):
        errors = [error.message for error in validator.iter_errors(export.document)]
        assert errors == [], (export.metric.ref, errors)
        assert export.document["version"] == "0.1.1"


def test_the_binding_validates_its_own_output(core: dict[str, Export]) -> None:
    binding = load("semantic", OSSIE)()
    for export in core.values():
        assert binding.validate(export.out) == [], export.metric.ref


def test_a_broken_export_is_reported_by_validate(core: dict[str, Export], tmp_path: Path) -> None:
    export = next(iter(core.values()))
    out = tmp_path / "broken"
    out.mkdir()
    document = export.document
    del document["version"]
    (out / EXPORT).write_text(json.dumps(document), encoding="utf-8")
    (out / UNSUPPORTED).write_bytes((export.out / UNSUPPORTED).read_bytes())
    findings = load("semantic", OSSIE)().validate(out)
    assert [f.rule for f in findings] and {f.rule for f in findings} == {"MOD-005"}


def test_every_metric_of_the_job_is_in_the_export_parts_first(
    core: dict[str, Export], synthetic: dict[str, Export]
) -> None:
    for export in all_exports(core, synthetic):
        (model,) = export.document["semantic_model"]
        assert model["name"] == export.metric.metric.id
        names = [item["name"] for item in model["metrics"]]
        assert names == [item.metric.id for item in job_items(export)], export.metric.ref
        for item in model["metrics"]:
            dialects = item["expression"]["dialects"]
            assert [d["dialect"] for d in dialects] == ["ANSI_SQL"], item
            assert dialects[0]["expression"].strip(), item


def test_datasets_name_the_entities_and_mark_time_fields(core: dict[str, Export]) -> None:
    for export in core.values():
        (model,) = export.document["semantic_model"]
        entities = export.metric.entities()
        assert sorted(d["name"] for d in model["datasets"]) == sorted(entities)
        for dataset in model["datasets"]:
            columns = entities[dataset["name"]].columns
            assert sorted(f["name"] for f in dataset["fields"]) == sorted(columns)
            for field in dataset["fields"]:
                is_time = (field.get("dimension") or {}).get("is_time") is True
                assert is_time == (columns[field["name"]] in ("date", "timestamp")), field


# --- unsupported constructs are listed (D-004) ----------------------------------------------------


def test_the_cumulative_window_is_listed(core: dict[str, Export]) -> None:
    ref = "core/gross_sales_amount_7d@1"
    assert "cumulative window" in core[ref].constructs(ref)


@pytest.mark.parametrize("name", ["net_sales_amount", "sales_per_paying_customer"])
def test_ratio_and_derived_list_the_metric_reference(core: dict[str, Export], name: str) -> None:
    ref = f"core/{name}@1"
    assert "metric reference" in core[ref].constructs(ref)


def test_a_parameter_is_listed_and_its_default_inlined(core: dict[str, Export]) -> None:
    ref = "core/gross_sales_amount@1"
    export = core[ref]
    assert "parameter" in export.constructs(ref)
    detail = " ".join(
        str(item["detail"])
        for item in export.entries
        if item["metric"] == ref and item["construct"] == "parameter"
    )
    assert "include_pending" in detail
    assert ":include_pending" not in (export.out / EXPORT).read_text(encoding="utf-8")


def test_no_construct_is_dropped_silently(
    core: dict[str, Export], synthetic: dict[str, Export]
) -> None:
    """Every construct Ossie 0.1.1 lacks is listed for the metric that has it, parts included;
    filters and rounding, which the expression can hold, are visible in it."""
    for export in all_exports(core, synthetic):
        (model,) = export.document["semantic_model"]
        expressions = {
            item["name"]: item["expression"]["dialects"][0]["expression"]
            for item in model["metrics"]
        }
        left = {name: PARAMETER.findall(text) for name, text in expressions.items()}
        assert {name: found for name, found in left.items() if found} == {}, export.metric.ref
        for item in job_items(export):
            ref, definition = item.ref, item.metric
            listed = export.constructs(ref)
            where = (export.metric.ref, ref, sorted(listed))
            assert "grain" in listed, where
            if definition.unit:
                assert "unit" in listed, where
            if definition.type == "cumulative" and definition.window:
                assert "cumulative window" in listed, where
            if definition.type in ("ratio", "derived"):
                assert "metric reference" in listed, where
            if own_parameters(item):
                assert "parameter" in listed, where
            expression = expressions[definition.id]
            if definition.rounding:
                assert "ROUND(" in expression.upper(), where
            for condition in definition.filters:
                columns = [
                    word
                    for word in re.findall(r"[a-z_][a-z0-9_]*", condition)
                    if item.entity and word in item.entity.columns
                ]
                assert all(column in expression for column in columns), (where, condition)


def test_synthetic_derived_window_and_parameter_metrics_are_listed(
    synthetic: dict[str, Export],
) -> None:
    assert "metric reference" in synthetic["retail-ecommerce/settled_amount@1"].constructs(
        "retail-ecommerce/settled_amount@1"
    )
    assert "cumulative window" in synthetic["retail-ecommerce/gross_3d@1"].constructs(
        "retail-ecommerce/gross_3d@1"
    )
    for name in ("settled_orders", "large_orders"):
        ref = f"retail-ecommerce/{name}@1"
        assert "parameter" in synthetic[ref].constructs(ref), ref


def test_unsupported_entries_are_complete_and_sorted(
    core: dict[str, Export], synthetic: dict[str, Export]
) -> None:
    for export in all_exports(core, synthetic):
        entries = export.entries
        assert entries, export.metric.ref  # grain is never expressible
        for item in entries:
            assert set(item) == {"metric", "construct", "detail"}, item
            assert all(str(value).strip() for value in item.values()), item
        keys = [(e["metric"], e["construct"], str(e["detail"])) for e in entries]
        assert keys == sorted(keys), export.metric.ref


def test_render_json_lists_the_unsupported_entries_as_text(core: dict[str, Export]) -> None:
    for export in core.values():
        lines = [f"{e['metric']}: {e['construct']} ({e['detail']})" for e in export.entries]
        assert export.done.data["unsupported"] == lines, export.metric.ref


def test_render_text_prints_each_unsupported_entry(tmp_path: Path) -> None:
    root = root_copy(tmp_path / "project")
    done = harness(
        root, "metrics", "render", "core/gross_sales_amount_7d", "--binding", OSSIE,
        "--out", str(tmp_path / "out"), json_output=False,
    )  # fmt: skip
    assert done.code == 0, done.text
    assert any(
        line.startswith("unsupported: core/gross_sales_amount_7d@1: cumulative window")
        for line in done.out.splitlines()
    ), done.out


def test_metrics_test_refuses_the_render_only_binding(tmp_path: Path) -> None:
    root = example_copy(tmp_path / "project")
    done = harness(root, "metrics", "test", "--all", "--binding", OSSIE)
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert "render_only" in done.data["error"]["message"]
