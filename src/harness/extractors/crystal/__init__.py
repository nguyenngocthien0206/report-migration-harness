"""Crystal Reports."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="crystal",
    layer="extractors",
    target_status="stub",
    approach=(
        "open the RPT file through the Crystal Reports SDK, then read tables, commands, SQL "
        "expressions, formulas, groups and running totals."
    ),
)
