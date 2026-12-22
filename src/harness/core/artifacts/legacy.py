"""Extractor output: object bundle (SPEC 5.4) and workbook bundle (5.4.1)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from harness.core.artifacts.base import Date, DateTime, Model, Sha256, Text, Version

type Confidence = Annotated[int | float, Field(ge=0, le=1)]


class LegacyObject(Model):
    """The view, procedure or function that was extracted."""

    server_hint: Text
    database: Text
    schema_name: Text = Field(alias="schema")
    name: Text
    type: Literal["view", "procedure", "function"]
    definition_file: Text
    definition_sha256: Sha256
    created: Date | None = None
    modified: Date | None = None


class ObjectParameter(Model):
    """A parameter of a procedure or function."""

    name: Text
    type: Text
    default: Text | int | float | bool | None = None
    is_output: bool = False


class ResultColumn(Model):
    """One column of a result set, with its legacy type."""

    name: Text
    type: Text
    nullable: bool


class ResultSet(Model):
    """The shape of one result set."""

    index: Annotated[int, Field(ge=0)]
    name: Text | None = None
    source: Literal["described", "inferred", "golden"]
    columns: Annotated[list[ResultColumn], Field(min_length=1)]


class ProceduralFeatures(Model):
    """Where the definition uses procedural features. An empty list means none was found."""

    temp_tables: list[Text]
    table_variables: list[Text]
    cursors: list[Text]
    loops: list[Text]
    dynamic_sql: list[Text]
    transactions: list[Text]
    writes: list[Text]
    multiple_result_sets: bool
    return_codes: list[Text]
    error_handling: list[Text]
    linked_servers: list[Text]


class BundleLineage(Model):
    """What the object reads, writes and depends on."""

    reads: list[Text]
    writes: list[Text]
    columns: list[Text] = []
    depends_on: list[Text]
    upstream_chain: list[Text]


# How a workbook was linked to an export object (SPEC 6.1, Q-072).
type LinkMethod = Literal["query_text", "sheet_name", "column_set_match"]


class LinkedWorkbook(Model):
    """A workbook that consumes the object."""

    bundle: Text
    link: LinkMethod
    confidence: Confidence


class DistributionHint(Model):
    """A trace of how the output reached people."""

    source: Literal["usage_log", "sql_agent_job", "workbook_metadata"]
    detail: Text


class Complexity(Model):
    """Inputs and result of the complexity score."""

    statements: int
    joins: int
    procedural_features: int
    workbook_logic_items: int
    score: int | float


class ExtractorInfo(Model):
    """Which extractor wrote the bundle."""

    name: Text
    version: Version


class Bundle(Model):
    """`migrations/*/legacy/bundle.yaml`."""

    object: LegacyObject
    parameters: list[ObjectParameter]
    result_sets: list[ResultSet]
    procedural_features: ProceduralFeatures
    parse_status: Literal["complete", "partial"]
    needs_human_review: bool = False
    role: Literal["export", "etl", "helper"]
    lineage: BundleLineage
    workbooks: list[LinkedWorkbook]
    distribution_hints: list[DistributionHint]
    complexity: Complexity
    extractor: ExtractorInfo
    extracted_at: DateTime


class ConvertedFrom(Model):
    """The original of a converted workbook (D-040)."""

    path: Text
    sha256: Sha256
    format: Literal["xls", "xlsb"]
    converter: Text
    converter_version: Text


class WorkbookFile(Model):
    """The workbook that was read."""

    path: Text
    sha256: Sha256
    format: Literal["xlsx", "xlsm", "xlsb", "xls"]
    converted_from: ConvertedFrom | None = None


class DataSource(Model):
    """Where data enters the workbook."""

    kind: Literal["connection", "power_query", "pasted_sheet"]
    name: Text | None = None
    sheet: Text | None = None
    range: Text | None = None
    text: Text | None = None
    linked_object: Text | None = None
    link_method: LinkMethod | None = None
    confidence: Confidence | None = None


class ExcelTable(Model):
    """An Excel table (ListObject)."""

    name: Text
    range: Text


class NamedRange(Model):
    """A named range."""

    name: Text
    refers_to: Text


class Sheet(Model):
    """One sheet."""

    name: Text
    used_range: Text
    tables: list[ExcelTable]
    named_ranges: list[NamedRange]
    manual: bool = False  # maintained by hand: constants only, no export, no pivot (Q-067)


class FormulaPattern(Model):
    """Cells that share one normalized formula."""

    pattern: Text
    sheet: Text
    cells: Text
    added_column: Text | None = None
    references: list[Text] = []
    functions: list[Text] = []
    flags: list[Literal["business_logic_candidate", "hidden_reference_data"]] = []


class PivotValue(Model):
    """A value field of a pivot."""

    field: Text
    aggregation: Text
    show_as: Text
    number_format: Text | None = None


class PivotFilter(Model):
    """A page field with its selected items.

    `reference_data` is the range of a manually maintained sheet that lists the items the filter
    hides, such as a list of test SIM prefixes: hidden reference data (SPEC 15.5, Q-067).
    """

    field: Text
    selected: list[Text]
    reference_data: Text | None = None


class CalculatedField(Model):
    """A calculated field or item of a pivot."""

    name: Text
    formula: Text


class GrandTotals(Model):
    """Which grand totals are shown."""

    rows: bool
    columns: bool


class Pivot(Model):
    """One pivot table."""

    name: Text
    sheet: Text
    cache_source: Text
    rows: list[Text]
    columns: list[Text]
    values: list[PivotValue]
    filters: list[PivotFilter]
    calculated_fields: list[CalculatedField]
    calculated_items: list[CalculatedField]
    grand_totals: GrandTotals


class PowerQueryStep(Model):
    """One M step, with the transformation it makes."""

    name: Text
    text: Text
    transformation: (
        Literal["filter", "type_change", "added_column", "merge", "timezone_shift", "other"] | None
    ) = None


class PowerQuery(Model):
    """One Power Query query."""

    name: Text
    steps: list[PowerQueryStep]


class VbaModule(Model):
    """One VBA module, read from exported text. Macros are never executed."""

    module: Text
    procedures: list[Text]
    operations: list[Text] = []
    external_connections: list[Text] = []


class VbaExport(Model):
    """Module text that a person exported from the VBA editor."""

    path: Text
    sha256: Sha256


class Vba(Model):
    """Whether the workbook contains VBA, and what its exported text says (D-049)."""

    detected: bool
    exports: list[VbaExport] = []
    modules: list[VbaModule] = []

    @model_validator(mode="after")
    def _modules_come_from_exports(self) -> Self:
        if not self.detected and (self.exports or self.modules):
            raise ValueError("`detected: false` allows no `exports` and no `modules`")
        if self.modules and not self.exports:
            raise ValueError("`modules` are read from exported text, so `exports` must list it")
        return self


class Chart(Model):
    """One chart."""

    sheet: Text
    type: Text
    title: Text | None = None
    series_from: Text


class Snapshot(Model):
    """Exported data found in the workbook."""

    sheet: Text
    range: Text
    rows: Annotated[int, Field(ge=0)]
    as_of_hints: dict[str, Text]


class WorkbookBundle(Model):
    """`migrations/*/legacy/workbooks/<name>.workbook.yaml`."""

    file: WorkbookFile
    data_sources: list[DataSource]
    sheets: Annotated[list[Sheet], Field(min_length=1)]
    formulas: list[FormulaPattern]
    pivots: list[Pivot]
    power_query: list[PowerQuery]
    vba: Vba
    charts: list[Chart]
    snapshot: Snapshot | None = None
