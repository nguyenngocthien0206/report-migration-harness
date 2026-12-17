"""DataHub."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="datahub",
    layer="catalog",
    target_status="render_only",
    extra="datahub",
    modules=("datahub",),
)
