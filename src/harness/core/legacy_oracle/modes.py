"""The legacy answer of one case in each oracle mode, before the rows are typed (SPEC 6.6)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from harness.core.connect import DUCKDB, database_address, open_database, open_server
from harness.core.legacy_oracle.context import Context
from harness.core.legacy_oracle.dialects import dialect_of
from harness.core.legacy_oracle.sources import (
    RangeReader,
    check_header,
    read_snapshot,
    workbook_rows,
)
from harness.core.loading import DocumentError, load_document
from harness.core.registry import load
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Connector, ExtractorContext, QueryResult

LGC_001 = (
    "has procedural features, so mode `emulated` needs a reviewed `legacy.oracle.emulation` "
    "(LGC-001), or use mode `live`."
)


@runtime_checkable
class ProcedureConnector(Protocol):
    """A connector that can run a stored procedure and read its first result set."""

    def call(self, procedure: str, params: Mapping[str, Any], *, max_rows: int) -> QueryResult:
        """Run a procedure with named parameters; nothing it writes is kept."""
        ...


@dataclass(frozen=True, slots=True)
class Answer:
    """What the legacy side returned: column names and raw values."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    truncated: bool = False


def object_name(context: Context) -> str:
    """Return `schema.name` of the legacy object, as the legacy connection reads it."""
    return f"{context.bundle.object.schema_name}.{context.bundle.object.name}"


def live(
    context: Context,
    parameters: Mapping[str, Any],
    connector: Connector | None,
    env: Mapping[str, str],
) -> Answer:
    """Run the view or procedure on the read-only legacy connection."""
    _first_result_set(context, "live")
    server = connector or open_server(context.config, context.manifest.legacy.system, env)
    if context.is_procedure:
        if not isinstance(server, ProcedureConnector):
            raise ConfigError(
                f"The connector of `{context.manifest.legacy.system}` cannot run procedures."
            )
        found = server.call(object_name(context), parameters, max_rows=context.max_rows)
    else:
        sql = f"select * from {object_name(context)}"  # noqa: S608 - names come from the bundle
        found = server.query(sql, max_rows=context.max_rows)
    return Answer(tuple(found.columns), tuple(map(tuple, found.rows)), found.truncated)


def _first_result_set(context: Context, mode: str) -> None:
    """Refuse a later result set: modes `live` and `emulated` read the first one only (Q-079)."""
    if context.result_set.index != 0:
        raise ConfigError(
            f"{context.label}: `legacy.dataset` is result set {context.result_set.index}, but "
            f"mode `{mode}` reads the first result set only (Q-079). Use a `snapshot`."
        )


def emulated(
    context: Context,
    parameters: Mapping[str, tuple[str, Any]],
    connector: Connector | None,
    env: Mapping[str, str] | None = None,
) -> Answer:
    """Run the translated definition, or the reviewed emulation, on the reference engine."""
    _first_result_set(context, "emulated")
    if not context.config.legacy.emulation:
        raise ConfigError(
            "`legacy.emulation` is false in harness.yaml, so nothing is emulated (D-009)."
        )
    dialect = dialect_of(context.connection.dialect)
    oracle = context.oracle
    if oracle is not None and oracle.emulation:
        path = context.file(oracle.emulation, "legacy.oracle.emulation")
        text, kind = path.read_text(encoding="utf-8"), "emulation"
    elif context.has_procedural_features:
        raise ConfigError(f"{context.label}: `{context.manifest.legacy.object}` {LGC_001}")
    else:
        path = context.file(context.bundle.object.definition_file, "object.definition_file")
        text, kind = path.read_text(encoding="utf-8"), context.bundle.object.type
    engine = connector or _engine(context, env or {})
    try:
        sql = dialect.emulated_query(
            text, kind, parameters, f"{context.label}: {path.name}", _columns_of(engine)
        )
        found = engine.query(sql, max_rows=context.max_rows)
    finally:
        if connector is None:
            engine.close()
    return Answer(tuple(found.columns), tuple(map(tuple, found.rows)), found.truncated)


def _engine(context: Context, env: Mapping[str, str]) -> Connector:
    """The demo copy of the legacy database on the reference engine (D-009).

    The address from the environment counts when it is on the reference engine too, as for V4;
    an address of the legacy server itself never runs an emulation.
    """
    connection = context.connection
    name = context.manifest.legacy.system
    if not connection.default_url or not connection.default_url.startswith(DUCKDB):
        raise ConfigError(
            f"Connection `{name}` has no `default_url` on the reference engine, so it cannot be "
            "emulated. Run `harness demo setup`, or use mode `live`."
        )
    root = context.project.root
    url = database_address(root, connection.url_secret_ref, connection.default_url, env)
    if not url.startswith(DUCKDB):
        url = database_address(root, connection.url_secret_ref, connection.default_url, {})
    engine: Connector = open_database(name, url, connection.dialect)
    return engine


def _columns_of(engine: Connector) -> Any:
    def columns(schema: str, table: str) -> Sequence[tuple[str, str, bool]]:
        found = engine.describe(schema, table)
        return [(item.name, item.physical_type, item.nullable) for item in found]

    return columns


def snapshot(context: Context, case: str | None) -> Answer:
    """Read the hashed snapshot. A procedure's snapshot answers its first case only (Q-078)."""
    oracle = context.oracle
    if oracle is None or not oracle.snapshot or not oracle.sha256:
        raise ConfigError(
            f"{context.label}: mode `snapshot` needs `legacy.oracle.snapshot` and `sha256`."
        )
    first = context.cases[0].name if context.cases else None
    if context.is_procedure and case is not None and case != first:
        raise ConfigError(
            f"{context.label}: the snapshot answers one call of the procedure, case `{first}` "
            f"(the first of `parity.cases`), not `{case}`. Use mode `live` or `emulated`."
        )
    path = context.file(oracle.snapshot, "legacy.oracle.snapshot")
    header, rows = read_snapshot(path, oracle.sha256, f"{context.label}: {oracle.snapshot}")
    expected = [column.name for column in context.result_set.columns]
    check_header(header, expected, f"{context.label}: {oracle.snapshot}")
    dialect = context.connection.dialect
    texts = [_is_text(dialect, column.type) for column in context.result_set.columns]
    typed = [
        tuple(
            None if value == "" and not text else value
            for value, text in zip(row, texts, strict=False)
        )
        for row in rows
    ]
    for number, row in enumerate(typed, 2):
        if len(row) != len(expected):
            raise CheckFailedError(
                f"{context.label}: {oracle.snapshot}, line {number} has {len(row)} values."
            )
    return Answer(tuple(expected), tuple(typed))


def _is_text(dialect: str, kind: str) -> bool:
    try:
        return dialect_of(dialect).is_text(kind)
    except ConfigError:
        return True


def workbook(context: Context, read: RangeReader | None) -> Answer:
    """Read the data found in the user's workbook."""
    oracle = context.oracle
    block = oracle.workbook_snapshot if oracle else None
    if block is None:
        raise ConfigError(
            f"{context.label}: mode `workbook_snapshot` needs `legacy.oracle.workbook_snapshot`."
        )
    path = _workbook_file(context, block.sheet)
    reader = read or _range_reader(context)
    label = f"{context.label}: {path.name}"
    header, rows = workbook_rows(reader, path, block.sheet, block.range, label)
    expected = [column.name for column in context.result_set.columns]
    check_header(header, expected, f"{label}, {block.sheet}!{block.range}")
    return Answer(tuple(expected), tuple(tuple(row[: len(expected)]) for row in rows))


def _workbook_file(context: Context, sheet: str) -> Any:
    """The linked workbook that has the sheet."""
    found = []
    for relative in context.manifest.legacy.workbooks:
        path = context.file(relative, "legacy.workbooks")
        try:
            data = load_document(path).data
        except DocumentError as error:
            raise ConfigError(f"{path}: {error}") from error
        sheets = {item.get("name") for item in data.get("sheets") or [] if isinstance(item, dict)}
        if sheet in sheets:
            found.append(str((data.get("file") or {}).get("path") or ""))
    if len(found) != 1:
        raise ConfigError(
            f"{context.label}: {len(found)} linked workbooks have a sheet `{sheet}`; "
            "the workbook snapshot needs exactly one."
        )
    return context.project.root / found[0]


def _range_reader(context: Context) -> RangeReader:
    extractor = load("extractors", "excel_workbook")(ExtractorContext(context.project.root))
    reader: RangeReader = extractor.values
    return reader
