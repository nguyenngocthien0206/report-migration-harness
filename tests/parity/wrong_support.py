"""Running wrong transforms: what the modules `test_wrong_transforms*.py` share.

Each golden is one verify of a copied project. They run side by side in fresh processes, once per
module, on copies of one workspace (`tests/conformance/verify/verify_support.py`). CI gives each
module a job of its own.
"""

from __future__ import annotations

import multiprocessing
import os
from collections.abc import Mapping
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from estate_project import TOKEN, Project
from parity_support import CATEGORIES
from root_migrations import ROOT
from ruamel.yaml import YAML
from verify_support import PRIVATE, folder_of

from harness.core.parity.wrong import WrongOutcome, check_wrong, load_wrong

type Outcomes = Mapping[str, Future[WrongOutcome]]

WRONG = ROOT / "tests" / "golden" / "wrong_transforms"
FILES = sorted(WRONG.rglob("*.yaml"))
# The steps that may fail before parity and then have to be named in `first`: V8 when the metric of
# the mart is wrong as well, V5b (dbt tests) when a row is there twice and breaks the primary key.
FIRST = ("V5b", "V8")


def files_of(prefix: str) -> dict[str, Path]:
    """The goldens of the migrations of one pack: `RET` -> `RET-001/no_vat.yaml`, ..."""
    names = {str(path.relative_to(WRONG)): path for path in FILES}
    return {name: path for name, path in names.items() if name.startswith(f"{prefix}-")}


def built_by(migration: str) -> set[str]:
    """The SQL files of the transforms that a manifest lists."""
    specs = raw(ROOT / folder_of(ROOT, migration) / "migration.yaml").get("transforms") or []
    return {f"{Path(spec).parent.as_posix()}/{raw(ROOT / spec)['sql']}" for spec in specs}


def raw(path: Path) -> dict[str, Any]:
    """A YAML file as plain data."""
    found: dict[str, Any] = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
    return found


def environment(home: Path) -> dict[str, str]:
    """What a verify run may see: no address, secret or setting of this machine."""
    full = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE) and "_URL" not in k}
    full.pop("WEB_ANALYTICS_TOKEN", None)
    return full | {
        "HOME": str(home),
        "NO_PROXY": "127.0.0.1,localhost",
        "WEB_ANALYTICS_TOKEN": TOKEN,
    }


def run_all(pristine: Project, jobs: Mapping[str, Path]) -> Outcomes:
    """One outcome per file, by its name in `jobs`."""
    base = pristine.root.with_name("runs")
    env = environment(pristine.home)
    pristine.home.mkdir(exist_ok=True)
    futures: dict[str, Future[WrongOutcome]] = {}
    with pytest.MonkeyPatch.context() as patch:
        for name in [n for n in os.environ if n not in env]:
            patch.delenv(name)
        for name, value in env.items():
            patch.setenv(name, value)
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=4, mp_context=context) as pool:
            for index, (key, path) in enumerate(sorted(jobs.items())):
                futures[key] = pool.submit(
                    check_wrong,
                    pristine.root,
                    load_wrong(path),
                    workdir=base / f"{index:02d}",
                    environ=env,
                )
            for future in futures.values():
                future.exception()  # wait; a failed job fails only the tests that read it
    return futures


def describe(outcome: WrongOutcome) -> str:
    return (
        f"first failed step {outcome.first_failed_step}, rules {list(outcome.rules)}, "
        f"messages {list(outcome.messages)}"
    )


def assert_as_expected(outcome: WrongOutcome, path: Path) -> None:
    """The mistake fails at its intended step with its intended hint, and with no earlier one."""
    expect = raw(path)["expect"]
    message = f"{path.relative_to(ROOT)} expects {expect}; got {describe(outcome)}"
    assert outcome.as_expected, message
    assert outcome.first_failed_step == expect.get("first", expect["step"]), message
    if expect["step"] == "V9":
        assert f"V9/{expect['hint']}" in outcome.rules, message
        named = {r.removeprefix("V9/") for r in outcome.rules} & set(CATEGORIES)
        earlier = set(CATEGORIES[: CATEGORIES.index(expect["hint"])])
        assert not named & earlier, f"an earlier category was diagnosed: {message}"
    elif expect["step"] == "V7":  # the quality rule is named in the message
        assert any(expect["rule"] in text for text in outcome.messages), message
    else:  # the step fails for this rule and for nothing else
        assert set(outcome.rules) == {expect["rule"]}, message
