"""The steps of `harness verify` (SPEC 11): their order, names and owners."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from harness.errors import ConfigError
from harness.interfaces import Finding

ORDER: tuple[str, ...] = (
    "V1",
    "V2",
    "V3",
    "V4",
    "V5",
    "V5b",
    "V6",
    "V7",
    "V8",
    "V9",
    "V10",
    "V11",
    "V12",
    "V13",
    "V14",
)
NAMES = {
    "V1": "standards",
    "V2": "integrity",
    "V3": "canonical SQL",
    "V4": "ingestion coverage",
    "V5": "render + build",
    "V5b": "binding equivalence",
    "V6": "schema conformance",
    "V7": "quality",
    "V8": "metric conformance",
    "V9": "parity",
    "V10": "security",
    "V11": "performance",
    "V12": "docs",
    "V13": "reconciliation",
    "V14": "report parity",
}
# Steps that fail fast: a failure skips the later ones of this list and the steps that need a build.
FAST = ("V1", "V2", "V3", "V4", "V5")
# Steps that another problem builds, as its scope says; until then verify reports them skipped.
OWNERS = {
    "V8": "semantic-layer",
    "V9": "parity",
    "V10": "agent-runtime",
    "V11": "agent-runtime",
    "V12": "agent-runtime",
    "V13": "parity",
    "V14": "report-layer",
}


@dataclass(slots=True)
class StepResult:
    """What one step found."""

    id: str
    status: str = "pass"
    findings: list[Finding] = field(default_factory=list)
    duration_ms: int = 0
    artifacts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        """The name of the step in SPEC 11."""
        return NAMES[self.id]

    def add(self, finding: Finding) -> StepResult:
        """Keep a finding; an error fails the step."""
        self.findings.append(finding)
        if finding.severity == "error":
            self.status = "fail"
        return self

    def extend(self, findings: Sequence[Finding]) -> None:
        """Keep several findings."""
        for finding in findings:
            self.add(finding)

    def skip(self, note: str) -> StepResult:
        """Mark the step as not run, with the reason."""
        self.status = "skipped"
        self.notes.append(note)
        return self


def parse_steps(text: str) -> tuple[str, ...]:
    """Read `V1-V7`, `V3,V6` or `V5b`; return the steps in SPEC order, each once."""
    chosen: set[str] = set()
    for part in (item.strip() for item in text.split(",")):
        if not part:
            raise ConfigError(f"`{text}` has an empty step. Write steps as V1-V7 or V3,V6.")
        first, dash, last = part.partition("-")
        start, end = _index(first.strip(), text), _index((last if dash else first).strip(), text)
        if start > end:
            raise ConfigError(f"`{part}` runs backwards. Write the earlier step first.")
        chosen.update(ORDER[start : end + 1])
    return tuple(step for step in ORDER if step in chosen)


def _index(step: str, text: str) -> int:
    for index, known in enumerate(ORDER):
        if known.lower() == step.lower():
            return index
    raise ConfigError(f"`{step}` in `{text}` is no step. Steps: {', '.join(ORDER)}.")
