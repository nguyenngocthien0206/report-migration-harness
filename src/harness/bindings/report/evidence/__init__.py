"""Evidence project pages."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="evidence",
    layer="report",
    target_status="full",
    implemented=True,
    factory="harness.bindings.report.evidence.binding:EvidenceBinding",
)
