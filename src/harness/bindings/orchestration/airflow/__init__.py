"""Airflow DAG files."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="airflow",
    layer="orchestration",
    target_status="render_only",
)
