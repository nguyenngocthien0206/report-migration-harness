# `canonical-sql`: Agents would write vendor SQL that only runs on one platform

- **Status:** solved
- **Depends on:** [`skeleton`](skeleton.md)
- **SPEC:** 7, 8

## Problem
If an agent writes Snowflake or Databricks SQL, the migration is locked to that platform and reviewers must know every dialect.

## Why it matters
One dialect with fixed semantics is the core of neutrality.

## Scope
- `platforms/_canonical/functions.yaml` with semantics and test vectors (round half away from zero, ISO weeks, UTC storage, D-038), including `to_local` and `to_utc` (D-047)
- `harness.core.sql`: parse, validate (NEU-002), alias rewriting through the AST, translate
- The reserved parameter `:business_timezone`: its value comes from `harness.businessTimezone` of the output contract and is written into the rendered SQL as a literal (D-047)
- Profiles, type maps and function overrides for duckdb, databricks, fabric, snowflake, bigquery, clickhouse
- `harness sql check|render`; SQL conformance suite

## Solved when
- `uv run pytest tests/conformance/sql` is green: vectors executed on the reference engine, golden translations for the other five platforms
- A canonical file using a vendor function fails NEU-002 with a hint suggesting the canonical function
- A mart whose SQL uses `:business_timezone` while its output contract declares no `harness.businessTimezone` fails `harness sql check`; the rendered SQL holds the declared zone as a literal

## Notes
- The function catalog is reviewed by you before this problem is marked solved.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-18: the owner reviewed the function catalog and marked the problem solved.
- 2026-12-18: third review: pass with follow-ups, all four fixed. Functions written without parentheses (`connect_by_root x`) and session names (`user`, `session_user`, `current_schema`) fail; `rollup`, `cube`, `fetch first` are refused by the allowlist and listed in the docs; the docs say how to keep money exact. Left: live-engine checks (Q-035); the owner's catalog review.
- 2026-12-18: fixes after the second review (verdict BLOCK on time-zone syntax):
  - Syntax is now an allowlist of ANSI select nodes, so unknown syntax fails; `at time zone`, `@` variables, table hints, `collate`, `similar to`, `glob`, `||`, `%`, `filter`, `with recursive` have their own hints. Cast types and typed literals are read whole, so `timestamp with time zone` and `string(10)` fail. `order by` is allowed in the final select only; date literals count for date arithmetic; CTE aliases and clashing input column types no longer give false findings.
  - Catalog and docs: `round` of a double and `to_utc` at a clock change may differ between platforms (Q-035 extended).
- 2026-12-18: fixes after the spec-guardian review (verdict BLOCK, every blocker and major fixed):
  - Syntax rules (`syntax.py`): vendor syntax (`qualify`, `ilike`, regular expressions, `[]`, `interval`, `pivot`, `lateral`, `unnest`, arrays, structs, JSON paths, lambdas, `distinct on`, `group by all`), more clock names, text compared with a date column, `+`/`-` on a date, argument counts, IANA names of literal zones. No more false findings on CTE column lists and `some`.
  - `/` divides doubles on every platform: the renderer casts the dividend, as DuckDB does; `round` of a quotient rounds the stored double. Snowflake `safe_divide` and week start fixed through overrides.
  - Golden files cover every vector (`<function>.<index>.sql`, 470 files), reviewed against `docs/REFERENCES.md`; `to_utc` has clock-change vectors.
  - Rendering refuses a platform without `typemap.yaml` or `functions.yaml` (exit 2); the CLI renders on all six platforms.
  - User docs `docs/en|vi/canonical-sql.md` and a `harness sql` section in the CLI reference.
  Left: live-engine checks (Q-035); the owner's catalog review.
- 2026-12-18: built `harness.core.sql` (parse, check, functions, render, types, vectors, files), `harness sql check|render`, NEU-002 in `harness lint`, the full catalog `platforms/_canonical/functions.yaml` (31 functions, typed vectors, new `kind` field) and profile, typemap and overrides for six platforms. 127 vectors pass on DuckDB; 160 golden files reviewed against the docs in `docs/REFERENCES.md`. Choices within the spec's freedom:
  - Date functions return dates; `date_diff` counts day, month, quarter or year boundaries and is spelled out with EXTRACT (Databricks counts whole units); weeks start on Monday through an inner step `monday_of`.
  - `/` is true division (a double on the reference engine); `greatest`/`least` ignore nulls; `concat` is null when any input is null.
  - Overrides are kept verbatim; casts to logical types use the platform typemap; `timestamp` is zone-free (`TIMESTAMP_NTZ` on Databricks).
  - Fabric maps IANA zone names to Windows names (CLDR 49) inside the override; ClickHouse rounds through `Decimal(38, 9)`.
  - An input without a server on the platform keeps its alias for the binding to resolve (`transforms`).
  Left: live-engine checks (Q-035); the owner's catalog review.
- 2026-12-18: plan approved; status in-progress.
- 2026-12-18: change request D-047 added `to_utc` and `:business_timezone` to the scope.
