"""Registry behaviour: lookup, missing packages, discovery through entry points."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

from harness.core.registry import discover_bindings, is_installed, require
from harness.errors import BindingNotImplementedError, BindingNotInstalledError, ConfigError
from harness.interfaces import BindingInfo

MISSING = "no_such_package_for_tests"


def make_info(*modules: str, extra: str | None = None) -> BindingInfo:
    return BindingInfo(
        name="x", layer="transform", target_status="stub", extra=extra, modules=modules
    )


def hide(monkeypatch: pytest.MonkeyPatch, info: BindingInfo) -> None:
    """Make the packages of a binding look uninstalled, whatever the environment has."""
    for module in info.modules:
        # `None` in sys.modules makes both `import` and `find_spec` report a missing module.
        monkeypatch.setitem(sys.modules, module, None)


def test_binding_info_is_frozen_with_neutral_defaults() -> None:
    info = BindingInfo(name="x", layer="transform", target_status="stub")
    assert (info.implemented, info.extra, info.modules, info.source_types) == (False, None, (), ())
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.name = "y"  # type: ignore[misc]


def test_binding_without_packages_is_installed() -> None:
    assert is_installed(make_info()) is True


def test_binding_with_importable_packages_is_installed() -> None:
    assert is_installed(make_info("json", "tomllib")) is True


@pytest.mark.parametrize("modules", [(MISSING,), ("json", MISSING), (MISSING, "json")])
def test_one_missing_package_means_not_installed(modules: tuple[str, ...]) -> None:
    assert is_installed(make_info(*modules)) is False


def test_dotted_module_with_a_missing_parent_means_not_installed() -> None:
    # Namespace packages need this: `google` alone proves nothing about BigQuery.
    assert is_installed(make_info(f"{MISSING}.sub")) is False


@pytest.mark.parametrize(("layer", "name"), [("transform", "plain_sql"), ("ingestion", "kafka")])
def test_require_refuses_a_binding_without_code(layer: str, name: str) -> None:
    with pytest.raises(BindingNotImplementedError, match="not implemented yet") as caught:
        require(layer, name)
    assert caught.value.exit_code == 2


def test_require_names_the_install_command_when_the_extra_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = next(b for b in discover_bindings() if (b.layer, b.name) == ("transform", "dbt"))
    assert info.modules, "the dbt binding must declare the packages it needs"
    hide(monkeypatch, info)

    with pytest.raises(BindingNotInstalledError) as caught:
        require("transform", "dbt")

    message = str(caught.value)
    assert "dbt" in message
    assert "not installed" in message
    assert "uv sync --extra dbt" in message
    assert caught.value.exit_code == 2


def test_every_binding_with_packages_fails_clearly_when_they_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_packages = [b for b in discover_bindings() if b.modules]
    assert with_packages
    for info in with_packages:
        with monkeypatch.context() as patch:
            hide(patch, info)
            with pytest.raises(BindingNotInstalledError, match=f"uv sync --extra {info.extra}"):
                require(info.layer, info.name)


@pytest.mark.parametrize(
    ("layer", "name"),
    [
        ("transform", "no_such_binding"),
        ("no_such_layer", "dbt"),
        ("mdm", "anything"),
        ("ingestion", "dbt"),  # exists, but in another layer
    ],
)
def test_require_unknown_binding_is_a_config_error(layer: str, name: str) -> None:
    with pytest.raises(ConfigError) as caught:
        require(layer, name)
    assert not isinstance(caught.value, BindingNotInstalledError)


def add_distribution(folder: Path, modules: str, implemented: bool = False) -> None:
    """Write the smallest installed distribution that registers one binding."""
    info = folder / "fake_binding-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: fake-binding\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text(
        "[harness.bindings.transform]\nfake_tool = fake_binding:BINDING\n"
    )
    (folder / "fake_binding.py").write_text(
        "from harness.interfaces import BindingInfo\n"
        "BINDING = BindingInfo(name='fake_tool', layer='transform', target_status='stub',\n"
        f"    extra='fake', modules={modules}, implemented={implemented})\n"
    )


def test_a_third_party_binding_is_discovered_through_its_entry_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_distribution(tmp_path, modules=f"('{MISSING}',)")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "fake_binding", raising=False)

    assert "fake_tool" in [b.name for b in discover_bindings() if b.layer == "transform"]
    with pytest.raises(BindingNotInstalledError, match="uv sync --extra fake"):
        require("transform", "fake_tool")


def test_require_returns_an_implemented_and_installed_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_distribution(tmp_path, modules="('json',)", implemented=True)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "fake_binding", raising=False)

    info = require("transform", "fake_tool")
    assert (info.layer, info.name, info.implemented) == ("transform", "fake_tool", True)
