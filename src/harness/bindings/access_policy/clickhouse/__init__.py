"""ClickHouse."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="clickhouse",
    layer="access_policy",
    target_status="render_only",
)
