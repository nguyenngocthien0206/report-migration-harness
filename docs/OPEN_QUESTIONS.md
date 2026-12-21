# Open questions

All kickoff questions were answered on 2026-12-17 (D-036 to D-040). Two licence questions came up while solving `skeleton` and are answered too (Q-032, Q-033). No question here waits for the owner; gaps found in the kickoff review that still need a decision are listed in `PROGRESS.md`.

The rest of this file lists **verification checkpoints**: facts about external tools and schemas that Claude Code must check against official docs while solving the problem that uses them, then pin with a date in `docs/REFERENCES.md`. They are not decisions. Checking them now would only produce facts that are stale by the time the code is written. When a checkpoint is verified, move it to "Resolved" with the source and date.

Claude Code MUST add a new entry whenever the spec or official docs are unclear, use the documented default, and reference the ID in code comments as `Q-xxx`. New entries that need an owner decision go to the owner, not to this checkpoint list.

## Verification checkpoints (Claude Code, while solving the named problem)

| ID | What to verify | Why it matters | Default until verified | Answered while solving |
| --- | --- | --- | --- | --- |
| Q-004 | Exact Ossie 0.1.1 field names and which converters exist for our targets | Export correctness | Export pinned to 0.1.1, experimental flag | `semantic-layer` |
| Q-005 | Does MetricFlow support ClickHouse and Fabric adapters? | Which semantic bindings a platform profile can declare | `sql_views` binding works everywhere; profiles mark metricflow `unknown` until verified | `semantic-layer` |
| Q-006 | Current artifact formats: Lakeflow Connect bundle resources (gateway + ingestion pipeline), Fabric Copy job item definition, Openflow connector parameters, Datastream config, ClickPipes config | Renderers must match today's APIs; several features are in preview | Render from official docs at implementation time, cite with date | `platform-rendering` |
| Q-009 | Headless CLI flags per agent vendor (Claude Code, others) for the runner | Runner templates | Claude Code template documented from current docs; others as examples | `agent-runtime` |
| Q-015 | Current MetricFlow YAML syntax for the installed version | metricflow binding templates must compile | Syntax from `docs/examples/binding-template.metricflow.orders.yml`; adapt the binding, never the canonical metric | `semantic-layer` |
| Q-017 | Soda Core data source support for the reference engine and target platforms, current SodaCL syntax | Monitoring two-binding rule | Verify then; if a platform is unsupported, profile marks soda `unknown`. Found 2026-12-17: Soda Core 4 uses data contract YAML instead of SodaCL, and needs `duckdb<2` | `monitoring-and-alerting` |
| Q-028 | Evidence version, project layout and component syntax to target; Node version in CI | `evidence` report binding | Verify via docs-researcher; build step optional when Node is absent | `report-layer` |
| Q-034 | Which mode applies in a Git worktree? SPEC 16.4 and D-043 say that the local settings file is per worktree, but current Claude Code reads the one of the main checkout (see `docs/REFERENCES.md`) | `/run-migration` relies on a worktree being in runtime mode | Keep the order of D-043: environment first, then the file of the worktree. The hooks and `harness guard` agree, because Claude Code passes its settings to them as environment variables | `agent-runtime` |
| Q-035 | Canonical translations that the docs leave open and that only a live engine settles (found while solving `canonical-sql`, sources in `docs/REFERENCES.md`): Fabric `AT TIME ZONE` with a CASE over the IANA-to-Windows map (CLDR 49) and whether `sys.time_zone_info` lists every mapped name; ClickHouse `DATE_ADD(unit, n, d)` and `DATE_DIFF(unit, a, b)`, `greatest`/`least` ignoring nulls (24.12 and later) and `round` through `Decimal(38, 9)`; Databricks `DATEADD(MONTH, ...)` keeping the month end; BigQuery `FORMAT_DATETIME` on a DATE; `to_utc` at clock changes, where the docs of BigQuery (repeated time: the first) and Fabric (skipped time: the offset after) differ from DuckDB; ClickHouse `CAST(Float64 AS Decimal(38, 9))` truncating or rounding, and the setting `least_greatest_legacy_null_behavior`; Snowflake week truncation without the session parameter `WEEK_START`; `round` of a double at a tie, which DuckDB rounds from the binary value (`round(2.675::double, 2)` is 2.68, `round(1.005::double, 2)` is 1.0) while Databricks, Snowflake, BigQuery and Fabric may round the decimal text, so every `round(a / b, n)` can differ, including the RET-001 example | Golden files of five platforms are checked at compile level only (SPEC 7.3) | Overrides in `platforms/<p>/functions.yaml` follow the docs; golden files reviewed against them; vectors run on DuckDB only | `platform-rendering` |
| Q-036 | Can SQL Server 2019 run on ARM machines? SPEC 22.1 allows emulation, but Microsoft neither tests nor supports it (found while solving `legacy-estate`, source in `docs/REFERENCES.md`) | `live` oracles on Apple Silicon | `harness demo setup` skips SQL Server on ARM with a warning; SPEC 22.1 also allows that | `legacy-oracle` |
| Q-037 | What proves "no executions in 180 days" (SPEC 6.1) on a live server? The execution statistics are lost at a restart and when a plan leaves the cache, the Query Store is off by default on 2017 and 2019 and keeps 30 days, and no view counts runs of a view (found while solving `legacy-sql-extraction`, sources in `docs/REFERENCES.md`) | `retire` from a live scan | Live counts are estimates. An object without a trace has an unknown count and is never `retire`; only a usage export (`--usage`) can say 0 | `legacy-sql-extraction` |
| Q-038 | Which permissions for the live scan? SPEC 6.1 and D-040 name VIEW DEFINITION, VIEW SERVER STATE, Query Store and SQL Agent metadata. `SQLAgentReaderRole` can also create jobs, and the server describes a result set only for a login that may run the object | The grants a DBA is asked for | `SELECT` on four `msdb` tables instead of the role; no `EXECUTE`, so column types are inferred from the definitions. `docs/en/extractors.md` has the tested grants | `legacy-sql-extraction` |
| Q-039 | Should `inventory/plan.yaml` be protected from agents? A person decides there (`overrides`, owner, priority, regulatory), but Appendix C does not list the file, so an agent can edit it (found in the review of `legacy-sql-extraction`) | An agent could change what is migrated | The CLI refuses agents, and the model refuses an override `by: agent:...`. The change is visible in the pull request | `signoff` |
| Q-040 | What does `incremental.strategy: insert_overwrite` mean on an engine without partitions? SPEC 5.6 allows it, but dbt-duckdb 1.12 has no such strategy (only `append`, `delete+insert`, `merge`, `microbatch`; found while solving `transforms`, sources in `docs/REFERENCES.md`) | `plain_sql` and `dbt` must build the same rows | `unique_key` names the partition columns; every row whose partition values are among the rows of the window is deleted, then the window is inserted. `plain_sql` writes DELETE and INSERT, `dbt` uses `delete+insert` on the same key. Documented in `docs/en/transforms.md`; a SPEC sentence is proposed | `transforms` |

## Resolved

Answered by the owner on 2026-12-17. Do not reopen without a change request (`/change-request`).

| ID | Question | Answer | Decision |
| --- | --- | --- | --- |
| Q-003 | Does the ODCS 3.2.0 JSON Schema accept `physicalType: query`? | Yes: `physicalType` is free text in the schema. Legacy contracts use `query` (verified on 2026-12-17, source in `docs/REFERENCES.md`) | D-001, D-044 |
| Q-007 | Which sandbox first for native renderers | Deferred by owner: stay fully neutral first; Databricks and Fabric renderers remain `render_only`; revisit when all problems are solved | D-036 |
| Q-032 | Is Soda Core 4 acceptable under the Elastic License 2.0? | Yes, as an optional extra that the harness never bundles (owner, 2026-12-17, while solving `skeleton`). SPEC 10 and D-030 still say SodaCL; Soda 4 uses contract YAML, so a `/change-request` is needed before `monitoring-and-alerting` | pending change request |
| Q-033 | Is `oletools` acceptable although it always installs `pcodedmp` (GPLv3)? | No. The harness only detects that a workbook contains VBA and flags it for human review; a person exports the macros as text, and the extractor reads that text (owner, 2026-12-17). VBA is expected to be rare. Still to verify in `excel-logic-extraction`: how to detect VBA in `.xls` | D-049 |
| Q-001 | When may agents see masked real data? | Never in this personal project (D-041). In an organization: after `agent-runtime` and `access-and-privacy` are solved, with written security approval (D-039) | D-039, D-041 |
| Q-002 | DataHub version and deployment | Self-hosted DataHub via Docker quickstart, opt-in `catalog` profile; version pinned in `demo/images.lock` while solving `catalog-and-lineage` | D-036 |
| Q-008 | Packs in a separate repo? | No. Packs live in this repo under `packs/`, locked by `packs.lock` | D-037 |
| Q-010 | OpenMetadata API details | Not needed now: OpenMetadata stays a stub | D-036 |
| Q-011 | License and visibility | MIT. Private until 2026-12-18, then public (D-048) | D-037, D-048 |
| Q-012 | Pack currency, timezone, MSISDN defaults | Multi-currency and multi-timezone packs; defaults VND, Asia/Ho_Chi_Minh, Vietnam MSISDN pattern as parameters | D-038 |
| Q-013 | Approval tooling beyond GitHub | GitHub only | D-037, D-041 |
| Q-014 | SQL Server Developer edition in Docker | Yes, on by default (`legacy` profile); `--no-docker` falls back to emulated | D-036 |
| Q-016 | SSRS VB filter expressions to SQL | Obsolete: SSRS is a stub since D-034 | D-034 |
| Q-018 | Canonical function semantics | Round half away from zero; ISO weeks starting Monday; store UTC, report in business timezone. Full catalog reviewed by the owner before `canonical-sql` is marked solved | D-038 |
| Q-019 | Forge identity verification | This repo: profile `solo`, signed commits, personal GitHub account. Profile `enterprise`: GitHub Team plan and `principals.yaml` | D-037, D-041 |
| Q-020 | Real principals and groups | This repo: every role is the owner (profile `solo`). Team-based model per domain kept for profile `enterprise` (SPEC 26.1) | D-037, D-041 |
| Q-021 | Retention periods | 7 years for sign-offs and evidence, 1 year for logs | D-039 |
| Q-022 | Slack / SMTP for dev alerts | Test doubles only | D-036 |
| Q-023 | Personal data regulation parameters | Parameter sets `vn_pdpl` and `eu_gdpr`; compliance fills values | D-039 |
| Q-024 | IaC binding | Terraform HCL with official providers | D-036 |
| Q-025 | SSRS subscription export format | Obsolete: distribution is captured from inventory hints and owner interviews | D-034, D-040 |
| Q-026 | BI tools for the hand-off spec | Obsolete: replaced by the report layer (excel, evidence, lightdash) | D-035 |
| Q-027 | SQL Server versions and permissions | 2017 and 2019; VIEW DEFINITION, VIEW SERVER STATE, Query Store, SQL Agent metadata granted | D-040 |
| Q-029 | Lightdash server | Self-hosted in Docker, opt-in `bi` profile | D-036 |
| Q-030 | Workbook formats | `.xlsm` with VBA and `.xls`; convert `.xls` with LibreOffice headless, never run macros | D-040 |
| Q-031 | Owner interviews for distribution | Yes, for every migration, reviewed at G1 | D-040 |
