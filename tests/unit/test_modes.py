"""Solved when: build vs runtime mode. The environment wins over the settings file (D-043)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.core.modes import is_build, setting

SETTINGS = ".claude/settings.local.json"
MODE = "HARNESS_MODE"


def write_settings(root: Path, content: object) -> None:
    path = root / SETTINGS
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(json.dumps(content), encoding="utf-8")


def test_environment_is_read(tmp_path: Path) -> None:
    assert setting(tmp_path, MODE, {MODE: "build"}) == "build"
    assert is_build(tmp_path, {MODE: "build"})


def test_settings_file_is_read(tmp_path: Path) -> None:
    write_settings(tmp_path, {"env": {MODE: "build", "HARNESS_ALLOW_SPEC_EDIT": "1"}})
    assert setting(tmp_path, MODE, {}) == "build"
    assert setting(tmp_path, "HARNESS_ALLOW_SPEC_EDIT", {}) == "1"
    assert is_build(tmp_path, {})


@pytest.mark.parametrize("value", ["runtime", ""])
def test_environment_wins_over_the_settings_file(tmp_path: Path, value: str) -> None:
    """An empty variable is set, so it also wins. The hook behaves the same."""
    write_settings(tmp_path, {"env": {MODE: "build"}})
    assert setting(tmp_path, MODE, {MODE: value}) == value
    assert not is_build(tmp_path, {MODE: value})


def test_environment_can_turn_build_mode_on(tmp_path: Path) -> None:
    write_settings(tmp_path, {"env": {MODE: "runtime"}})
    assert is_build(tmp_path, {MODE: "build"})


def test_only_the_given_environment_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MODE, "build")
    assert setting(tmp_path, MODE, {}) == ""
    assert not is_build(tmp_path, {})


def test_settings_of_a_parent_folder_do_not_count(tmp_path: Path) -> None:
    write_settings(tmp_path, {"env": {MODE: "build"}})
    (tmp_path / "worktree").mkdir()
    assert not is_build(tmp_path / "worktree", {})


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{not json",
        b"\xff\xfe\x00",
        [],
        "build",
        None,
        {},
        {"env": None},
        {"env": []},
        {"env": "build"},
        {"env": {}},
        {MODE: "build"},  # outside the `env` block
    ],
)
def test_odd_settings_file_is_runtime_mode(tmp_path: Path, content: object) -> None:
    write_settings(tmp_path, content)
    assert setting(tmp_path, MODE, {}) == ""
    assert not is_build(tmp_path, {})


def test_missing_or_unreadable_settings_file_is_runtime_mode(tmp_path: Path) -> None:
    assert setting(tmp_path, MODE, {}) == ""
    (tmp_path / SETTINGS).mkdir(parents=True)
    assert setting(tmp_path, MODE, {}) == ""


@pytest.mark.parametrize("value", ["Build", "BUILD", " build", "build ", "builder", "1", "true"])
def test_only_the_exact_value_is_build_mode(tmp_path: Path, value: str) -> None:
    assert not is_build(tmp_path, {MODE: value})
    write_settings(tmp_path, {"env": {MODE: value}})
    assert not is_build(tmp_path, {})
