"""Wrong transforms: each fails a named verify step with a named hint (SPEC 15.5, 24 criterion 4).

A file `tests/golden/wrong_transforms/<ID>/<name>.yaml` holds a plausible mistake (format of the
harness, Q-085):

```yaml
migration: RET-001
description: Rounds each order instead of the monthly sum.
covers: ["workbook:doanh_thu_theo_thang/formulas[0]"]   # read by LGC-003 (Q-065)
replaces: {transforms/mart/retail/mart_monthly_net_revenue.sql: "select ..."}
expect: {step: V9, hint: rounding}          # or {step: V7, rule: <quality rule id>}
```

For another step `rule` is the rule of its finding, such as `V8/fixture`.

A mistake in a pack metric fails V8 before parity sees it. `first: V8` says so: V8 must fail first,
and the step with its hint must fail as well.

The runner copies the project, writes the replacements and runs `harness verify` on the copy.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, ValidationError, model_validator

from harness.core.artifacts.base import Model
from harness.core.loading import DocumentError, load_document
from harness.core.parity.hints import CATEGORIES
from harness.core.verify.pipeline import run_verify
from harness.core.verify.steps import ORDER
from harness.errors import ConfigError

# Not part of a project: they are rebuilt or belong to the machine.
SKIPPED = (".git", ".venv", "build", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache")


class Expect(Model):
    """The step that must fail first, and what its findings must name."""

    step: Annotated[str, Field(pattern=r"^V\d+b?$")]
    hint: str | None = None
    rule: str | None = None
    first: str | None = None  # the step that fails before `step`, when it is not `step` itself

    @model_validator(mode="after")
    def _one_kind(self) -> Expect:
        if self.step not in ORDER:
            raise ValueError(f"`{self.step}` is not a verify step")
        if self.first is not None and (
            self.first not in ORDER or ORDER.index(self.first) >= ORDER.index(self.step)
        ):
            raise ValueError(f"`first` is a verify step before {self.step}")
        if (self.hint is None) == (self.rule is None):
            raise ValueError("give either `hint` (a category of step V9) or `rule`")
        if self.hint is not None and (self.step != "V9" or self.hint not in CATEGORIES):
            raise ValueError(f"`hint` is one of {', '.join(CATEGORIES)}, for step V9")
        return self


class WrongFile(Model):
    """The file format."""

    migration: Annotated[str, Field(pattern=r"^[A-Z]{2,5}-\d{3}$")]
    description: str
    covers: list[str] = Field(default_factory=list)
    replaces: Annotated[dict[str, str], Field(min_length=1)]
    expect: Expect


@dataclass(frozen=True, slots=True)
class WrongTransform:
    """One wrong transform, read from its file."""

    path: Path
    migration: str
    description: str
    covers: tuple[str, ...]
    replaces: Mapping[str, str]
    expect: Expect


@dataclass(frozen=True, slots=True)
class WrongOutcome:
    """What verify said about a wrong transform."""

    first_failed_step: str | None
    rules: tuple[str, ...]
    messages: tuple[str, ...]
    as_expected: bool


def load_wrong(path: Path) -> WrongTransform:
    """Read a wrong-transform file (exit 2 when it is not valid)."""
    try:
        data = load_document(path).data
        model = WrongFile.model_validate(data)
    except (DocumentError, ValidationError) as error:
        raise ConfigError(f"{path} is not a valid wrong transform: {error}") from error
    for target in model.replaces:
        if Path(target).is_absolute() or ".." in Path(target).parts:
            raise ConfigError(f"{path}: `{target}` must be a path inside the project.")
        if not target.endswith(".sql"):
            raise ConfigError(f"{path}: `{target}` is not a SQL file of a transform.")
    return WrongTransform(
        path, model.migration, model.description, tuple(model.covers), model.replaces, model.expect
    )


def _errors(step: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The rules and the messages of the errors of a step."""
    errors = [f for f in step.get("findings", []) if f.get("severity") == "error"]
    return tuple(str(f.get("rule")) for f in errors), tuple(str(f.get("message")) for f in errors)


def check_wrong(
    root: Path, wrong: WrongTransform, *, workdir: Path, environ: Mapping[str, str]
) -> WrongOutcome:
    """Copy the project to `workdir`, apply the mistake, verify, and judge the expectation."""
    if workdir.exists() and any(workdir.iterdir()):
        raise ConfigError(f"{workdir} must be empty: the project is copied there.")
    shutil.copytree(root, workdir, ignore=shutil.ignore_patterns(*SKIPPED), dirs_exist_ok=True)
    for target, sql in wrong.replaces.items():
        path = workdir / target
        if not path.is_file():
            raise ConfigError(f"{wrong.path}: `{target}` is not a file of the project.")
        path.write_text(sql if sql.endswith("\n") else sql + "\n", encoding="utf-8")
    outcome = run_verify(workdir, wrong.migration, environ=environ)
    steps = outcome.evidence["steps"]
    failed = next((step for step in steps if step["status"] == "fail"), None)
    if failed is None:
        return WrongOutcome(None, (), (), False)
    expect = wrong.expect
    if failed["id"] != (expect.first or expect.step):
        return WrongOutcome(failed["id"], *_errors(failed), False)
    if expect.first == "V8" and "V8/fixture" not in _errors(failed)[0]:
        # A V8 that cannot run a metric catches no mistake.
        return WrongOutcome(failed["id"], *_errors(failed), False)
    judged = next(step for step in steps if step["id"] == expect.step)
    rules, messages = _errors(judged)
    if judged["status"] != "fail":
        return WrongOutcome(failed["id"], rules, messages, False)
    if expect.hint is not None:
        matched = f"V9/{expect.hint}" in rules
    elif expect.step != "V7":
        matched = expect.rule in rules
    else:
        # V7 names the failing quality rule in its message only; a rule that cannot run is no
        # catch (Q-085).
        matched = any(
            rule == f"{expect.step}/quality"
            and message.startswith(f"Quality rule `{expect.rule}` ")
            and " fails: " in message
            for rule, message in zip(rules, messages, strict=True)
        )
    return WrongOutcome(failed["id"], rules, messages, matched)
