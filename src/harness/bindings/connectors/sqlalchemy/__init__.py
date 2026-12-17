"""Any database with a SQLAlchemy dialect."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sqlalchemy",
    layer="connectors",
    target_status="full",
    extra="sqlalchemy",
    modules=("sqlalchemy",),
)
