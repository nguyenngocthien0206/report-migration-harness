"""IBM Cognos."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="cognos",
    layer="extractors",
    target_status="stub",
    approach=(
        "read the report specification (XML) from the content store: queries, data items, "
        "filters and prompts, then resolve names in the Framework Manager package."
    ),
)
