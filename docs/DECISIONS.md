# Architecture decisions (ADR log)

Format: context, decision, consequences, revisit when. Status `accepted` unless noted. After the kickoff, changing an accepted decision requires a new entry that supersedes it; never edit history silently.

---

## D-001 Contract and product standards: ODCS v3.2.0, ODPS v1.1.0
- **Context:** Bitol (LF AI & Data) released ODCS 3.2.0 and ODPS 1.1.0 on 2026-09-08. DataHub's `odcs` source and the Data Contract CLI support ODCS 3.0.0 to 3.2.0.
- **Decision:** Use ODCS v3.2.0 and ODPS v1.1.0. Vendor the official JSON Schemas pinned to release tags. Harness metadata goes in `customProperties` with prefix `harness.`.
- **Revisit when:** ODCS 3.3/4.0 or ODPS 1.2 ships.

## D-002 Git is the source of truth; catalogs are projections
- **Decision:** `CatalogClient` interface with bindings `file` (full), `datahub` (render_only, primary integration target), `openmetadata` (stub).
- **Consequences:** The pilot runs without a catalog server.

## D-003 Transformation: neutral transform specs; dbt is a binding (supersedes the kickoff draft "dbt for all platforms")
- **Decision:** Agents write transform specs plus canonical SQL (D-022). Bindings render them:
  - `plain_sql` and `dbt` are full bindings
  - `sqlmesh` is a stub
  - teams may export a standalone dbt project but it is an output, not the source
- **Consequences:** No transformation tool lock-in. Renderers carry the dialect and tool complexity.

## D-004 Metrics: neutral definitions in packs, multiple semantic bindings, Ossie as interchange
- **Context:**
  - Apache Ossie (formerly Open Semantic Interchange) is the vendor-neutral interchange spec, but its released version is 0.1.1 (2025-12-11).
  - Its `main` branch carries an unreleased 0.3.0.dev0 draft that the project says not to use in production.
  - The draft does not allow metrics referencing metrics (except model-scoped), so derived KPIs like ROAS, ARPU, churn and AOV are hard to express.
  - MetricFlow is Apache 2.0 (from v0.209.0), compiles metrics to SQL across dialects, and is the reference implementation contributed to OSI.
- **Decision:**
  1. Canonical metric definitions live in pack `metrics/<id>.yaml` (tool-neutral, canonical SQL expressions) with fixtures.
  2. Semantic bindings:
     - `sql_views` (harness compiles metrics to canonical SQL views)
     - `metricflow` (generated semantic models)
     - both are full and both must pass the semantic conformance suite
  3. `ossie` is an export binding pinned to 0.1.1, experimental; unsupported constructs are listed, never dropped silently.
- **Revisit when:** Ossie reaches 1.0 with derived metrics and at least two target platforms read it natively; then promote `ossie` to a full binding.

## D-005 Vendor-neutral agent interface
- **Decision:** AGENTS.md (canonical rules), Agent Skills (`agent/skills/*/SKILL.md`), MCP server, CLI. Vendor adapters wrap these. Guardrails that matter also live outside any agent (CI guard, hashes, CODEOWNERS).

## D-006 Synthetic data only in this phase
- **Decision:** No real data reaches agents or LLM providers. Masking code paths are implemented and tested anyway.
- **Revisit when:** Security approves a masked read-only replica (Q-001).

## D-007 Scope: data and semantic layer only
- **Decision:** No dashboard rebuilding; output ends at marts plus semantic definitions.

## D-008 Extractors: SSRS full, others stubbed
- **Decision:** The legacy side may start with one tool; SSRS is first. Other tools get interface stubs with documented approaches and a `manual` extractor. The neutral path starts at ingestion.

## D-009 Legacy emulation in the demo
- **Decision:** Legacy systems are SQL Server-shaped schemas on the reference engine. Legacy T-SQL runs via transpilation or a reviewed `emulation.sql`; evidence marks `oracle_mode: emulated`. An optional SQL Server Developer compose profile enables `live` mode (Q-014).

## D-010 Packs in scope
- **Decision:** `core`, `retail-ecommerce`, `telco`, `marketing` at `stable`. Banking and insurance out of scope.

## D-011 Language
- **Decision:** Code, identifiers, comments in English. User docs mirrored in `docs/en` and `docs/vi`. Glossary and metrics bilingual.

## D-012 Test set
- **Decision:** 8 synthetic SSRS reports (RET-001..003, TEL-001..003, MKT-001..002), each quirk covered by a negative test.

## D-013 Oracle modes
- **Decision:** `live`, `emulated`, `snapshot`; report-side filters reproduced by an owner-approved `postfilter`. Every evidence file records the mode.

## D-014 Oracle protection
- **Decision:** CODEOWNERS, `harness guard` with label `oracle-change-approved`, `oracle_hash` checked in verify, agent hooks, read-only connections. No layer is trusted alone.

## D-015 Harness tech stack
- **Decision:** Python 3.12, uv, typer, pydantic v2, ruamel.yaml, jsonschema, sqlglot (behind `harness.core.sql`), import-linter, ruff, mypy, pytest. Tool libraries (duckdb, dlt, dbt, metricflow, airflow, SDKs) only as optional binding extras.

## D-016 License (superseded by D-037)
- **Decision:** Apache-2.0, matching ODCS, ODPS, Ossie and MetricFlow (Q-011). Replaced by MIT in D-037.

## D-017 Platform neutrality: one spec, platform profiles, bindings
- **Context:** Ingestion and orchestration are platform-specific, for example Fabric Copy job and Databricks Lakeflow Connect.
- **Decision:** One core spec with neutral intent. Each platform has:
  - a declarative profile (capabilities per layer)
  - a type map
  - canonical function overrides

  The planner selects bindings by profile and preference and reports fallbacks. Agents never hand-write native artifacts.

## D-018 Native bindings in the pilot
- **Decision:** Native bindings are `render_only` with golden and structural tests, and `deploy()` stays behind flags:
  - Databricks Lakeflow Connect and Fabric Copy job (ingestion)
  - Airflow, Databricks Jobs and Fabric pipeline (orchestration)
  - DataHub (catalog)

  The first platform with a sandbox gets promoted to `full` by passing conformance against it (Q-007).

## D-019 Executable ingestion bindings: `sql_copy` and `dlt`
- **Decision:** Two full ingestion bindings satisfy the two-binding rule:
  - `sql_copy`: built into the harness, connector-based, supports full, incremental and merge loads and soft deletes
  - `dlt`: an open-source library with many destinations, including Fabric

  Neither is mandatory; the planner prefers native bindings when available and allowed.

## D-020 Platforms in scope
- **Decision:** `duckdb` as reference engine (full); `databricks`, `fabric` (render_only, first native candidates); `snowflake`, `bigquery`, `clickhouse` (render_only).

## D-021 Neutrality is enforced, not promised
- **Decision:**
  - `harness.core` and `harness.interfaces` import no binding or tool package (import-linter, NEU-003).
  - Neutral artifacts contain no tool syntax (NEU-001).
  - Bindings register via entry points as optional extras.

## D-022 Canonical SQL
- **Context:** The user chose one standard dialect with harness-managed translation.
- **Decision:**
  - Agents write one ANSI-based SQL subset with a fixed function catalog (`platforms/_canonical/functions.yaml`) whose semantics and test vectors are defined by the harness.
  - Inputs are referenced by aliases declared in transform specs.
  - Renderers translate per platform through the transpiler, with per-platform overrides, and are tested by the SQL conformance suite.
- **Consequences:**
  - Agents and reviewers read one dialect.
  - Unsupported functions are rejected early (NEU-002).
  - Some platform-specific optimizations live in `binding_hints`, never in SQL.

## D-023 Two-binding rule
- **Decision:** Each layer (ingestion, transform, semantic, connectors) must have at least two `full` bindings passing the same conformance suite (NEU-004). Orchestration has one executable binding (`local`) plus structural equivalence for rendered ones.
- **Consequences:** More upfront work. Neutrality is demonstrated by tests, not claimed.

## D-024 Reference engine
- **Decision:** DuckDB is the reference engine for tests, fixtures, emulation and parity collection in this phase. It is accessed only through the connector interface and is replaceable.

## D-025 Pipeline specs
- **Decision:** Scheduling and dependencies are neutral (`pipelines/*.pipeline.yaml`). Orchestration bindings:
  - `local` (full)
  - `airflow`, `databricks_jobs`, `fabric_pipeline` (render_only)
  - `dagster` (stub)

## D-026 Build kit keeps full Claude Code configuration
- **Context:** The user chose to keep complete Claude Code configuration for building the repository.
- **Decision:** The kit ships:
  - `CLAUDE.md` (imports AGENTS.md)
  - `.claude/settings.json` with hooks
  - subagents and build skills

  Runtime agent rules stay vendor-neutral in AGENTS.md and Agent Skills, and the hooks delegate to `harness guard --hook` so the same policy serves any agent.

## D-027 Multi-level reconciliation with breaks and bridges
- **Context:** Parity alone proves equivalence with the legacy report, not conservation across hops or agreement with business totals.
- **Decision:**
  - Reconciliation levels L0 (source to landing) to L4 (mart to control figures), auto-generated from specs and overridable with approval.
  - Bridges explain differences; breaks are tracked to resolution with root-cause codes.
  - Reconciliation runs during migration (V13) and after cutover (scheduled).

## D-028 Governance as code
- **Decision:**
  - Abstract roles mapped to principals in `governance/roles.yaml`; CODEOWNERS is generated from it.
  - An approval matrix with separation of duties.
  - Policies as code: classification, access, retention, residency, AI usage, change. Access policies are rendered to platforms by bindings and tested by persona queries.
  - Agents are never approvers.

## D-029 Sign-off in Git plus forge approvals
- **Context:** The user chose sign-off files in Git plus PR approval.
- **Decision:**
  - Six gates G1 to G6 with sign-off records `migrations/<ID>/signoffs/<gate>.yaml`.
  - A record counts only when the PR is approved on the forge by the same principal (`git` approvals binding, GitHub first).
  - Records bind to evidence hashes; any evidence change invalidates them.
  - Jira and ServiceNow are stub bindings for later.

## D-030 Monitoring and alerting bindings
- **Context:** The user chose Soda Core as the second monitoring binding, and email plus Slack for alerts.
- **Decision:**
  - Monitoring bindings `builtin` and `soda` (both full, same conformance suite); `platform_native` render_only.
  - Alerting bindings `email`, `slack` and generic `webhook` (full); `teams` and `pagerduty` stubs.
  - Monitors are derived from contracts, recon specs and pack metrics, plus extra monitor specs.

## D-031 Environments dev, uat, prod
- **Context:** The user chose a dev to uat to prod promotion flow.
- **Decision:**
  - Promotion requires G3 for `uat` and G4 for `prod`.
  - Artifacts must be hash-identical across environments; only environment config differs.
  - Deploy happens through bindings when enabled, otherwise through deployment bundles handed to platform teams.

## D-032 Lineage via OpenLineage
- **Decision:** Static lineage from specs plus runtime OpenLineage events from executors (file transport full, HTTP transport render_only), so any OpenLineage-compatible catalog can consume them without coupling the core to a catalog.

## D-033 Architecture coverage scope
- **Context:** The user asked for coverage of every component of a data architecture.
- **Decision:** `docs/COVERAGE.md` is the authoritative coverage matrix, using platform layers plus DAMA-DMBOK knowledge areas.
  - Added to scope:
    - file, API and SaaS sources (full); stream sources (interface)
    - physical design and modeling patterns
    - reference data management
    - deliveries replacing report subscriptions
    - platform resources as code and secrets
    - data lifecycle, privacy, the data documentation site
    - presentation disposition with a BI hand-off spec
  - Out of scope with named extension points: MDM golden records, streaming transforms, ML feature stores, unstructured content, dashboard building.
- **Consequences:** More milestones carry more scope; acceptance criteria 18 to 25 make each addition testable.

## D-034 Legacy starting point: SQL Server export objects plus Excel workbooks (supersedes D-008; amends D-012)
- **Context:** In the real estate, people ran SQL Server views and stored procedures to export data to Excel, then built reports in Excel with pivots, formulas, Power Query and macros.
- **Decision:**
  - Full extractors: `sqlserver_object` (views, procedures, functions; parameters, result sets, procedural features, reads and writes, upstream ETL chain) and `excel_workbook` (data sources, pivots, formula patterns, Power Query M, VBA listing never executed, snapshots).
  - SSRS and other report tools become stubs.
  - Inventory scans the SQL Server catalog, usage and a workbook folder, and links workbooks to export objects.
  - ETL procedures are absorbed as transforms.
  - The new oracle mode `workbook_snapshot` covers numbers found in workbooks.
  - The 8 demo migrations are re-cast as export objects plus workbooks, with quirks split between SQL and Excel.
- **Consequences:**
  - Business logic hidden in Excel becomes visible and testable (LGC-003).
  - Procedures with procedural T-SQL need reviewed `emulation.sql` in the demo or `live` mode later.

## D-035 Report layer: neutral report spec, open-source bindings (supersedes D-007)
- **Context:** Reports will be rebuilt on open-source tools; the user prefers BI-as-code tools (Evidence, Lightdash).
- **Decision:**
  - A neutral report spec (`reports/*.report.yaml`).
  - Bindings:
    - `excel`: full, open-source library; keeps users' familiar format and feeds deliveries
    - `evidence`: rendered, and built when Node is present; Evidence is MIT-licensed BI as code with SQL and markdown
    - `lightdash`: render only, content-as-code YAML; requires dbt and a Lightdash server
    - `superset`, `metabase`: stubs
  - Report conformance and report parity (V14, L3b) against replaced workbooks.
- **Consequences:**
  - Output no longer stops at marts.
  - Pixel-perfect Excel layout replication stays out of scope.

## D-036 Local stack and tool choices (kickoff answers, 2026-12-17)
- **Context:** Owner answers to Q-002, Q-007, Q-010, Q-014, Q-022, Q-024, Q-029.
- **Decision:**
  - **Docker services.** SQL Server 2019 Developer edition in Docker is on by default for the demo legacy estate (`live` oracle mode, catalog scan, usage). Emulated oracles stay as the fallback and are tested equal to `live`.
  - **Catalog.** DataHub self-hosted via Docker quickstart for catalog integration (opt-in profile). OpenMetadata stays a stub.
  - **Lightdash.** Self-hosted in Docker (opt-in profile), so the `lightdash` report binding can be uploaded and validated, not only rendered.
  - **IaC.** The binding renders Terraform HCL using official providers.
  - **Alerting in dev.** Test doubles only; no real Slack or SMTP endpoints.
  - **Native platforms.** No sandbox is chosen. Databricks and Fabric renderers stay `render_only`, and the project stays fully neutral first. Promotion to `full` is a later decision (Q-007 deferred).
- **Consequences:**
  - The default demo needs Docker and about 2 GB RAM for SQL Server.
  - The SQL Server image is x86-64 only, so ARM laptops run it emulated or use `--no-docker`.
  - DataHub and Lightdash are heavy, which is why they are opt-in profiles.

## D-037 Repository, forge and principals
- **Context:** Owner answers to Q-008, Q-011, Q-013, Q-019, Q-020. Owner asked for the best enterprise pattern for roles.
- **Decision:**
  - **License and visibility.** MIT, private repository (supersedes D-016).
  - **Forge.** GitHub. The organization must be on GitHub Team (or a higher plan), because protected branches with required reviews and code owners are not available for private repositories on GitHub Free; without them, gate approvals cannot be enforced.
  - **Approvals.** Approval tooling is GitHub only (no Jira or ServiceNow integration).
  - **Principals.** Approval roles map to GitHub teams per domain (SPEC 26.1), with at least two members per team. `governance/principals.yaml` maps usernames to corporate identities and is reviewed quarterly.
  - **Holding several roles in the pilot.** One person may hold several roles, but self-approval stays forbidden and each gate needs two distinct humans (SGN-002). A break-glass path exists with post-hoc review (SGN-003).
  - **Packs.** Packs live in this repository under `packs/`, locked by `packs.lock`; no separate repository.
- **Consequences:**
  - Generated CODEOWNERS reference teams.
  - Onboarding and offboarding happen in GitHub team membership, not in YAML.

## D-038 Canonical semantics and pack defaults
- **Context:** Owner answers to Q-012 and Q-018.
- **Decision:**
  - **Rounding.** `round` is half away from zero, matching SQL Server and Excel.
  - **Weeks.** Weeks are ISO 8601 and start on Monday; Sunday-start legacy logic uses an explicit function.
  - **Time.** Timestamps are stored in UTC; business days and months use the declared business timezone (default `Asia/Ho_Chi_Minh`) through `to_local` in transforms.
  - **Packs.** Packs are multi-currency and multi-timezone: monetary measures carry currency, cross-currency sums convert through `fx_rates` with a declared rate rule. Defaults are VND and `Asia/Ho_Chi_Minh`, as parameters.
- **Consequences:**
  - The TEL-003 quirk (Power Query adding 7 hours) becomes an explicit `to_local` in the transform.
  - The MKT-001 FX sheet becomes `fx_rates` reference data with a rate rule.

## D-039 Privacy regimes, retention and real data access
- **Context:** Owner answers to Q-001, Q-021, Q-023.
- **Decision:**
  - **Regimes.** Policies support two parameter sets: `vn_pdpl` (Law on Personal Data Protection No. 91/2025/QH15 and Decree 356/2025/ND-CP, in force since 2026-01-01) and `eu_gdpr`. Compliance fills the values; the harness encodes structure only.
  - **Retention.** 7 years for sign-offs and evidence, 1 year for logs.
  - **Real data.** Agents may see masked real data from a read-only replica only after the `agent-runtime` and `access-and-privacy` problems are solved, and only with written security approval recorded as a policy change; until then, synthetic data only (D-006).
- **Consequences:** Retention classes in policies get concrete defaults; compliance can still override per regime.

## D-040 Legacy estate facts
- **Context:** Owner answers to Q-027, Q-030, Q-031.
- **Decision:**
  - **SQL Server.** The legacy servers are SQL Server 2017 and 2019. Read-only grants are available: `VIEW DEFINITION`, `VIEW SERVER STATE`, Query Store and SQL Agent metadata in `msdb`. Live inventory uses all of them.
  - **Workbooks.** The estate contains `.xlsm` with VBA and legacy `.xls`. `.xls` files are converted with LibreOffice headless in a sandbox with macros disabled, keeping the original hash; VBA is listed from originals with oletools and never executed. No `.xlsb` or password-protected files are expected; if found, they are rejected with a message.
  - **Distribution.** Owners are interviewed for every migration; the interview is a required part of `analysis.md` reviewed at G1.
- **Consequences:**
  - The demo estate includes one `.xls` workbook (MKT-001) to exercise conversion.
  - DLV-001 has interview evidence for every distribution entry.

## D-041 Personal project, solo maintainer (amends D-037 and D-039)
- **Context:** The owner clarified on 2026-12-17 that this is a personal project with one human.
- **Decision:**
  - **Governance profiles.** The harness keeps the full enterprise governance model as a product capability (profile `enterprise`, tested against a mocked forge). This repository runs with profile `solo`: one human holds every role, sign-offs are bound to that human's signed commits, and agents still never approve.
  - **Forge.**
    - A personal GitHub account on the Free plan is enough. Protected branches are not available for private repositories on Free, so enforcement relies on the local hooks, the harness guard and CI as a signal.
    - Required PR reviews are not used, because an author cannot approve their own pull request.
    - Making the repository public later would enable branch protection on Free.
  - **Teams.** No GitHub teams; `roles.yaml` maps every role to the owner's username. `principals.yaml` holds one entry.
  - **Real data.** No real data in this project at any point (D-006 stays in force without the exception from D-039). Real Excel files or SQL definitions from any employer are never committed; their structure is reproduced as synthetic look-alikes.
  - **Compliance.** No compliance owner. The `vn_pdpl` and `eu_gdpr` parameter sets ship as structure with clearly marked example values.
- **Consequences:**
  - SGN-002 applies to `enterprise` only.
  - SGN-004 prevents `solo` from ever being used with real data.

## D-042 Problem-driven backlog instead of numbered milestones
- **Context:** The owner prefers to state problems and solve them one by one, without numbering.
- **Decision:**
  - `docs/ROADMAP.md` (M0 to M13) is replaced by `docs/problems/`: one file per problem with a stable kebab-case slug, the problem statement, why it matters, scope, "Solved when" checks, dependencies and a log.
  - Dependencies define what is ready, not a schedule; any unblocked problem may be picked.
  - Commands:
    - `/next-problem`: lists ready problems and recommends one
    - `/solve <slug>`: plans, tests, implements, verifies, reviews and records
    - `/new-problem`: drafts newly discovered problems
  - One problem, one branch `problem/<slug>`, one PR.
  - Only the human marks a problem `solved`.
  - SPEC 24 criteria are each owned by the problem that cites them.
- **Consequences:**
  - References to milestones in SPEC, DECISIONS, OPEN_QUESTIONS, skills and subagents now name problems.
  - The backlog grows as problems are discovered, which is expected.

## D-043 Harness modes work in the VS Code extension
- **Context:** The owner uses Claude Code in the VS Code extension, where a launch command cannot be prefixed with environment variables.
- **Decision:**
  - Modes live in the `env` block of `.claude/settings.local.json` (git-ignored, per worktree), set only by the human with `.claude/mode.sh`. Hooks and `harness guard` read the environment first, then that file.
  - The agent is blocked from changing settings, hooks, the mode script or mode variables, through both file edits and shell commands.
  - A separate worktree opened in its own VS Code window has its own `settings.local.json`, so `/run-migration` runs in runtime mode by default.
- **Consequences:**
  - The same rules hold in the terminal and in the IDE.
  - The Bash guard is pattern-based, so CI (`harness guard`) remains the final enforcement.

## D-044 Contract, manifest and config fields follow the examples (amends SPEC 5.1, 5.3, 5.9, Appendix A)
- **Context:** The kickoff review found fields that other SPEC sections and the normative examples use, but that the field lists do not name. Strict schemas would reject the examples. Some names were left over from the SSRS starting point that D-034 replaced.
- **Decision:**
  - **Contracts.** `harness.kind` accepts `ref`. `harness.legacyObject` replaces `harness.legacyDataset`, and `harness.legacyWorkbooks` is added.
  - **Manifest.** `reconciliations`, `deliveries`, `uat.cases`, `presentation` and `legacy.oracle.workbook_snapshot` are listed. `legacy.workbooks` points to workbook bundles, not to the Excel files.
  - **Project config.** `secrets`, `environments` and `alerting` are listed, and `report` is a layer under `bindings`. The `deploy` flag lives only in `environments` and is false by default. The reference engine stays under `platforms`.
  - **Strictness.** Unknown `harness.*` properties, manifest fields and config keys are errors.
- **Consequences:**
  - The harness schemas can be strict from the start.
  - Examples that disagree are fixed while solving `artifact-validation`.
- **Revisit when:** a new problem needs another field; it then extends the field list through a change request.

## D-045 Platforms that ODCS does not list use a custom server (amends SPEC 5.1, Appendix A)
- **Context:** SPEC 5.1 said that the server `type` must exist in `platforms/`. ODCS 3.2.0 has a closed list of server types, and Microsoft Fabric is not on it. Source systems such as SQL Server are on that list but are not target platforms.
- **Decision:**
  - The platform of a server is its `type`. When ODCS has no such type, the server uses `type: custom` and names the platform in the custom property `harness.platform`.
  - In `land`, `in`, `mart` and `ref` contracts the platform must exist in `platforms/`.
  - `sys` and `legacy` contracts name the source system type.
- **Consequences:**
  - Contracts stay valid against the vendored ODCS schema.
  - Bindings read the platform through one harness function, never from `type` directly.
- **Revisit when:** a later ODCS release adds a Fabric server type.

## D-046 What `oracle_hash` covers (amends SPEC 9, details D-014)
- **Context:** SPEC 5.3, 9 and 11 use `oracle_hash` but never say what it is computed from. Without a definition, two tools could disagree about whether an oracle changed.
- **Decision:**
  - The hash covers the parts that SPEC 9 protects in the state that records it: the legacy side from `analyzed`, and also the target contract, parity, accepted differences, reconciliations and control figures from `specified`.
  - Content is normalized, so line endings and comments in the manifest do not change the hash. Comments in other files do.
  - An approved oracle change is recorded by moving the migration back and entering the state again, which needs the gate again. Moving back needs a reason and a human.
- **Consequences:**
  - An oracle that changed without approval fails V2, even when hooks and CI were bypassed.
  - Adding an accepted difference after `specified` needs a new approval.
- **Revisit when:** accepted differences are so frequent that repeating G2 gets in the way.

## D-047 Where the business timezone is declared (amends SPEC 5.6, 5.9, 7.1, 13, Appendix A; details D-038)
- **Context:** SPEC 7.1 used `harness.businessTimezone` without defining it, and the RET-001 example stored local time against D-038.
- **Decision:**
  - The business timezone of a report is `harness.businessTimezone` on its mart contract. Canonical SQL reads it as the reserved parameter `:business_timezone`; renderers write it as a literal.
  - `business.timezone` in `harness.yaml` (default `Asia/Ho_Chi_Minh`) only proposes the value for new contracts.
  - Packs do not set it.
  - Sources that store local time declare it with the ODCS option `logicalTypeOptions.defaultTimezone`; staging converts with `to_utc`.
- **Consequences:**
  - The value is part of the approved target contract, so `oracle_hash` and the guard protect it. Changing it after `specified` needs a step back and the label.
  - Changing `harness.yaml` never moves an approved report.
  - The function catalog gains `to_utc`.

## D-048 Public repository, so that rules on `main` are enforced (amends D-037, D-041)
- **Context:** On 2026-12-18 the owner created the ruleset `protect-main`, but GitHub does not enforce rulesets on a private repository of a personal account on the Free plan. D-041 foresaw that a public repository would enable enforcement.
- **Decision:**
  - **Visibility.** The repository is public (supersedes "private repository" in D-037). The license stays MIT.
  - **Enforcement on `main`** (supersedes "CI as a signal" in D-041):
    - a pull request is required, with no required approvals (D-041);
    - the status checks `guard` and `checks` must pass, on a branch that is up to date;
    - force pushes and deletion are blocked.
  - **Content.** Unchanged: synthetic data only and no secrets (D-006, D-041).
- **Consequences:**
  - The whole history becomes public, including commit author names and emails. A secret scan before the change found only placeholders (`.secrets.baseline`).
  - Only people with triage permission can add labels, so only the owner can add `oracle-change-approved`.
  - Pull requests from forks run `guard` and `ci` with a read-only token and no secrets. Workflows must keep the `pull_request` trigger and never use `pull_request_target`.
  - A pull request can still change the guard or its workflow, so changes to `.github/` and `src/harness/core/` need the owner's review (follow-up from `oracle-protection`).

## D-049 VBA is detected, not extracted (amends D-034, D-040; SPEC 5.4.1, 6.4, 15.5, 15.6)
- **Context:** Owner answer to Q-033. `oletools` always installs `pcodedmp` (GPLv3), and VBA is expected to be rare. SPEC 15.5 also gave RET-003 an `.xlsx` workbook with VBA, a format that cannot hold macros.
- **Decision:**
  - The harness only detects that a workbook contains VBA. It does not read code from the workbook, and `oletools` is not used.
  - A person exports the modules as text. The extractor reads that text and records the path and hash of each file.
  - VBA without exported text needs human review: it needs a disposition before G1.
  - When detection is not possible, the workbook counts as containing VBA.
  - The RET-003 workbook is `.xlsm`.
- **Consequences:**
  - No GPL dependency.
  - The harness cannot prove that the exported text is complete or matches the workbook. The G1 approvers confirm it.
  - The `vba` field of the workbook bundle becomes an object.
- **Revisit when:** VBA turns out to be common, or a library with a permissive license can read it.

## D-050 Manifest fields are required from the state that creates them (amends SPEC 5.3, 6.1, 9)
- **Context:** SPEC 5.3 required the bundle, contracts, target and parity from the start, but SPEC 9 creates them in later states. A freshly scaffolded migration could not pass `harness lint`.
- **Decision:**
  - SPEC 5.3 names the state from which each field is required.
  - A field may be filled in earlier, and is then checked.
  - `harness state set` refuses a state when a field required from it is missing.
  - A blocked migration keeps the requirements of its last state on the main path.
  - People complete owner, reviewers, pack, priority and regulatory in `inventory/plan.yaml` before scaffolding.
- **Consequences:**
  - `harness lint` can run on every migration from its first commit.
  - The JSON Schema lists only the fields that are always required. `harness lint` checks the rest.
- **Revisit when:** the states of SPEC 9 change.

## D-051 Physical design of a landing contract is a custom property (amends SPEC 31, Appendix A)
- **Context:** SPEC 31 allowed a `physical` block on landing contracts, but the ODCS 3.2.0 schema forbids unknown keys, so such a contract could never pass `harness lint`.
- **Decision:**
  - A landing contract declares the block as the custom property `harness.physical`. Transform specs keep `physical`.
  - The property has no `retention_class`, because every contract already has `harness.retentionClass`.
  - Landing contracts do not use the ODCS fields `partitioned` and `partitionKeyPosition`. They cannot hold a partition transform, and a second place could contradict the first.
- **Consequences:**
  - Landing contracts stay valid ODCS.
  - ODCS tools of third parties show the physical design only as a custom property.
- **Revisit when:** ODCS gets fields for partition transforms and clustering.

## D-052 Profiles state physical design; meaning of schema evolution; a command to run ingestion (amends SPEC 5.5, 8)
- **Context:** SPEC 31 lets the planner report unsupported physical items, but no profile key said what a platform supports. SPEC 5.5 named the `schema_evolution` policies without defining them, and no command ran an ingestion spec.
- **Decision:**
  - Platform profiles get the optional block `physical`. A platform without it supports only its native table format.
  - `allow`, `ignore` and `fail` mean what SPEC 5.5 now says, for every binding.
  - `harness ingest run` runs a spec on the reference engine only, and ends with the L0 comparison. Partitions, breaks and diagnosis stay in `reconciliation`.
- **Consequences:** Two bindings can be compared on changes of the source structure. Deploying and running on cloud platforms still needs the gates.
- **Revisit when:** A platform supports a design item only for some table formats, such as partitions of Iceberg tables on Snowflake.

## D-053 Industry pack coverage and sources (amends SPEC 15.1, 15.4, 15.5, 15.6; amends D-012)
- **Context:** The owner wants packs to cover industries as broadly as the Databricks industry data models and Microsoft Common Data Model (CDM). The Databricks models are under the "DB license", which allows use only "in connection with your use of the Databricks Services"; the harness is MIT and platform-neutral. CDM content is CC BY 4.0 and its code MIT, with no platform restriction (sources in `docs/REFERENCES.md`, section "Industry data models", retrieved 2026-12-22).
- **Decision:**
  - **Coverage.** Besides `core`, 25 packs in 8 groups: 4 functional and 21 industry packs (SPEC 15.4.1). The demo packs `retail-ecommerce`, `telco` and `marketing` keep their content and the 8 demo migrations.
  - **Depth.** Every pack reaches `stable` with the content SPEC 15.4 asks of every industry and functional pack, and every group adds demo migrations (SPEC 15.5). The demo packs keep their metric lists; the minimum of 10 metrics applies to the new packs. The global acceptance criteria keep the 8 demo migrations; each group's problem accepts its own.
  - **Sources, clean room.**
    - Pack names, entities, metrics, glossary and fixtures are written by the project.
    - The Databricks industry data models serve only to check that no major industry is missing. Their files are never opened, downloaded, run or copied, and none of their domain, sub-domain, table or attribute names are used.
    - CDM and Microsoft industry models are references for what an area needs; no CDM entity, attribute or description is copied, so no CC BY notice is needed. Microsoft names and trademarks are not used.
    - Open standards whose licenses allow it may be followed by name and structure, with a source line in the pack README: HL7 FHIR (CC0), OMOP CDM (Apache 2.0), CDISC (MIT). ACORD, TM Forum SID, ARTS and ISO 20022 are named only, until their terms are verified.
    - Group names come from the section titles of public classifications, UN ISIC Rev. 5 and NAICS 2022 (sources in `docs/REFERENCES.md`, section "Industry classifications"); pack names are plain words.
  - **Migration ids.** A pack with migrations declares `id_prefix` (2 to 5 capital letters, unique across packs, never a family of rule ids such as `CON`); its migration ids use it. It replaces the prefixes hard-coded in `core/inventory/plan.py`.
- **Consequences:**
  - One problem per group, plus `functional-packs`; each depends on `industry-packs`, so the pattern is proven on the demo packs first.
  - The synthetic estate grows by one SQL Server-shaped system per group.
  - Every new metric definition is reviewed by the owner before its problem is marked solved, as in `industry-packs`.
- **Revisit when:** A group turns out too large for one branch, or the terms of ACORD, TM Forum SID, ARTS or ISO 20022 are verified.

## D-054 `harness.columnMap` tells columns from constants (amends SPEC Appendix A)
- **Context:** `harness.columnMap` maps a reference column to a project column or a constant, and a plain value could be either, so lint could not find a misspelled column (found while solving `artifact-validation`).
- **Decision:** A plain string is always a column of the contract that declares the map. A constant is an object with the single key `const`, holding a string, number or boolean: `{const: 0.10}`.
- **Consequences:** Lint checks that every mapped column exists in the contract. V8 binds a constant as a literal of the reference column's type.
- **Revisit when:** A mapping needs an expression rather than a column or a constant.
