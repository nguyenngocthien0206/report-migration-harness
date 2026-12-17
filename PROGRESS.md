# PROGRESS

Memory between sessions. Update whenever a problem changes status and before long breaks (use `/checkpoint`). The source of truth for each problem is its file in `docs/problems/`; this table mirrors it.

## Problems

| Problem | Status | Date | Notes |
| --- | --- | --- | --- |
| `skeleton` | solved | 2026-12-17 | merged in PR #1 |
| `artifact-validation` | in-progress | 2026-12-17 | built, waiting for the owner to mark it solved |
| `oracle-protection` | open | | |
| `signoff` | open | | |
| `standards` | open | | |
| `pack-framework` | open | | |
| `legacy-estate` | open | | |
| `legacy-sql-extraction` | open | | |
| `excel-logic-extraction` | open | | |
| `legacy-oracle` | open | | |
| `canonical-sql` | open | | |
| `ingestion` | open | | |
| `transforms` | open | | |
| `verify-pipeline` | open | | |
| `reconciliation` | open | | |
| `parity` | open | | |
| `semantic-layer` | open | | |
| `industry-packs` | open | | |
| `agent-runtime` | open | | |
| `report-layer` | open | | |
| `deliveries` | open | | |
| `uat-and-environments` | open | | |
| `monitoring-and-alerting` | open | | |
| `access-and-privacy` | open | | |
| `orchestration` | open | | |
| `platform-rendering` | open | | |
| `catalog-and-lineage` | open | | |
| `operations` | open | | |
| `evals` | open | | |
| `docs-and-ci` | open | | |

## Current focus
- Problem in progress: `artifact-validation`, on branch `problem/artifact-validation`.

## Decisions taken within the spec's freedom
- 2026-12-17 (`artifact-validation`): the Pydantic models are the source of the harness schemas; `harness schemas write` generates the JSON files and a test fails when they are outdated. ODCS and ODPS use the official schemas as published at their release tags.
- 2026-12-17 (`artifact-validation`): rule ids from the SPEC are used where they exist. Everything else is `V2/syntax`, `V2/schema`, `V2/reference` or `V2/layout`.
- 2026-12-17 (`artifact-validation`): `harness lint <file>` reports on that file but resolves references in the whole project, because the hook after an edit checks one file.
- 2026-12-17 (`artifact-validation`): a file in a managed folder that fits no known place is an error, so a misnamed file is never skipped in silence. Files whose schema belongs to a later problem (also `ops/` and `inventory/`) are listed as `not_checked`.
- 2026-12-17 (`artifact-validation`): `legacy.system` in a manifest must be a connection of `harness.yaml`.
- 2026-12-17 (`artifact-validation`): values of `harness.yaml` are not repeated in messages, because a rejected value may be a password.
- 2026-12-17 (`artifact-validation`): generated recons (`rec.l0.*`, `rec.l1.*`, `rec.l2.*`) have no file. Lint accepts their id when the ingestion spec, staging transform or mart they come from exists.
- 2026-12-17 (owner approved, for `artifact-validation`): `tests/fixtures/examples` becomes a small project in the SPEC 4.1 layout, with merged files split and missing files added. Wrong content in `docs/examples` is fixed too, so both stay in step.
- 2026-12-17 (owner approved, for `artifact-validation`): the landing contract example drops `_dlt_load_id` and `_dlt_id`. Each binding declares its own metadata columns, and V6 ignores exactly the declared ones.
- 2026-12-17 (owner approved, `skeleton`): cap DuckDB at the 1.5 line and keep the `soda` extra declared but outside `dev-all` until `monitoring-and-alerting`. Resolver test on Python 3.12: Soda 3 (`soda-core-duckdb` 3.5.6) forces DuckDB 1.0.0, Soda 4 (`soda-duckdb` 4.35.0) gives 1.5.6, without Soda 2.0.1. Whether Soda 4 still accepts SodaCL is part of Q-017.
- 2026-12-17 (owner approved, `skeleton`): `harness bindings list` shows the target status from SPEC 10 plus `implemented: false` while a binding module is empty.
- 2026-12-17 (`skeleton`): `installed` is null when a binding declares no packages. `require()` refuses a binding that is not implemented.
- 2026-12-17 (`skeleton`): `execute` and `deploy` are separate Protocols (`ExecutableBinding`, `DeployableBinding`), because SPEC 10 calls them optional.
- 2026-12-17 (`skeleton`): extractors register in their own entry-point group `harness.extractors`, because SPEC 4.1 keeps them outside `bindings/`.
- 2026-12-17 (`skeleton`): SPEC 10 entries without a binding name are not registered: platform auto-loaders, platform schedulers, platform API bindings, erasure executors, the privacy scanner and the docs site generator.
- 2026-12-17 (`skeleton`): core and interfaces may not import `harness.agent` or `harness.cli` either, so a tool cannot reach them indirectly.

## Open questions added
- Q-032 (Soda Core 4 licence) and Q-033 (oletools licence), both answered by the owner on 2026-12-17. Both need a `/change-request`:
  - before `monitoring-and-alerting`: D-030 and SPEC 10 say SodaCL, but Soda 4 uses contract YAML.
  - before `excel-logic-extraction`: D-040, SPEC 5.4.1 and 6.4 say the harness lists VBA; it now only detects it and reads macros exported by a person. SPEC 15.5 also gives RET-003 an `.xlsx` with VBA, and that format cannot hold macros: it should be `.xlsm`.

## New problems discovered
- (none yet; drafted with /new-problem)

## Known gaps and follow-ups
From `artifact-validation`, SPEC texts that need a decision (`/change-request`):
- SPEC 31 allows a `physical` block on landing contracts, but ODCS forbids extra keys and Appendix A has no `harness.physical`. Decide before `ingestion`.
- SPEC 7.1 mentions `harness.businessTimezone`, which is neither in Appendix A nor in `harness.yaml`. Decide before `canonical-sql`.
- A freshly scaffolded migration cannot pass lint: SPEC 5.3 requires `legacy.bundle`, `legacy.contract`, `target.*` and `parity` from the start, but SPEC 9 creates them in later states. Decide per field from which state it is required, before the problem that scaffolds migrations.
- `harness.columnMap` holds a column name or a constant, and nothing tells them apart, so lint cannot find a misspelled column. Decide before `pack-framework`.
- `group:...` names are declared nowhere, so lint only checks their format. Decide before `access-and-privacy`.
- The SPEC describes the classification, access, residency, purposes, change and retention policies only briefly, so their schemas are minimal. `standards/standards.yaml` has no described content and is not checked; `standards` owns it.

From `artifact-validation`, for later problems:
- `standards`: `harness lint` checks structure, not quality. ODPS does not require `status`, and the schema accepts any text; PRD-004 has to check it.
- `standards`: `applies_to` of a rule accepts no control figure, sign-off, policy, bundle or evidence yet, so REC-003, SGN-001, GOV-003 and LGC-001 cannot be written as rule files.
- `report-layer`: `replaces` in a report spec is not resolved to a workbook.
- `pack-framework`: `provides` in `pack.yaml` is not compared with the files of the pack. References to reference entities and parity profiles resolve through `provides` only.
- `ingestion`: the timestamps in the examples are in UTC+7, against D-038.
- `monitoring-and-alerting`: argument names of ODCS `library` checks are not validated, and custom quality engines in a contract could carry tool syntax.
- `${VAR}` in `harness.yaml` only works in free text values, not in fields with a fixed list or a number.

From `skeleton`:
- Entry points expose only `BindingInfo`. Nothing can obtain a working binding object yet; the first problem that implements a binding must add a lazy reference to its class.
- Protocols for run-time layers (monitoring, alerting, approvals, break store) only have the common methods. Their own problems add the rest.
- The `dbt` binding counts as installed when `dbt-core` is present, even without `dbt-duckdb`.
- `detect-secrets` reports names such as `secret_ref` in the examples; they are in `.secrets.baseline` and are not secrets.

From the kickoff review (2026-12-17), still open:
- Before `signoff`: commits are SSH-signed by default on this machine, so agent commits may carry the owner's signature; a solo sign-off needs a separate key. Evidence hashes need normalized content, and `oracle_hash` needs a definition.
- Before `legacy-oracle`: a postfilter predicate cannot express TEL-003 (time shift before grouping), MKT-002 (dedupe) or MKT-001 (FX lookup). RET-003 is snapshot-only, yet `live` = `emulated` is required for all 8. DuckDB returns DOUBLE for decimal division.
- Problem graph: cycles `industry-packs` / `agent-runtime` (V10 to V12) and `signoff` / `agent-runtime` (criterion 17); `ingestion` and everything after it do not reach `artifact-validation`; connectors and their conformance suite have no owner.

## Session log
<!-- newest first: date, problem, what changed, what is next -->
- 2026-12-17, `artifact-validation`: models and schemas of all artifacts, corrected examples, `harness lint`. spec-guardian: pass with follow-ups; findings fixed or recorded above. Next: the owner marks it solved, then `/next-problem`.
- 2026-12-17, change request: D-044 aligns contract, manifest and config fields with the examples. Next: `/solve artifact-validation`.
- 2026-12-17, `skeleton`: package, CLI, registry of 86 bindings and extractors, neutrality contract, CI, layout and docs stubs. spec-guardian: pass with follow-ups, all ten findings fixed or recorded above. Marked solved by the owner. Next: the `/change-request` and questions listed for `artifact-validation`.
- 2026-12-17, kickoff: kit reviewed, `skeleton` plan approved. Next: `/solve skeleton`.
