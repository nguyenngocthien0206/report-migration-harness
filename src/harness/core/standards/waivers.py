"""Waivers: a dated exception to one rule for one artifact or column (SPEC 14)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError

from harness.core.artifacts.knowledge import Waiver, WaiverFile
from harness.core.project import Project
from harness.interfaces import Finding

WAIVERS = "standards/waivers.yaml"


@dataclass(frozen=True, slots=True)
class PlacedWaiver:
    """A waiver with its line in the waiver file."""

    waiver: Waiver
    location: str

    def covers(self, rule: str, target: str) -> bool:
        """Tell whether the waiver applies: same rule, and the artifact or the column."""
        if rule != self.waiver.rule or not target:
            return False
        wanted = self.waiver.target
        return target == wanted or ("#" not in wanted and target.partition("#")[0] == wanted)

    def expired(self, today: date) -> bool:
        """A waiver is valid through its expiry day."""
        return today > date.fromisoformat(self.waiver.expires)


def read_waivers(project: Project) -> list[PlacedWaiver]:
    """Return the waivers of the project; an invalid file has none (`lint` reports it)."""
    placed: list[PlacedWaiver] = []
    for artifact in project.of("waivers"):
        try:
            waivers = WaiverFile.model_validate(artifact.data).waivers
        except ValidationError:
            continue
        for index, waiver in enumerate(waivers):
            line = artifact.document.line(("waivers", index)) if artifact.document else None
            placed.append(
                PlacedWaiver(waiver, f"{artifact.path}:{line}" if line else artifact.path)
            )
    return placed


def expired_findings(waivers: Sequence[PlacedWaiver], today: date) -> Iterator[Finding]:
    """An expired waiver is an error, and it hides nothing."""
    for placed in waivers:
        if placed.expired(today):
            waiver = placed.waiver
            yield Finding(
                rule=waiver.rule,
                severity="error",
                message=(
                    f"Waiver {waiver.id} of {waiver.rule} for {waiver.target} expired on "
                    f"{waiver.expires}."
                ),
                hint="Fix the violation, or ask the approver for a new waiver with a new id.",
                location=placed.location,
            )


def unused_finding(placed: PlacedWaiver) -> Finding:
    """A waiver that hides nothing should be removed."""
    waiver = placed.waiver
    return Finding(
        rule=waiver.rule,
        severity="warning",
        message=f"Waiver {waiver.id} of {waiver.rule} for {waiver.target} matches no finding.",
        hint="Remove the waiver.",
        location=placed.location,
    )
