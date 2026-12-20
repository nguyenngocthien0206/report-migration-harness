"""Microsoft Access."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="access",
    layer="extractors",
    target_status="stub",
    approach=(
        "export queries, reports and modules as text with `SaveAsText` on Windows, then read "
        "the query SQL and the control sources of each report."
    ),
)
