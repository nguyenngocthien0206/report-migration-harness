"""Typed models of the neutral artifacts (SPEC 5, 14, 15, 25 to 40).

The models are the source of truth. The JSON Schemas in `harness/core/schemas` are generated from
them. ODCS contracts and ODPS products use the vendored schemas of those standards instead.
"""

from __future__ import annotations

from collections.abc import Mapping

from harness.core.artifacts.base import Model
from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.evidence import Evidence
from harness.core.artifacts.governance import (
    AccessPolicy,
    AiUsagePolicy,
    ApprovalMatrix,
    ChangePolicy,
    ClassificationPolicy,
    LegalHolds,
    Principals,
    PurposesPolicy,
    RefdataApproval,
    ResidencyPolicy,
    RetentionPolicy,
    Roles,
    Signoff,
)
from harness.core.artifacts.ingestion import IngestionSpec
from harness.core.artifacts.inventory import Inventory, Plan
from harness.core.artifacts.knowledge import (
    ConformedDimensions,
    Metric,
    MetricFixture,
    Pack,
    RuleFile,
    StandardsFile,
    WaiverFile,
)
from harness.core.artifacts.legacy import Bundle, WorkbookBundle
from harness.core.artifacts.migration import Manifest, Wave
from harness.core.artifacts.operations import ControlFigures, MonitorSpec, PipelineSpec, ReconSpec
from harness.core.artifacts.pack_content import Glossary, PackCheck, ParityProfile
from harness.core.artifacts.platform import (
    FunctionCatalog,
    FunctionOverrides,
    PlatformProfile,
    ResourcesSpec,
    Typemap,
)
from harness.core.artifacts.reporting import DeliverySpec, RefdataSpec, ReportSpec
from harness.core.artifacts.transform import TransformSpec

__all__ = ["MODELS", "Model"]

# Kind to model. The kinds are those of `harness.core.layout`.
MODELS: Mapping[str, type[Model]] = {
    "access_policy": AccessPolicy,
    "ai_usage_policy": AiUsagePolicy,
    "approval_matrix": ApprovalMatrix,
    "bundle": Bundle,
    "change_policy": ChangePolicy,
    "classification_policy": ClassificationPolicy,
    "config": ProjectConfig,
    "conformed_dimensions": ConformedDimensions,
    "control_figure": ControlFigures,
    "delivery": DeliverySpec,
    "evidence": Evidence,
    "function_overrides": FunctionOverrides,
    "functions": FunctionCatalog,
    "ingest": IngestionSpec,
    "inventory": Inventory,
    "legal_holds": LegalHolds,
    "manifest": Manifest,
    "metric": Metric,
    "metric_fixture": MetricFixture,
    "monitor": MonitorSpec,
    "pack": Pack,
    "pack_check": PackCheck,
    "glossary": Glossary,
    "parity_profile": ParityProfile,
    "pipeline": PipelineSpec,
    "plan": Plan,
    "platform_profile": PlatformProfile,
    "principals": Principals,
    "purposes_policy": PurposesPolicy,
    "recon": ReconSpec,
    "refdata": RefdataSpec,
    "refdata_approval": RefdataApproval,
    "report": ReportSpec,
    "residency_policy": ResidencyPolicy,
    "resources": ResourcesSpec,
    "retention_policy": RetentionPolicy,
    "roles": Roles,
    "rules": RuleFile,
    "signoff": Signoff,
    "standards": StandardsFile,
    "transform": TransformSpec,
    "typemap": Typemap,
    "waivers": WaiverFile,
    "wave": Wave,
    "workbook_bundle": WorkbookBundle,
}
