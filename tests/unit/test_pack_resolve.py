"""Resolving the pins of `harness.yaml` with `depends_on` (SPEC 15.1).

Errors are `ConfigError` (exit 2) and name the pack.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.core.artifacts.config import PackPin
from harness.core.config import load_config
from harness.core.packs.resolve import resolve
from harness.core.project import Project
from harness.errors import ConfigError
from packs_support import pack_yaml


def project_of(files: dict[str, str]) -> Project:
    """Return a project held in memory: `packs/<name>/pack.yaml` -> text."""
    return Project.build(Path("/synthetic"), files, files.__getitem__)


def packs(*texts: str) -> Project:
    files = {}
    for text in texts:
        name = text.partition("\n")[0].removeprefix("name: ")
        files[f"packs/{name}/pack.yaml"] = text
    return project_of(files)


def pins(*items: tuple[str, str]) -> list[PackPin]:
    return [PackPin(name=name, version=version) for name, version in items]


def refused(project: Project, wanted: list[PackPin]) -> str:
    with pytest.raises(ConfigError) as caught:
        resolve(project, wanted)
    assert caught.value.exit_code == 2
    return str(caught.value)


# --- what resolves ----------------------------------------------------------------------------


def test_example_project_resolves_its_pins(examples: Path) -> None:
    found = resolve(Project.load(examples), load_config(examples, {}).packs)
    assert [p.name for p in found] == ["core", "marketing", "retail-ecommerce", "telco"]
    by_name = {p.name: p for p in found}
    assert by_name["core"].pinned == "^1.0"
    assert by_name["core"].required_by == ("retail-ecommerce",)
    assert by_name["retail-ecommerce"].required_by == ()
    assert by_name["retail-ecommerce"].version == "1.0.0"
    assert by_name["retail-ecommerce"].status == "stable"
    assert by_name["retail-ecommerce"].folder == "packs/retail-ecommerce"


def test_result_is_sorted_by_name_whatever_the_pin_order() -> None:
    project = packs(pack_yaml("zeta"), pack_yaml("alpha"), pack_yaml("mid"))
    found = resolve(project, pins(("zeta", "^1.0"), ("alpha", "^1.0"), ("mid", "^1.0")))
    assert [p.name for p in found] == ["alpha", "mid", "zeta"]


def test_pack_pulled_in_by_depends_on_is_resolved_without_a_pin() -> None:
    project = packs(pack_yaml("base"), pack_yaml("shop", depends_on=(("base", "^1.0"),)))
    found = {p.name: p for p in resolve(project, pins(("shop", "^1.0")))}
    assert set(found) == {"base", "shop"}
    assert found["base"].pinned is None
    assert found["base"].required_by == ("shop",)
    assert found["shop"].pinned == "^1.0"
    assert found["shop"].required_by == ()


def test_pinned_and_depended_pack_keeps_its_pin_and_its_dependents() -> None:
    project = packs(pack_yaml("base"), pack_yaml("shop", depends_on=(("base", "^1.0"),)))
    found = {p.name: p for p in resolve(project, pins(("shop", "^1"), ("base", "~1.0")))}
    assert found["base"].pinned == "~1.0"
    assert found["base"].required_by == ("shop",)


def test_required_by_is_sorted_and_counts_each_dependent_once() -> None:
    project = packs(
        pack_yaml("base"),
        pack_yaml("zulu", depends_on=(("base", "^1.0"),)),
        pack_yaml("alpha", depends_on=(("base", ">=1.0.0"), ("base", "^1"))),
    )
    found = {p.name: p for p in resolve(project, pins(("zulu", "^1.0"), ("alpha", "^1.0")))}
    assert found["base"].required_by == ("alpha", "zulu")


def test_transitive_dependencies_are_pulled_in() -> None:
    project = packs(
        pack_yaml("a", depends_on=(("b", "^1.0"),)),
        pack_yaml("b", depends_on=(("c", "^0.3"),)),
        pack_yaml("c", version="0.3.4"),
    )
    found = {p.name: p for p in resolve(project, pins(("a", "^1.0")))}
    assert sorted(found) == ["a", "b", "c"]
    assert found["c"].required_by == ("b",)
    assert found["c"].pinned is None


def test_diamond_is_not_a_cycle() -> None:
    project = packs(
        pack_yaml("top", depends_on=(("left", "^1.0"), ("right", "^1.0"))),
        pack_yaml("left", depends_on=(("bottom", "^1.0"),)),
        pack_yaml("right", depends_on=(("bottom", "^1.0"),)),
        pack_yaml("bottom"),
    )
    found = {p.name: p for p in resolve(project, pins(("top", "^1.0")))}
    assert found["bottom"].required_by == ("left", "right")


def test_unpinned_pack_in_the_folder_is_not_resolved() -> None:
    project = packs(pack_yaml("used"), pack_yaml("unused"))
    assert [p.name for p in resolve(project, pins(("used", "^1.0")))] == ["used"]


# --- what is refused --------------------------------------------------------------------------


def test_pinned_pack_without_pack_yaml_is_refused() -> None:
    message = refused(packs(pack_yaml("real")), pins(("real", "^1.0"), ("ghost", "^1.0")))
    assert "ghost" in message


def test_depended_pack_without_pack_yaml_is_refused() -> None:
    project = packs(pack_yaml("shop", depends_on=(("phantom", "^1.0"),)))
    assert "phantom" in refused(project, pins(("shop", "^1.0")))


def test_broken_pack_yaml_is_refused() -> None:
    project = project_of({"packs/torn/pack.yaml": "name: torn\nversion: [1.0.0\n"})
    assert "torn" in refused(project, pins(("torn", "^1.0")))


def test_pin_that_the_version_does_not_meet_is_refused() -> None:
    message = refused(packs(pack_yaml("shop", version="0.1.0")), pins(("shop", "^1.0")))
    assert "shop" in message
    assert "^1.0" in message
    assert "0.1.0" in message
    assert "harness.yaml" in message


def test_depends_on_that_the_version_does_not_meet_names_who_asks() -> None:
    project = packs(
        pack_yaml("base", version="1.4.0"),
        pack_yaml("shop", depends_on=(("base", "^2.0"),)),
    )
    message = refused(project, pins(("shop", "^1.0"), ("base", "^1.0")))
    assert "base" in message
    assert "shop" in message
    assert "^2.0" in message
    assert "1.4.0" in message


def test_zero_major_caret_does_not_accept_the_next_minor() -> None:
    project = packs(pack_yaml("base", version="0.2.0"))
    assert "base" in refused(project, pins(("base", "^0.1")))


@pytest.mark.parametrize("constraint", ["1.0.0", "1.0", "latest", "^x"])
def test_bad_pin_constraint_is_a_config_error_naming_the_pack(constraint: str) -> None:
    assert "shop" in refused(packs(pack_yaml("shop")), pins(("shop", constraint)))


def test_cycle_is_refused_and_listed() -> None:
    project = packs(
        pack_yaml("a", depends_on=(("b", "^1.0"),)),
        pack_yaml("b", depends_on=(("c", "^1.0"),)),
        pack_yaml("c", depends_on=(("a", "^1.0"),)),
    )
    message = refused(project, pins(("a", "^1.0")))
    assert "cycle" in message.lower()
    for name in ("a", "b", "c"):
        assert f"{name} ->" in message or f"-> {name}" in message


def test_pack_depending_on_itself_is_a_cycle() -> None:
    project = packs(pack_yaml("selfish", depends_on=(("selfish", "^1.0"),)))
    message = refused(project, pins(("selfish", "^1.0")))
    assert "cycle" in message.lower()
    assert "selfish" in message


def test_pack_for_another_harness_version_is_refused() -> None:
    project = packs(pack_yaml("future", harness=">=99.0"))
    message = refused(project, pins(("future", "^1.0")))
    assert "future" in message
    assert "harness" in message
    assert ">=99.0" in message


def test_dependency_for_another_harness_version_is_refused() -> None:
    project = packs(
        pack_yaml("old", harness="<0.0.1"),
        pack_yaml("shop", depends_on=(("old", "^1.0"),)),
    )
    assert "old" in refused(project, pins(("shop", "^1.0")))


def test_current_harness_meets_the_requirement_of_the_skeleton_packs(repo_root: Path) -> None:
    found = resolve(Project.load(repo_root), load_config(repo_root, {}).packs)
    assert {p.name for p in found} >= {"core", "retail-ecommerce", "telco", "marketing"}
