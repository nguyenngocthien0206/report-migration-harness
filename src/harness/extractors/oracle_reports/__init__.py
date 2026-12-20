"""Oracle Reports."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="oracle_reports",
    layer="extractors",
    target_status="stub",
    approach=(
        "convert the RDF file to XML with `rwconverter`, then read queries, groups, formula "
        "columns and PL/SQL triggers."
    ),
)
