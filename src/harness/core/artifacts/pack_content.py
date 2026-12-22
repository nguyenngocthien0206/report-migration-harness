"""Glossary, checks and parity profiles of a pack (SPEC 15.1).

The SPEC names these folders but not their fields, so these formats belong to the harness.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import Identifier, LogicalType, Model, Parameter, Text, Tolerance
from harness.core.artifacts.migration import Normalize

type Row = dict[Identifier, JsonValue]


class GlossaryTerm(Model):
    """One business term, in English and Vietnamese (D-011)."""

    id: Identifier
    term_en: Text
    term_vi: Text
    definition_en: Text
    definition_vi: Text
    synonyms_en: list[Text] = []
    synonyms_vi: list[Text] = []
    related: list[Identifier] = []


class Glossary(Model):
    """`packs/<pack>/glossary/terms.yaml`."""

    terms: Annotated[list[GlossaryTerm], Field(min_length=1)]


class CheckExample(Model):
    """Rows a check runs on, and how many of them break it."""

    description: Text
    inputs: Annotated[dict[Identifier, list[Row]], Field(min_length=1)]
    params: dict[Identifier, JsonValue] = {}
    violations: Annotated[int, Field(ge=0)]


class PackCheck(Model):
    """`packs/<pack>/checks/<id>.yaml`: canonical SQL that returns the rows breaking a rule.

    `inputs` maps each input alias to the role columns the SQL reads and their logical types;
    whoever runs the check binds the aliases and columns to real ones.
    """

    id: Identifier
    title_en: Text
    title_vi: Text
    description_en: Text
    description_vi: Text
    severity: Literal["error", "warning"]
    inputs: Annotated[dict[Identifier, dict[Identifier, LogicalType]], Field(min_length=1)]
    params: dict[Identifier, Parameter] = {}
    sql: Text
    examples: Annotated[list[CheckExample], Field(min_length=2)]


class ProfileMeasures(Model):
    """Default tolerances of the measures a parity spec compares."""

    abs_tolerance: Tolerance = 0
    rel_tolerance: Tolerance = 0
    reason: Text | None = None

    @model_validator(mode="after")
    def _tolerance_has_a_reason(self) -> Self:
        if (self.abs_tolerance or self.rel_tolerance) and not self.reason:
            raise ValueError("a tolerance above 0 needs a `reason` (PAR-001)")
        return self


class ParityProfile(Model):
    """`packs/<pack>/parity-profiles/<name>.yaml`: defaults of a parity spec (SPEC 5.8)."""

    name: Identifier
    description_en: Text
    description_vi: Text
    normalize: Normalize = Normalize()
    measures: ProfileMeasures = ProfileMeasures()
    max_key_mismatch: Annotated[int, Field(ge=0)] = 0
    fail_on_total: bool = False
