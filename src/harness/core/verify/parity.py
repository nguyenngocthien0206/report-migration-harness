"""V9 parity: every case of the parity spec, oracle against the built mart (SPEC 11, 11.1)."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

from pydantic import TypeAdapter, ValidationError

from harness.core.artifacts.migration import AcceptedDifference, Parity
from harness.core.legacy_oracle import run_oracle
from harness.core.parity.compare import CaseResult, Side, compare_case
from harness.core.parity.masked import compared_masks
from harness.core.parity.report import diff_csv, diff_name, parity_markdown
from harness.core.parity.spec import resolve
from harness.core.project import Artifact, Project, custom_property
from harness.core.reference import PLATFORM, open_target, relation
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of, render_text
from harness.core.verify.build import Built
from harness.core.verify.scope import EVIDENCE
from harness.core.verify.steps import StepResult
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Finding

ALIAS = "mart"
TIMEZONE = "harness.businessTimezone"
DIFFS = "diffs"
REPORT = "parity.md"
ACCEPTED = TypeAdapter(list[AcceptedDifference])


def parity_step(
    project: Project,
    manifest: Artifact,
    built: Built,
    environ: Mapping[str, str],
    *,
    binding_diverged: bool,
) -> tuple[StepResult, list[dict[str, Any]]]:
    """Run V9 and write `parity.md` and `diffs/`; return the step and the evidence cases."""
    step = StepResult("V9")
    migration = str(manifest.data.get("id"))
    if manifest.data.get("parity") is None:
        return step.skip("Not run: no `parity` block yet; it is required from `specified`."), []
    parity = resolve(project, manifest)
    target = manifest.data.get("target") or {}
    contract_name = str(target.get("contract") or "")
    contract = project.by_id("contract").get(contract_name)
    if contract is None:
        raise ConfigError(f"{migration}: the target contract `{contract_name}` does not exist.")
    job = built.jobs.get(str(target.get("transform") or ""))
    if job is None or job.id not in built.built:
        return step.skip("Not run: the target transform was not built."), []
    accepted = accepted_of(migration, manifest.data.get("accepted_differences"))
    masked = compared_masks(project, manifest, contract.data)
    oracle = (manifest.data.get("legacy") or {}).get("oracle") or {}
    primary = str(oracle.get("mode") or "")
    # SPEC 6.6: the workbook snapshot is compared too, reported separately, gating only if set.
    separate = (
        ["workbook_snapshot"]
        if oracle.get("workbook_snapshot") and primary != ("workbook_snapshot")
        else []
    )
    results: list[tuple[CaseResult, str]] = []
    cases: list[dict[str, Any]] = []
    for case in parity.cases:
        where = f"{manifest.path}#parity.cases.{case.name}"
        try:
            rows = target_rows(project, parity, contract.data, job, case.target_filter, migration)
        except CheckFailedError as error:
            step.add(_failure("V9/target", f"Case `{case.name}`: {error}", TOO_MANY, where))
            continue
        for mode in [None, *separate]:
            try:
                answer = run_oracle(project, migration, case.name, mode=mode, env=environ)
            except CheckFailedError as error:
                label = f"Case `{case.name}`" + (f" ({mode})" if mode else "")
                message = f"{label}: the oracle cannot answer: {error}"
                step.add(_failure("V9/oracle", message, UNANSWERED, where, gating=mode is None))
                continue
            result = compare_case(
                parity,
                case.name,
                Side(tuple(answer.columns), tuple(answer.rows)),
                rows,
                accepted if mode is None else (),
                binding_diverged=binding_diverged,
                masked=masked,
            )
            if mode is not None:
                result = _separate(result, mode, gating=answer.gating)
            step.extend([_located(f, manifest.path) for f in result.findings])
            results.append((result, answer.mode))
            cases.append(_evidence(result, answer.mode, parity, masked))
    step.artifacts += _write(project, manifest, parity, results, masked, primary)
    return step, cases


TOO_MANY = "Narrow the case with `target_filter` or raise `parity.max_rows`."
UNANSWERED = "The legacy answer must be reproducible before parity means anything."


def _failure(rule: str, message: str, hint: str, where: str, *, gating: bool = True) -> Finding:
    return Finding(
        rule=rule,
        severity="error" if gating else "warning",
        message=message,
        hint=hint,
        location=where,
    )


def _separate(result: CaseResult, mode: str, *, gating: bool) -> CaseResult:
    """A comparison with the workbook snapshot: its findings warn unless it is gating."""
    label = mode.replace("_", " ")
    findings = tuple(
        Finding(
            rule=finding.rule,
            severity=finding.severity if gating else "warning",
            message=f"Against the {label}: {finding.message}",
            hint=finding.hint,
            location=finding.location,
        )
        for finding in result.findings
    )
    return replace(result, findings=findings)


def accepted_of(migration: str, data: Any) -> list[AcceptedDifference]:
    """Read the `accepted_differences` of a manifest."""
    try:
        return ACCEPTED.validate_python(data or [])
    except ValidationError as error:
        raise ConfigError(f"{migration}: `accepted_differences` is not valid: {error}") from error


def _located(finding: Finding, path: str) -> Finding:
    return Finding(
        rule=finding.rule,
        severity=finding.severity,
        message=finding.message,
        hint=finding.hint,
        location=f"{path}#{finding.location}" if finding.location else path,
    )


def target_rows(
    project: Project,
    parity: Parity,
    contract: Mapping[str, Any],
    job: Any,
    target_filter: str | None,
    migration: str,
) -> Side:
    """Step 2: the mapped columns of the built mart, filtered by the case (canonical SQL)."""
    columns = [*parity.keys.values(), *(m.column for m in parity.measures.values())]
    columns += list(parity.attributes.values())
    sql = f"select {', '.join(columns)} from {ALIAS}"  # noqa: S608 - checked as canonical SQL
    if target_filter:
        sql += f" where {target_filter}"
    timezone = custom_property(contract, TIMEZONE)
    context = SqlContext(
        path=f"{migration}: parity target_filter",
        layer="parity",
        aliases=frozenset({ALIAS}),
        parameters=frozenset(),
        functions=catalog_of(project),
        business_timezone=timezone if isinstance(timezone, str) else None,
        columns=_logical(contract),
    )
    findings = check_sql(sql, context)
    if findings:
        problems = "; ".join(f.message for f in findings)
        raise ConfigError(f"{migration}: a `target_filter` is not canonical SQL: {problems}")
    rendered = render_text(
        project,
        sql,
        PLATFORM,
        {ALIAS: relation(job.schema_name, job.name)},
        context.business_timezone,
        {},
    )
    engine = open_target(project.root, job.database)
    try:
        found = engine.query(rendered, max_rows=parity.max_rows)
    finally:
        engine.close()
    if found.truncated:
        raise CheckFailedError(
            f"the target returned more than {parity.max_rows} rows (`parity.max_rows`)."
        )
    names = tuple(columns)
    return Side(names, tuple(map(tuple, found.rows)))


def _logical(contract: Mapping[str, Any]) -> dict[str, str]:
    found = {}
    for item in contract.get("schema") or []:
        for prop in (item or {}).get("properties") or []:
            if isinstance(prop, Mapping) and isinstance(prop.get("name"), str):
                found[prop["name"]] = str(prop.get("logicalType") or "string")
    return found


def _evidence(result: CaseResult, mode: str, parity: Parity, masked: set[str]) -> dict[str, Any]:
    """The evidence of one case; the totals of a masked measure are left out (Q-084)."""
    hidden = {name for name, rule in parity.measures.items() if rule.column in masked}
    return {
        "name": result.name,
        "oracle_mode": mode,
        "legacy_rows": result.legacy_rows,
        "target_rows": result.target_rows,
        "matched": result.matched,
        "missing_in_target": result.missing_in_target,
        "missing_in_legacy": result.missing_in_legacy,
        "measure_failures": result.measure_failures,
        "accepted_applied": result.accepted_applied,
        "totals": {
            name: {"legacy": _number(legacy), "target": _number(target)}
            for name, (legacy, target) in result.totals.items()
            if name not in hidden
        },
    }


def _number(value: Any) -> int | float | None:
    """A total for JSON: an exact int when whole, else a float."""
    if value is None:
        return None
    number = Decimal(value) if not isinstance(value, Decimal) else value
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def _write(
    project: Project,
    manifest: Artifact,
    parity: Parity,
    results: list[tuple[CaseResult, str]],
    masked: set[str],
    primary: str,
) -> list[str]:
    """Write `parity.md` and one CSV per comparison; old diffs go first."""
    folder = project.root / manifest.folder / EVIDENCE
    shutil.rmtree(folder / DIFFS, ignore_errors=True)
    (folder / DIFFS).mkdir(parents=True, exist_ok=True)
    columns = {name: rule.column for name, rule in parity.measures.items()}
    written = [f"{EVIDENCE}/{REPORT}"]
    (folder / REPORT).write_text(
        parity_markdown(str(manifest.data.get("id")), results, masked, columns, primary),
        encoding="utf-8",
    )
    for result, mode in results:
        name = f"{DIFFS}/{diff_name(result.name, mode, primary)}"
        (folder / name).write_text(diff_csv(result, masked), encoding="utf-8")
        written.append(f"{EVIDENCE}/{name}")
    return written
