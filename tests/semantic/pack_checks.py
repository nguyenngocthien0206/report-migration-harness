"""What `test_retail_pack.py` and `test_telco_pack.py` share: reading a root pack and running it.

What a metric means is written in the test file of its pack, by hand. Nothing here lists a metric.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from estate_project import Results, parallel
from semantic_support import DEFAULT_BINDINGS, ROOT, Done, harness, read_yaml, root_copy

from harness.core.lint import lint

GROUPS = 4  # runs of `harness metrics test` side by side


def home(pack: str) -> Path:
    """The folder of a pack at the root."""
    return ROOT / "packs" / pack


def definition(pack: str, name: str) -> Any:
    """A metric file."""
    path = home(pack) / "metrics" / f"{name}.yaml"
    assert path.is_file(), f"the metric {name} is missing"
    return read_yaml(path)


def fixtures(pack: str, name: str) -> dict[str, Any]:
    """The fixtures that a metric lists, by case."""
    folder = home(pack) / "metrics"
    return {Path(p).stem: read_yaml(folder / p) for p in definition(pack, name)["fixtures"]}


def assert_glossary(pack: str) -> None:
    """Thirty terms or more, each in English and Vietnamese (SPEC 15.4)."""
    path = home(pack) / "glossary" / "terms.yaml"
    assert path.is_file()
    terms = read_yaml(path)["terms"]
    assert len(terms) >= 30
    ids = [term["id"] for term in terms]
    assert len(set(ids)) == len(ids)
    for term in terms:
        for key in ("term_en", "term_vi", "definition_en", "definition_vi"):
            assert str(term.get(key) or "").strip(), (term["id"], key)
        assert term["definition_en"] != term["definition_vi"], term["id"]


def assert_has_the_other_parts(pack: str) -> None:
    """Checks, parity profiles, source-system notes and a README in both languages."""
    provides = read_yaml(home(pack) / "pack.yaml")["provides"]
    assert provides["checks"]
    assert provides["parity_profiles"]
    assert [path for path in (home(pack) / "source-systems").glob("*") if path.is_file()]
    for name in ("README.md", "README.vi.md"):
        assert (home(pack) / name).is_file(), name


def lint_findings(pack: str) -> list[str]:
    """Every finding of the pack rules on the files of a pack. Lint only reads."""
    return [
        f"{f.rule} {f.location}: {f.message}"
        for f in lint(ROOT).findings
        if f.location.startswith(f"packs/{pack}/")
    ]


def run_groups(folder: Path, pack: str, names: Sequence[str]) -> Results[int, Done]:
    """`harness metrics test` on groups of metrics, side by side in copies of their own."""

    def run(index: int) -> Done:
        root = root_copy(folder / f"project-{index}")
        refs = [f"{pack}/{name}" for name in sorted(names)[index::GROUPS]]
        return harness(root, "metrics", "test", *refs)

    return parallel(
        {index: (lambda index=index: run(index)) for index in range(GROUPS)}, workers=GROUPS
    )


def assert_passed(runs: Results[int, Done], pack: str, names: Sequence[str], name: str) -> None:
    """Every fixture of a metric passed through both default bindings, which agree."""
    done = runs[sorted(names).index(name) % GROUPS]
    assert done.code in (0, 1), done.text
    data = done.data
    assert data["bindings"] == DEFAULT_BINDINGS
    ref = f"{pack}/{name}@1"
    mine = [case for case in data["cases"] if case["metric"] == ref]
    assert {(case["binding"], case["case"]) for case in mine} == {
        (binding, case) for binding in DEFAULT_BINDINGS for case in fixtures(pack, name)
    }
    assert [case for case in mine if not case["passed"]] == []
    assert [item for item in data["disagreements"] if item["metric"] == ref] == []
