"""Compare the legacy answer of one case with the target rows (SPEC 11.1 steps 4 to 7).

Both sides were computed on the reference engine (D-024) and arrive bounded by `max_rows`; they
are held in memory here and joined on the keys (Q-082). Values keep the types their side gave
them; numbers compare as decimals.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.artifacts.migration import AcceptedDifference, Parity, ParityMeasure
from harness.core.parity.accepted import ACCEPT_HINT, apply_accepted
from harness.core.parity.hints import Difference, classify, explain
from harness.core.parity.hints import shown as quote
from harness.core.parity.values import Key, Value, canonical, normalized_text, number_of, within
from harness.errors import ConfigError
from harness.interfaces import Finding

SHOWN = 3  # keys quoted in a message


@dataclass(frozen=True, slots=True)
class Side:
    """The rows of one side, with its column names."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]


@dataclass(frozen=True, slots=True)
class CaseResult:
    """What one case found. Counts follow `ParityResult` of the evidence."""

    name: str
    legacy_rows: int
    target_rows: int
    matched: int
    missing_in_target: int
    missing_in_legacy: int
    measure_failures: int
    accepted_applied: int
    totals: dict[str, tuple[Value, Value]]
    passed: bool
    findings: tuple[Finding, ...] = ()
    diffs: tuple[dict[str, Any], ...] = ()
    diff_columns: tuple[str, ...] = ()  # the header of `diffs/<case>.csv`, also without diffs


@dataclass(slots=True)
class _Record:
    measures: dict[str, Value] = field(default_factory=dict)
    attributes: dict[str, Value] = field(default_factory=dict)
    shown: tuple[Value, ...] = ()  # the key as the side gave it, before case folding


def compare_case(
    parity: Parity,
    case: str,
    legacy: Side,
    target: Side,
    accepted: Sequence[AcceptedDifference] = (),
    *,
    binding_diverged: bool = False,
    masked: Collection[str] = frozenset(),
) -> CaseResult:
    """Compare one case. `parity` is already merged with its profile (`spec.resolve`).

    Messages never quote a value of a target column in `masked` (Q-084).
    """
    where = f"parity.cases.{case}"
    keys = list(parity.keys.items())  # legacy name -> target name
    measures = {name: rule for name, rule in parity.measures.items()}
    attributes = list(parity.attributes.items())
    left = _records(parity, legacy, keys, measures, attributes, "legacy")
    right = _records(parity, target, keys, measures, attributes, "target")
    totals = _totals(measures, left, right)
    display = {key: r.shown for side in (right, left) for r, key in zip(*side, strict=True)}
    duplicates = _duplicates(left[1]) + _duplicates(right[1])
    if duplicates:
        shown = ", ".join(_shown_key(keys, display[key], masked) for key in duplicates[:SHOWN])
        finding = Finding(
            rule="V9/grain",
            severity="error",
            message=f"Case `{case}`: duplicate keys ({len(duplicates)}), such as {shown}.",
            hint=explain("grain", ""),
            location=where,
        )
        return CaseResult(
            case, len(legacy.rows), len(target.rows), 0, 0, 0, 0, 0, totals, False, (finding,)
        )
    legacy_by_key = dict(zip(left[1], left[0], strict=True))
    target_by_key = dict(zip(right[1], right[0], strict=True))
    missing = sorted((k for k in legacy_by_key if k not in target_by_key), key=_order)
    extra = sorted((k for k in target_by_key if k not in legacy_by_key), key=_order)
    both = sorted((k for k in legacy_by_key if k in target_by_key), key=_order)
    differences: dict[Key, dict[str, tuple[Value, Value]]] = {}
    for key in both:
        found = _mismatches(measures, legacy_by_key[key], target_by_key[key])
        if found:
            differences[key] = found
    findings: list[Finding] = []
    applied, problems = apply_accepted(case, keys, measures, accepted, differences, masked)
    findings += [
        Finding(
            rule="V9/accepted", severity="error", message=text, hint=ACCEPT_HINT, location=where
        )
        for text in problems
    ]
    failed = {key: values for key, values in differences.items() if values}
    if failed or missing or extra:
        findings.append(
            _hint_finding(
                case,
                where,
                keys,
                display,
                measures,
                legacy_by_key,
                target_by_key,
                failed,
                missing,
                extra,
                binding_diverged=binding_diverged,
                masked=masked,
            )
        )
    key_failures = len(missing) + len(extra) > parity.max_key_mismatch
    if parity.fail_on_total:
        findings += _total_findings(case, where, measures, totals, masked)
    measure_failures = len(failed)
    passed = not key_failures and not measure_failures and not problems
    passed = passed and not any(f.rule == "V9/total" for f in findings)
    if not key_failures and not measure_failures:
        # Missing keys within `max_key_mismatch` are allowed: their hint is not a failure.
        findings = [f for f in findings if f.rule in ("V9/accepted", "V9/total")]
    diffs = _diffs(
        keys, measures, attributes, legacy_by_key, target_by_key, missing, extra, differences
    )
    return CaseResult(
        name=case,
        legacy_rows=len(legacy.rows),
        target_rows=len(target.rows),
        matched=len(both) - measure_failures,
        missing_in_target=len(missing),
        missing_in_legacy=len(extra),
        measure_failures=measure_failures,
        accepted_applied=applied,
        totals=totals,
        passed=passed,
        findings=tuple(findings),
        diffs=tuple(diffs),
        diff_columns=_diff_columns(keys, measures, attributes),
    )


def _records(
    parity: Parity,
    side: Side,
    keys: list[tuple[str, str]],
    measures: Mapping[str, ParityMeasure],
    attributes: list[tuple[str, str]],
    name: str,
) -> tuple[list[_Record], list[Key]]:
    """Normalize the rows of one side (`legacy` or `target`) and return them with their keys."""
    legacy = name == "legacy"
    position = {column.lower(): index for index, column in enumerate(side.columns)}

    def index(legacy_name: str, target_name: str) -> int:
        wanted = legacy_name if legacy else target_name
        found = position.get(wanted.lower())
        if found is None:
            raise ConfigError(
                f"The {name} rows have no column `{wanted}`. Columns: {', '.join(side.columns)}."
            )
        return found

    key_at = [index(a, b) for a, b in keys]
    measure_at = {rule.column: index(a, rule.column) for a, rule in measures.items()}
    attribute_at = {b: index(a, b) for a, b in attributes}
    trim, empty = parity.normalize.trim_strings, parity.normalize.null_equals_empty
    fold = parity.normalize.case_insensitive_keys
    records, found_keys = [], []
    for row in side.rows:
        shown = tuple(normalized_text(row[i], trim, empty, False) for i in key_at)
        record = _Record(
            shown=shown,
            measures={column: row[i] for column, i in measure_at.items()},
            attributes={
                column: normalized_text(row[i], trim, empty, False)
                for column, i in attribute_at.items()
            },
        )
        records.append(record)
        key = tuple(normalized_text(value, False, False, fold) for value in shown)
        found_keys.append(tuple(canonical(value) for value in key))
    return records, found_keys


def _order(key: Key) -> tuple[tuple[int, str], ...]:
    return tuple((0, "") if part is None else (1, str(part)) for part in key)


def _duplicates(keys: list[Key]) -> list[Key]:
    return sorted((key for key, count in Counter(keys).items() if count > 1), key=_order)


def _mismatches(
    measures: Mapping[str, ParityMeasure], left: _Record, right: _Record
) -> dict[str, tuple[Value, Value]]:
    """The measures and attributes of one key that differ: column -> (legacy, target)."""
    found: dict[str, tuple[Value, Value]] = {}
    for rule in measures.values():
        a, b = left.measures[rule.column], right.measures[rule.column]
        if not within(a, b, rule):
            found[rule.column] = (a, b)
    for column, a in left.attributes.items():
        b = right.attributes[column]
        if canonical(a) != canonical(b):
            found[column] = (a, b)
    return found


def _totals(
    measures: Mapping[str, ParityMeasure],
    left: tuple[list[_Record], list[Key]],
    right: tuple[list[_Record], list[Key]],
) -> dict[str, tuple[Value, Value]]:
    totals: dict[str, tuple[Value, Value]] = {}
    for name, rule in measures.items():
        sums = []
        for records in (left[0], right[0]):
            numbers = [number_of(r.measures[rule.column]) for r in records]
            present = [n for n in numbers if n is not None]
            sums.append(sum(present, Decimal(0)) if present else None)
        totals[name] = (sums[0], sums[1])
    return totals


def _total_findings(
    case: str,
    where: str,
    measures: Mapping[str, ParityMeasure],
    totals: Mapping[str, tuple[Value, Value]],
    masked: Collection[str],
) -> list[Finding]:
    """`fail_on_total`: a total gets the tolerance of one value of its measure (Q-082).

    Each row within its tolerance can still add up to a total that is off: that drift is what
    `fail_on_total` catches.
    """
    found = []
    for name, rule in measures.items():
        legacy_total, target_total = totals[name]
        if not within(legacy_total, target_total, rule):
            found.append(
                Finding(
                    rule="V9/total",
                    severity="error",
                    message=f"Case `{case}`: the total of `{name}` is "
                    f"{quote(rule.column, legacy_total, masked)} in the legacy and "
                    f"{quote(rule.column, target_total, masked)} in the target.",
                    hint="The totals must match (`fail_on_total`). Read the row differences first.",
                    location=where,
                )
            )
    return found


def _hint_finding(
    case: str,
    where: str,
    keys: list[tuple[str, str]],
    display: Mapping[Key, tuple[Value, ...]],
    measures: Mapping[str, ParityMeasure],
    legacy_by_key: Mapping[Key, _Record],
    target_by_key: Mapping[Key, _Record],
    failed: Mapping[Key, dict[str, tuple[Value, Value]]],
    missing: list[Key],
    extra: list[Key],
    *,
    binding_diverged: bool,
    masked: Collection[str],
) -> Finding:
    pairs = [
        Difference(key, column, a, b)
        for key, values in failed.items()
        for column, (a, b) in values.items()
    ]
    names = [target for _, target in keys]
    columns = [rule.column for rule in measures.values()]
    gone = {key: legacy_by_key[key].measures for key in missing}
    added = {key: target_by_key[key].measures for key in extra}
    category, evidence = classify(
        names,
        columns,
        pairs,
        gone,
        added,
        shared=[key for key in legacy_by_key if key in target_by_key],
        binding_diverged=binding_diverged,
        masked=masked,
    )
    parts = []
    if missing:
        parts.append(
            f"{len(missing)} missing in the target, such as "
            f"{', '.join(_shown_key(keys, display[k], masked) for k in missing[:SHOWN])}"
        )
    if extra:
        parts.append(
            f"{len(extra)} missing in the legacy, such as "
            f"{', '.join(_shown_key(keys, display[k], masked) for k in extra[:SHOWN])}"
        )
    if failed:
        first = next(iter(failed))
        shown = "; ".join(
            f"`{c}` {quote(c, a, masked)} vs {quote(c, b, masked)}"
            for c, (a, b) in failed[first].items()
        )
        parts.append(
            f"{len(failed)} keys with different values, such as "
            f"{_shown_key(keys, display[first], masked)}: {shown}"
        )
    single = len(failed) + len(missing) + len(extra) == 1
    return Finding(
        rule=f"V9/{category}",
        severity="error",
        message=f"Case `{case}` differs ({category}): {'; '.join(parts)}.",
        hint=explain(category, evidence, single=single),
        location=where,
    )


def _shown_key(
    keys: list[tuple[str, str]], shown: tuple[Value, ...], masked: Collection[str]
) -> str:
    pairs = zip(keys, shown, strict=True)
    return "(" + ", ".join(f"{t}={quote(t, v, masked)}" for (_, t), v in pairs) + ")"


def _diff_columns(
    keys: list[tuple[str, str]],
    measures: Mapping[str, ParityMeasure],
    attributes: list[tuple[str, str]],
) -> tuple[str, ...]:
    columns = [target for _, target in keys] + ["status"]
    for column in [rule.column for rule in measures.values()] + [b for _, b in attributes]:
        columns += [f"{column}_legacy", f"{column}_target"]
    return tuple(columns)


def _diffs(
    keys: list[tuple[str, str]],
    measures: Mapping[str, ParityMeasure],
    attributes: list[tuple[str, str]],
    legacy_by_key: Mapping[Key, _Record],
    target_by_key: Mapping[Key, _Record],
    missing: list[Key],
    extra: list[Key],
    differences: Mapping[Key, dict[str, tuple[Value, Value]]],
) -> list[dict[str, Any]]:
    """One row per key that is not a clean match, for `diffs/<case>.csv`."""
    rows = []
    status = {key: "missing_in_target" for key in missing}
    status |= {key: "missing_in_legacy" for key in extra}
    status |= {key: "measure_mismatch" if v else "accepted" for key, v in differences.items()}
    for key in sorted(status, key=_order):
        left, right = legacy_by_key.get(key), target_by_key.get(key)
        shown = (left or right or _Record(shown=key)).shown
        row: dict[str, Any] = {t: value for (_, t), value in zip(keys, shown, strict=True)}
        row["status"] = status[key]
        for rule in measures.values():
            row[f"{rule.column}_legacy"] = left.measures[rule.column] if left else None
            row[f"{rule.column}_target"] = right.measures[rule.column] if right else None
        for _, column in attributes:
            row[f"{column}_legacy"] = left.attributes[column] if left else None
            row[f"{column}_target"] = right.attributes[column] if right else None
        rows.append(row)
    return rows
