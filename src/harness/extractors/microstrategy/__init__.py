"""MicroStrategy."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="microstrategy",
    layer="extractors",
    target_status="stub",
    approach=(
        "read report and metric definitions and the SQL view through the MicroStrategy REST "
        "API, then attributes, filters and prompts."
    ),
)
