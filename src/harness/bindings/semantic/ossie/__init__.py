"""Apache Ossie export, experimental."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="ossie",
    layer="semantic",
    target_status="render_only",
    implemented=True,
    factory="harness.bindings.semantic.ossie.binding:OssieBinding",
)
