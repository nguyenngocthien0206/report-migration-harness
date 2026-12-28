"""Runs L1, L2 and L4: grouped totals of both sides, and the bridge between them (SPEC 25).

The left side is summed up once per bridge item, each time without the rows of the items so far.
What the total moves by is the contribution of the item, so a row that two items name counts for
the first one only, and the contributions always add up. Expressions are canonical SQL: checked
against the catalog, then rendered for the reference engine.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.operations import BridgeItem, ReconSpec
from harness.core.connect import open_database
from harness.core.parity.report import masked_columns
from harness.core.project import Project, custom_property
from harness.core.recon.explain import explained, told
from harness.core.recon.figures import FOLDER, check_signed, read_figures, rows_of
from harness.core.recon.model import Contribution, Line, Result, compared, number, settled, text
from harness.core.recon.relations import (
    REASON,
    Relation,
    Schemas,
    quarantine_of,
    relation_of,
)
from harness.core.reference import PLATFORM, open_target, relation
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.expressions import column_names
from harness.core.sql.files import TIMEZONE, catalog_of, render_text
from harness.core.verify.sandbox import refused
from harness.errors import ConfigError, InfrastructureError

ALIAS = "recon_side"
ROWS = "rows_found"
ROW_COUNT = "row_count"
PARTITIONS = "partitions"
NOTHING = "Neither side has a row, so nothing was compared."
COUNTING = re.compile(r"\s*count\s*\(", re.IGNORECASE)

type Key = tuple[str | None, ...]


@dataclass(slots=True)
class Totals:
    """One side, grouped: rows and measure values per partition."""

    rows: dict[Key, int] = field(default_factory=dict)
    values: dict[Key, dict[str, Any]] = field(default_factory=dict)

    def value(self, key: Key, measure: str) -> Any:
        """Return a value, None when the partition is not there."""
        return self.values.get(key, {}).get(measure)


@dataclass(frozen=True, slots=True)
class Side:
    """Where one side is read, and how its columns make the grain."""

    recon: str
    relation: str
    contract: Mapping[str, Any]
    timezone: str | None
    grain: tuple[tuple[str, str], ...]


def run_sql(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    spec: ReconSpec,
    schemas: Schemas,
) -> Result:
    """Compare both sides of a spec whose sides are relations or control figures."""
    if spec.checksums:
        raise ConfigError(f"{spec.id}: `checksums` belong to L0, which reads single rows.")
    if spec.left.ref.startswith(FOLDER):
        raise ConfigError(f"{spec.id}: control figures go to the right side.")
    figures = spec.right.ref.startswith(FOLDER)
    if figures:
        check_signed(project, spec.right.ref, environ)
    left = relation_of(project, config, spec.left.ref, schemas)
    right = None if figures else relation_of(project, config, spec.right.ref, schemas)
    zone = _timezone(right.contract if right else {}) or _timezone(left.contract)
    return _Run(project, spec, left, right, zone).result()


def _timezone(contract: Mapping[str, Any]) -> str | None:
    found = custom_property(contract, TIMEZONE)
    return found if isinstance(found, str) else None


class _Run:
    """One comparison, with everything its queries need."""

    def __init__(
        self,
        project: Project,
        spec: ReconSpec,
        left: Relation,
        right: Relation | None,
        timezone: str | None,
    ) -> None:
        self.project, self.spec, self.left, self.right = project, spec, left, right
        self.functions = catalog_of(project)
        self.left_side = self._side(left, spec.left_grain_expr, timezone)
        self.right_side = self._side(right, spec.right_grain_expr, timezone) if right else None
        self.measures = {item.name: item for item in spec.measures}
        self.masked = self._masked()

    def _side(self, found: Relation, expressions: Mapping[str, str], timezone: str | None) -> Side:
        grain = tuple((name, expressions.get(name, name)) for name in self.spec.grain)
        name = relation(found.schema, found.name)
        return Side(self.spec.id, name, found.contract, timezone, grain)

    def result(self) -> Result:
        """Compare every measure, then the counts."""
        spec = self.spec
        result = Result(
            spec.id,
            spec.level,
            spec.severity,
            spec.owner,
            descriptions={item.name: item.description for item in spec.bridge},
        )
        counted = spec.counts and spec.level == "L1"
        left = {name: _aggregate(item.left_expr, item.agg) for name, item in self.measures.items()}
        right = {
            name: _aggregate(item.right_expr, item.agg) for name, item in self.measures.items()
        }
        stages = self._stages(left)
        here = self._figures(right) if self.right is None else self._right(right)
        keys = sorted({*stages[0].rows, *here.rows}, key=_order)
        for name in self.measures:
            result.lines += [self._line(name, key, stages, here) for key in keys]
        if counted:
            result.lines += self._counts(keys, stages, here, result)
        elif spec.counts:
            sides = (len(_present(stages[-1])), len(_present(here)))
            result.lines.append(compared(Line((), PARTITIONS, *sides, passed=True)))
        if not _present(stages[0]) and not _present(here):
            self._nothing(result)
        return result

    def _nothing(self, result: Result) -> None:
        """Both sides are empty: fine for a hop, but a total or a figure was not compared."""
        if self.spec.level != "L1":
            result.lines = [Line((), PARTITIONS, 0, 0, passed=False, detail=NOTHING)]
            return
        result.warnings.append(NOTHING)
        if not result.lines:
            result.lines = [Line((), ROW_COUNT, 0, 0, passed=True)]

    # Queries

    def _stages(self, measures: Mapping[str, str]) -> list[Totals]:
        """Return the left side whole, then without the rows of each bridge item in turn."""
        spec = self.spec
        found = []
        with _engine(self.project, self.left) as engine:
            for number_of_items in range(len(spec.bridge) + 1):
                where = [spec.left.filter] if spec.left.filter else []
                where += _without(spec.bridge[:number_of_items])
                found.append(self._query(engine, self.left_side, measures, where))
        return found

    def _right(self, measures: Mapping[str, str]) -> Totals:
        assert self.right is not None and self.right_side is not None  # noqa: S101 - for mypy
        where = [self.spec.right.filter] if self.spec.right.filter else []
        with _engine(self.project, self.right) as engine:
            return self._query(engine, self.right_side, measures, where)

    def _query(
        self, engine: Any, side: Side, measures: Mapping[str, str], where: Sequence[str]
    ) -> Totals:
        """Group one side. Without a grain there is always one row, also for no rows."""
        names = list(measures)
        columns = [f"{text_} as grain_{n}" for n, (_, text_) in enumerate(side.grain, 1)]
        columns += [f"{measures[name]} as measure_{n}" for n, name in enumerate(names, 1)]
        columns.append(f"count(*) as {ROWS}")
        sql = f"select {', '.join(columns)} from {ALIAS}"  # noqa: S608 - checked below
        if where:
            sql += f" where {' and '.join(f'({item})' for item in where)}"
        if side.grain:
            sql += f" group by {', '.join(expression for _, expression in side.grain)}"
        rendered = self._rendered(sql, side)
        try:
            rows = [row for batch in engine.stream(rendered) for row in batch]
        except InfrastructureError as error:
            if not refused(error):
                raise
            raise ConfigError(
                f"{self.spec.id}: the engine refuses the comparison: {told(error)}"
            ) from None
        found = Totals()
        width = len(side.grain)
        for row in rows:
            key = tuple(text(value) for value in row[:width])
            found.rows[key] = int(row[-1])
            found.values[key] = dict(zip(names, row[width:-1], strict=True))
        return found

    def _rendered(self, sql: str, side: Side) -> str:
        context = SqlContext(
            path=side.recon,
            layer="recon",
            aliases=frozenset({ALIAS}),
            parameters=frozenset(),
            functions=self.functions,
            business_timezone=side.timezone,
            columns=_kinds(side.contract),
        )
        if findings := check_sql(sql, context):
            problems = "; ".join(dict.fromkeys(item.message for item in findings))
            raise ConfigError(f"{side.recon} is not canonical SQL: {problems}")
        return render_text(self.project, sql, PLATFORM, {ALIAS: side.relation}, side.timezone, {})

    def _figures(self, measures: Mapping[str, str]) -> Totals:
        """Load the figures of each measure into memory and sum them up like a table."""
        spec, found = self.spec, Totals()
        figures = read_figures(self.project, spec.right.ref)
        where = [spec.right.filter] if spec.right.filter else []
        engine = open_database("recon", "duckdb:///:memory:", PLATFORM, read_only=False)
        try:
            for index, name in enumerate(measures, 1):
                rows = rows_of(figures, name)
                columns = sorted({key for row in rows for key in row} - {"value", "unit"})
                if missing := sorted(set(spec.grain) - {*columns, *spec.right_grain_expr}):
                    if rows:
                        raise ConfigError(
                            f"{spec.id}: the figures of `{name}` have no grain `{missing[0]}`."
                        )
                    raise ConfigError(f"{spec.id}: `{spec.right.ref}` has no figure `{name}`.")
                table = f"figures_{index}"
                typed = [f'"{column}" varchar' for column in columns]
                typed += ["value decimal(38, 9)", "unit varchar"]
                engine.execute(f"create table {table} ({', '.join(typed)})")
                names = [*columns, "value", "unit"]
                engine.insert(table, names, [[row.get(key) for key in names] for row in rows])
                grain = tuple((key, spec.right_grain_expr.get(key, key)) for key in spec.grain)
                side = Side(spec.id, table, {}, None, grain)
                part = self._query(engine, side, {name: measures[name]}, where)
                for key, count in part.rows.items():
                    found.rows[key] = found.rows.get(key, 0) + count
                    found.values.setdefault(key, {}).update(part.values[key])
        finally:
            engine.close()
        return found

    # Lines

    def _line(self, name: str, key: Key, stages: list[Totals], right: Totals) -> Line:
        rule = self.measures[name]
        counts = COUNTING.match(_aggregate(rule.left_expr, rule.agg)) is not None
        steps = [stage.value(key, name) for stage in stages]
        (*steps, there), slack = settled([*steps, right.value(key, name)])
        line = Line(
            tuple(zip(self.spec.grain, key, strict=True)),
            name,
            steps[0],
            there,
            passed=True,
            tolerance=Decimal(str(rule.abs_tolerance)),
            bridge=self._bridge(key, steps, stages, counts=counts),
            masked=name in self.masked,
            masked_keys=self.masked,
        )
        had, kept, has = (side.rows.get(key, 0) > 0 for side in (stages[0], stages[-1], right))
        missing = "right" if kept and not has else "left" if has and not had else None
        found = compared(
            line,
            Decimal(str(rule.rel_tolerance)),
            emptied=had and not kept,
            one_side=missing is not None,
            slack=slack,
        )
        return explained(found, self.spec.bridge, missing)

    def _bridge(
        self, key: Key, steps: list[Any], stages: list[Totals], *, counts: bool
    ) -> tuple[Contribution, ...]:
        found = []
        left = [stage.rows.get(key, 0) for stage in stages]
        totals = [number(step) or Decimal(0) for step in steps]
        for index, item in enumerate(self.spec.bridge):
            rows = left[index] - left[index + 1]
            amount = totals[index + 1] - totals[index]
            # Without some rows a count can only go down, whatever the item does to an amount.
            down = item.expected == "reduces" or counts
            passed = amount <= 0 if down else amount >= 0
            found.append(Contribution(item.name, amount, rows, passed))
        return tuple(found)

    def _counts(
        self, keys: Sequence[Key], stages: list[Totals], right: Totals, result: Result
    ) -> Iterator[Line]:
        """L1: every row is in staging, in the quarantine with a reason, or in the bridge."""
        assert self.right is not None  # noqa: S101 - L1 has a relation on both sides
        aside, without = Totals(), 0
        if table := quarantine_of(self.project, self.right):
            side = self._side(table, self.spec.left_grain_expr, self.left_side.timezone)
            with _engine(self.project, table) as engine:
                aside = self._query(engine, side, {}, [])
                without = _without_reason(engine, table)
            result.descriptions = {
                **result.descriptions,
                "quarantined": "Rows that staging refused and kept, with a reason.",
            }
        for key in sorted({*keys, *aside.rows}, key=_order):
            bridge = [
                Contribution(item.name, Decimal(after - before), before - after)
                for item, before, after in zip(
                    self.spec.bridge,
                    [stage.rows.get(key, 0) for stage in stages],
                    [stage.rows.get(key, 0) for stage in stages[1:]],
                    strict=False,
                )
            ]
            if table:
                held = aside.rows.get(key, 0)
                bridge.append(Contribution("quarantined", Decimal(-held), held))
            line = Line(
                tuple(zip(self.spec.grain, key, strict=True)),
                ROW_COUNT,
                stages[0].rows.get(key, 0),
                right.rows.get(key, 0),
                passed=True,
                bridge=tuple(bridge),
                masked_keys=self.masked,
            )
            yield compared(line)
        if table:
            detail = f"Every quarantined row needs a `{REASON}`."
            yield compared(
                Line((), "quarantine_without_reason", 0, without, passed=True, detail=detail)
            )

    def _masked(self) -> frozenset[str]:
        """Return the measures and grain names that show a classified column."""
        sides = [(self.left, self.spec.left_grain_expr, "left_expr")]
        if self.right is not None:
            sides.append((self.right, self.spec.right_grain_expr, "right_expr"))
        found = set()
        for place, grain, side in sides:
            secret = masked_columns(self.project, place.contract)
            shown = {name: grain.get(name, name) for name in self.spec.grain}
            shown |= {name: getattr(item, side) for name, item in self.measures.items()}
            found |= {name for name, sql in shown.items() if secret & set(column_names(sql))}
        return frozenset(found)


def _aggregate(expression: str, agg: str | None) -> str:
    return f"{agg}({expression})" if agg else expression


def _without(items: Sequence[BridgeItem]) -> list[str]:
    """Keep the rows that no item names. A predicate that is null names no row."""
    if not items:
        return []
    named = " or ".join(f"({item.predicate})" for item in items)
    return [f"case when {named} then 1 else 0 end = 0"]


def _without_reason(engine: Any, table: Relation) -> int:
    """Count quarantined rows that say nothing, which is all of them without the column."""
    name = relation(table.schema, table.name)
    sql = f"select count(*) from {name}"  # noqa: S608 - a quoted name
    if REASON in {column.name for column in engine.describe(table.schema, table.name)}:
        sql += f" where {REASON} is null or trim(cast({REASON} as varchar)) = ''"
    return int(engine.query(sql, max_rows=1).rows[0][0])


def _present(totals: Totals) -> set[Key]:
    return {key for key, count in totals.rows.items() if count}


def _order(key: Key) -> tuple[tuple[bool, str], ...]:
    return tuple((item is not None, item or "") for item in key)


def _kinds(contract: Mapping[str, Any]) -> dict[str, str]:
    return {
        str(column.get("name")): str(column.get("logicalType") or "string")
        for table in contract.get("schema") or []
        for column in (table or {}).get("properties") or []
        if isinstance(column, Mapping)
    }


def _engine(project: Project, place: Relation) -> closing[Any]:
    """Open the database of a relation, read-only."""
    return closing(open_target(project.root, place.database))
