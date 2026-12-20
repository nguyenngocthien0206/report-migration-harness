"""SQL Server Reporting Services."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="ssrs",
    layer="extractors",
    target_status="stub",
    approach=(
        "parse the RDL file (XML): data sources, datasets with their queries and parameters, "
        "then tablix groups and expressions. A dataset often calls a procedure that "
        "`sqlserver_object` already reads."
    ),
)
