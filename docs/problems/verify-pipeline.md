# `verify-pipeline`: There is no single command that proves a migration is correct

- **Status:** in-progress
- **Depends on:** [`transforms`](transforms.md), [`standards`](standards.md), [`pack-framework`](pack-framework.md)
- **SPEC:** 11, 5.10

## Problem
Checks exist in pieces. Agents and humans need one `verify` with ordered steps, clear failures and stored evidence.

## Why it matters
Evidence is what sign-off approves.

## Scope
- Verify pipeline V1 to V7 plus V5b (binding equivalence); evidence writer
- V1 calls `check_standards` (`harness.core.standards`); SEC-003 tests: no secret reaches evidence (assigned by `standards`)

## Solved when
- `uv run harness verify RET-001 --steps V1-V7` is green with both bindings, and V5b shows identical outputs
- A missing column fails V6 with a hint; a failing quality rule fails V7

## Notes
- 2026-12-22 (found while planning `pack-framework`): V1 runs the standards engine and V7 runs pack checks (SPEC 13), so this problem depends on `standards` and `pack-framework` as well.
- From `signoff`: G3 to G6 take the whole `migrations/<ID>/evidence/` folder as default evidence (`harness.core.governance.evidence.default_evidence`), and every approval must cover the default evidence. Once verify writes there, a file added after a gate passed makes that gate's record invalid in `signoff status`, while `signoff check --apply` and the CI guard step back only on changed hashes. Give each gate its own evidence subset, and decide whether new uncovered evidence is a regression.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-22: built `harness verify <ID> [--steps] [--binding transform=B] [--platform duckdb] [--json]` (`src/harness/core/verify/`, `src/harness/cli_verify.py`).
  - Steps: V1 to V7 and V5b on DuckDB; V1 to V5 fail fast; V6 and V7 run on whatever was built (Q-061). V8 to V14 are `skipped` with their owners from the problem files: V8 `semantic-layer`, V9 and V13 `parity`, V10 to V12 `agent-runtime`, V14 `report-layer`.
  - Sandbox per migration (owner decision): `sbx_<id>_*`, dropped before each run, never `dev_*`. The preferred ingestion binding lands in `sbx_<id>_<landing schema>`, others in `sbx_<id>_<binding>_<landing schema>`; transform bindings build in `sbx_<id>_<binding>_<schema>`.
  - Evidence `evidence/summary.json`, validated by the `Evidence` model, secrets masked through the secrets binding (SEC-003). `implemented` opens only when V1 to V7 and V5b passed on the current inputs (Q-060). The inputs hash leaves out sign-off records and the manifest's `status` and `history`.
  - Pack checks run as ODCS `custom` quality rules with engine `harness` (owner decision, Q-059), and lint checks them. Library and SQL rules follow Q-056 to Q-058; a rule without severity is an error (Q-063); `text` rules are noted.
  - Gates G3 to G6 review their own evidence: G3 `summary.json` and the files its steps list, G4 `uat/`, G5 `shadow/`, G6 `decommission/` (Q-062).
  - RET-001 at the root lists `ingestion`, `transforms` and `target` (owner decision) and stays `inventoried`.
  - Minimal interfaces added elsewhere: a `prefix` for ingestion and transform `compile_job` and `run_ingestion`, `type_problems` in `transform/run.py`, `render_text` in `sql/files.py`, per-gate subsets in `governance/evidence.py`, `lint/quality.py`.
  - spec-guardian blocked once (an unbuilt mart passed V5; a SQL error the engine refuses ended in exit 3), plus majors on `implemented`, the inputs hash, G3 at an older commit, `text` rules and null keys. All fixed with tests. The re-review passed with follow-ups: a crash when a hidden landing failed with V5 selected (fixed, tested), infrastructure errors kept at exit 3 (only statements the engine refuses are findings), versions checked before V1, fail-fast wording in the docs; all done.
  - Left: no shipped contract uses a pack-check rule (the fixture and `evals/reference` mart contracts are oracle-hashed); `hashes.rendered` covers transform renders only, not ingestion renders; no step lists artifacts yet, so G3 reviews `summary.json` only until `parity` and `reconciliation` add theirs; whether a new file in a passed gate's folder steps back is for `uat-and-environments` and `operations`.
