"""Any database with a SQLAlchemy dialect."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sqlalchemy",
    layer="connectors",
    target_status="full",
    implemented=True,
    extra="sqlalchemy",
    modules=("sqlalchemy",),
    factory="harness.bindings.connectors.sqlalchemy.connector:SqlAlchemyConnector",
)
