"""V7 quality: ODCS quality rules and pack checks on the built relations (SPEC 11, 13).

A pack check runs through an ODCS rule `{type: custom, engine: harness, implementation: {check:
<pack>/<id>, columns: {<check column>: <contract column>}, params: {...}}}` (Q-059). Only
findings of severity `error` fail the step.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from harness.core.lint.quality import ENGINE, pack_check
from harness.core.project import Project, custom_property
from harness.core.reference import PLATFORM, open_target, quote, relation
from harness.core.sql.files import render_text
from harness.core.transform.models import TransformJob
from harness.core.verify.build import Built
from harness.core.verify.quality import check_rule
from harness.core.verify.sandbox import refused
from harness.core.verify.steps import StepResult
from harness.errors import ConfigError, InfrastructureError
from harness.interfaces import Finding
from harness.interfaces.types import Severity

TIMEZONE = "harness.businessTimezone"


def quality_step(project: Project, built: Built, checks_schema: str) -> StepResult:
    """Run the quality rules of every built relation's contract, and the pack checks they name."""
    step = StepResult("V7")
    for name, reason in sorted(built.left_out.items()):
        step.notes.append(f"`{name}` was not built ({reason}), so its rules did not run.")
    for name in built.built:
        job = built.jobs[name]
        if not job.contract:
            continue  # a transform without output contract has no rules
        contract = _contract(project, job.contract)
        target = open_target(project.root, job.database, read_only=False)
        try:

            def query(sql: str, target: Any = target) -> list[tuple[Any, ...]]:
                return list(target.query(sql, max_rows=1).rows)

            table = relation(job.schema_name, job.name)
            for rule, column in _rules(contract, job):
                ident = str(rule.get("id") or rule.get("name") or rule.get("metric") or "rule")
                where = f"{job.contract}{'#' + column if column else ''}"
                if rule.get("type") == "text":
                    step.notes.append(f"`{ident}` of {where} is a text rule; a human reads it.")
                    continue
                try:
                    if rule.get("type") == "custom":
                        step.extend(
                            list(_custom(project, target, rule, ident, where, job, checks_schema))
                        )
                        continue
                    result = check_rule(query, rule, table, column)
                except InfrastructureError as error:
                    if not refused(error):
                        raise
                    step.add(
                        Finding(
                            rule="V7/quality",
                            severity="error",
                            message=f"Quality rule `{ident}` of {where} cannot run: {error}",
                            hint="Fix the rule's SQL: it runs on the reference engine, DuckDB.",
                            location=_path(project, job.contract),
                        )
                    )
                    continue
                if not result.passed:
                    step.add(
                        Finding(
                            rule="V7/quality",
                            severity=_severity(rule.get("severity")),
                            message=f"Quality rule `{ident}` of {where} fails: {result.detail}.",
                            hint=f"Fix the data or the transform; the rule is in contract "
                            f"`{job.contract}`.",
                            location=_path(project, job.contract),
                        )
                    )
        finally:
            target.close()
    return step


def _rules(
    contract: Mapping[str, Any], job: TransformJob
) -> Iterator[tuple[Mapping[str, Any], str | None]]:
    """The rules of the contract object that the transform writes, with their column."""
    objects = [item for item in contract.get("schema") or [] if isinstance(item, dict)]
    chosen = next(
        (o for o in objects if job.name in (o.get("physicalName"), o.get("name"))),
        objects[0] if objects else {},
    )
    for rule in chosen.get("quality") or []:
        if isinstance(rule, dict):
            yield rule, None
    for prop in chosen.get("properties") or []:
        if isinstance(prop, dict):
            for rule in prop.get("quality") or []:
                if isinstance(rule, dict):
                    yield rule, str(prop.get("name"))


def _custom(
    project: Project,
    target: Any,
    rule: Mapping[str, Any],
    ident: str,
    where: str,
    job: TransformJob,
    checks_schema: str,
) -> Iterator[Finding]:
    """Run a pack check named by a `custom` rule of engine `harness`; others are not run here."""
    if rule.get("engine") != ENGINE:
        yield Finding(
            rule="V7/quality",
            severity="warning",
            message=f"Quality rule `{ident}` of {where} runs on engine `{rule.get('engine')}`, "
            "which verify does not run.",
            hint="Run it with its own tool, or write it as a library or sql rule.",
            location=_path(project, job.contract),
        )
        return
    implementation = rule.get("implementation")
    if not isinstance(implementation, dict) or not isinstance(implementation.get("check"), str):
        raise ConfigError(f"`{ident}` of {where} names no pack check in `implementation.check`.")
    check = _check(project, implementation["check"])
    inputs = check.get("inputs") or {}
    if len(inputs) != 1:
        raise ConfigError(f"Pack check `{implementation['check']}` reads {len(inputs)} inputs.")
    ((alias, declared),) = inputs.items()
    columns = implementation.get("columns") or {}
    if set(columns) != set(declared):
        raise ConfigError(
            f"`{ident}` of {where} maps {sorted(columns)}; check `{implementation['check']}` "
            f"reads {sorted(declared)}."
        )
    view = f"{quote(checks_schema)}.{quote(_safe(ident))}"
    selected = ", ".join(
        f"{quote(str(source))} as {quote(str(name))}" for name, source in columns.items()
    )
    target.execute(f"create schema if not exists {quote(checks_schema)}")
    target.execute(
        f"create or replace view {view} as select {selected} "  # noqa: S608
        f"from {relation(job.schema_name, job.name)}"
    )
    sql = render_text(
        project,
        str(check.get("sql", "")),
        PLATFORM,
        {alias: f"{checks_schema}.{_safe(ident)}"},
        _timezone(project, job.contract),
        _parameters(check, implementation.get("params") or {}, ident),
    )
    count = int(target.query(f"select count(*) from ({sql})", max_rows=1).rows[0][0])  # noqa: S608
    if count:
        yield Finding(
            rule="V7/check",
            severity=_severity(rule.get("severity") or check.get("severity")),
            message=f"Pack check `{implementation['check']}` ({ident}) of {where} finds "
            f"{count} rows that break it.",
            hint=f"Read the rows with the check's SQL on {job.relation}; fix the data or the "
            "transform.",
            location=_path(project, job.contract),
        )


def _check(project: Project, name: str) -> Mapping[str, Any]:
    artifact = pack_check(project, name)
    if artifact is None:
        raise ConfigError(f"There is no pack check `{name}`; name it as `<pack>/<id>`.")
    return artifact.data


def _parameters(
    check: Mapping[str, Any], given: Mapping[str, Any], ident: str
) -> dict[str, tuple[str, Any]]:
    declared = check.get("params") or {}
    if unknown := sorted(set(given) - set(declared)):
        raise ConfigError(f"`{ident}` sets {unknown}, which the check does not declare.")
    found = {}
    for name, item in declared.items():
        value = given.get(name, (item or {}).get("default"))
        found[name] = (str((item or {}).get("type", "string")), value)
    return found


def _contract(project: Project, name: str | None) -> Mapping[str, Any]:
    found = project.named("contract", name) if name else []
    if not found:
        raise ConfigError(f"Contract `{name}` does not exist.")
    return found[0].data


def _path(project: Project, name: str | None) -> str:
    found = project.named("contract", name) if name else []
    return found[0].path if found else str(name or "")


def _timezone(project: Project, name: str | None) -> str | None:
    value = custom_property(_contract(project, name), TIMEZONE)
    return str(value) if value else None


def _severity(value: object) -> Severity:
    return "warning" if value == "warning" else "info" if value == "info" else "error"


def _safe(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.lower())
