"""V10 security: what each persona of the manifest sees, old report against new mart (SPEC 11).

A persona is a user whose rows are limited. The legacy limits them with the parameters of the
persona, and the target with its canonical predicate. Every persona runs on every parity case, with
the comparison and the tolerances of V9.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from pydantic import TypeAdapter, ValidationError

from harness.core.artifacts.migration import AcceptedDifference, Parity, ParityCase, Persona
from harness.core.legacy_oracle import run_oracle
from harness.core.parity.compare import CaseResult, Side, compare_case
from harness.core.parity.report import masked_columns
from harness.core.parity.spec import resolve
from harness.core.project import Artifact, Project
from harness.core.transform.models import TransformJob
from harness.core.verify.build import Built
from harness.core.verify.parity import TOO_MANY, accepted_of, target_rows
from harness.core.verify.steps import StepResult
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Finding, Severity

PERSONAS = TypeAdapter(list[Persona])
FIXED = ("snapshot", "workbook_snapshot")  # answers that nobody can ask again as somebody else
HINT = (
    "Compare the persona's `target_filter` with the rows that the legacy shows for its `params`. "
    "Extra rows in the target mean that this user sees data they did not see before."
)
ORACLE_HINT = (
    "A persona needs an oracle that runs with its parameters: a legacy procedure in mode `live` "
    "or `emulated`."
)
EMPTY_HINT = "Choose a persona or a case with rows; two empty answers prove nothing."


def security_step(
    project: Project, manifest: Artifact, built: Built, environ: Mapping[str, str]
) -> StepResult:
    """Run V10 for every persona of `security.personas`."""
    step = StepResult("V10")
    personas = _personas(manifest)
    if not personas:
        step.notes.append("There are no personas: the manifest declares no row-level access.")
        return step
    if manifest.data.get("parity") is None:
        return step.skip("Not run: no `parity` block yet; it is required from `specified`.")
    target = manifest.data.get("target") or {}
    job = built.jobs.get(str(target.get("transform") or ""))
    if job is None or job.id not in built.built:
        return step.skip("Not run: the target transform was not built.")
    contract = project.by_id("contract").get(str(target.get("contract") or ""))
    if contract is None:
        raise ConfigError(f"{manifest.data.get('id')}: the target contract does not exist.")
    check = _Check(project, manifest, resolve(project, manifest), contract.data, job, environ)
    for persona in personas:
        check.persona(step, persona)
    return step


def _personas(manifest: Artifact) -> list[Persona]:
    data = (manifest.data.get("security") or {}).get("personas") or []
    try:
        return PERSONAS.validate_python(data)
    except ValidationError as error:
        raise ConfigError(f"{manifest.path}: `security.personas` is not valid: {error}") from error


class _Check:
    """What every persona is compared with."""

    def __init__(
        self,
        project: Project,
        manifest: Artifact,
        parity: Parity,
        contract: Mapping[str, Any],
        job: TransformJob,
        environ: Mapping[str, str],
    ) -> None:
        self.project, self.manifest, self.parity = project, manifest, parity
        self.contract, self.job, self.environ = contract, job, environ
        self.migration = str(manifest.data.get("id"))
        self.masked = masked_columns(project, contract)
        self.accepted = accepted_of(self.migration, manifest.data.get("accepted_differences"))
        oracle = (manifest.data.get("legacy") or {}).get("oracle") or {}
        self.mode = str(oracle.get("mode") or "")

    def persona(self, step: StepResult, persona: Persona) -> None:
        """Compare every case as one persona."""
        where = f"{self.manifest.path}#security.personas.{persona.name}"
        label = f"Persona `{persona.name}`"
        if self.mode in FIXED:
            message = f"{label}: the oracle mode `{self.mode}` cannot answer as a persona."
            step.add(_finding("V10/oracle", message, ORACLE_HINT, where))
            return
        seen = 0
        for case in self.parity.cases:
            try:
                rows = self._target(persona, case)
            except CheckFailedError as error:
                message = f"{label}, case `{case.name}`: {error}"
                step.add(_finding("V10/target", message, TOO_MANY, where))
                return
            try:
                answer = run_oracle(
                    self.project, self.migration, case.name, params=persona.params, env=self.environ
                )
            except (CheckFailedError, ConfigError) as error:
                message = f"{label}, case `{case.name}`: the oracle cannot answer: {error}"
                step.add(_finding("V10/oracle", message, ORACLE_HINT, where))
                return
            legacy = Side(tuple(answer.columns), tuple(answer.rows))
            result = self._compare(case.name, legacy, rows)
            seen += result.legacy_rows + result.target_rows
            step.extend(
                [
                    _finding("V10/persona", f"{label}: {item.message}", _hint(item), where)
                    for item in result.findings
                    if item.severity == "error"
                ]
            )
        if not seen:
            message = f"{label} sees no row in any case, in neither report."
            step.add(_finding("V10/empty", message, EMPTY_HINT, where, "warning"))

    def _target(self, persona: Persona, case: ParityCase) -> Side:
        filters = [text for text in (case.target_filter, persona.target_filter) if text]
        return target_rows(
            self.project,
            self.parity,
            self.contract,
            self.job,
            " and ".join(f"({text})" for text in filters) or None,
            self.migration,
        )

    def _compare(self, case: str, legacy: Side, rows: Side) -> CaseResult:
        """Compare as V9 does. An accepted difference counts when the persona sees it."""

        def run(accepted: Sequence[AcceptedDifference]) -> CaseResult:
            return compare_case(self.parity, case, legacy, rows, accepted, masked=self.masked)

        seen = [
            item
            for item in self.accepted
            if item.case == case and not any(f.rule == "V9/accepted" for f in run([item]).findings)
        ]
        result = run(seen)
        if not result.passed and not result.findings:  # never fail without a word
            message = f"Case `{case}`: the rows differ."
            finding = _finding("V10/persona", message, HINT, "")
            return replace(result, findings=(finding,))
        return result


def _hint(item: Finding) -> str:
    return f"{HINT} {item.hint}".strip()


def _finding(
    rule: str, message: str, hint: str, where: str, severity: Severity = "error"
) -> Finding:
    return Finding(rule=rule, severity=severity, message=message, hint=hint, location=where)
