# SPEC: report-migration-harness

Version: 0.3.8 (D-054) · Date: 2026-12-22 · Status: approved for build
Companion files: `docs/DECISIONS.md` (D-xxx), `docs/problems/` (named problems, no numbering, D-042), `docs/OPEN_QUESTIONS.md` (Q-xxx), `docs/REFERENCES.md`, `docs/examples/` (normative examples).

Keywords MUST, SHOULD, MAY follow RFC 2119.
- If an example in `docs/examples/` conflicts with this spec, this spec wins and the example is a bug.
- If a pinned JSON Schema rejects a construct shown here, the JSON Schema wins: move the information to `customProperties` and record the change in `docs/OPEN_QUESTIONS.md`.
- Never weaken validation to make a file pass.

---

## 1. Purpose and principles

The harness lets AI agents migrate legacy reporting to modern data platforms with machine-verifiable evidence, end to end.

**Legacy starting point (D-034):** SQL Server views and stored procedures that users ran to export data to Excel, plus the Excel workbooks (pivots, formulas, Power Query, macros) where the actual reports were built.

**End to end means:**
1. Inventory and extract the export objects and their workbooks.
2. Discover source schemas.
3. Ingest the needed tables.
4. Transform them.
5. Expose governed metrics.
6. Publish reports through a neutral report spec, rendered to Excel and open-source BI tools (D-035).
7. Prove the new outputs equal the old exports and the numbers users saw in their workbooks.

The path from ingestion to the report is **tool-neutral**. Every tool is a replaceable binding (D-021).

Principles:
- **P1. Agents propose, specs decide, humans approve.** Contracts (ODCS), products (ODPS), standards, industry packs and verifiers define correctness. Agents never grade themselves.
- **P2. Neutral intent, pluggable bindings.** Agents write only neutral artifacts:
  - contracts
  - ingestion specs
  - transform specs with SQL in the canonical dialect
  - pipeline specs
  - metric definitions

  Deterministic, tested renderers turn them into tool and platform artifacts (dbt, SQLMesh, plain SQL, dlt, Lakeflow Connect, Fabric Copy job, Airflow, MetricFlow, Ossie...). No tool is mandatory. The core never imports a binding (section 4.2).
- **P3. Two-binding rule.** A layer counts as neutral only when at least two bindings pass the same conformance suite (D-023). One binding proves nothing.
- **P4. Oracles are immutable without approval.** Legacy queries, legacy contracts, snapshots, pack fixtures, parity specs and approved target contracts are protected by hashes, CODEOWNERS, CI guard and agent hooks.
- **P5. Everything is evidence.** Every verification run writes reproducible evidence (versions, hashes, bindings used, results).
- **P6. Vendor-neutral agent interface.** AGENTS.md, Agent Skills (SKILL.md), an MCP server and a CLI. Claude Code is a first-class adapter, never a requirement (D-005).
- **P7. Synthetic data only in this phase** (D-006).

### Non-goals (this phase)
- Pixel-perfect replication of Excel layouts or charts. Reports are rebuilt from a neutral report spec (section 40).
- Real or production data.
- Full extractors other than SQL Server objects and Excel workbooks (D-034). SSRS, Crystal, Oracle Reports, BO, Cognos, MicroStrategy and Access are stubs; the neutral path starts at ingestion.
- Proprietary BI tools as bindings (open-source first, D-035).
- Banking and insurance packs.
- Production deployment of native bindings (render and validate only, deploy behind a flag).

---

## 2. Glossary

| Term | Meaning |
| --- | --- |
| Export object | A SQL Server view, stored procedure or table-valued function whose result users exported (usually to Excel). Each result set is a dataset, and a dataset is the unit we migrate. |
| Workbook | An Excel file built on exported data; it may hold business logic in pivots, formulas, Power Query or VBA. |
| ETL procedure | A stored procedure that writes tables used by export objects; migrated as transforms, not as datasets. |
| Report spec | Neutral definition of a report (pages, datasets, visuals, filters) rendered by report bindings (section 40). |
| Migration | Migrating one legacy dataset to one target output port. ID `<PACK>-<NNN>`, e.g. `RET-001`. |
| System | An operational database behind legacy reports. |
| Oracle | Anything that defines expected truth: legacy query, legacy contract, snapshot, postfilter, pack fixtures, parity spec. |
| Contract kinds | `sys`, `land`, `in`, `legacy`, `mart` (section 5.1). |
| Neutral artifact | Contract, product, ingestion spec, transform spec + canonical SQL, pipeline spec, metric definition, parity spec. Written by agents and humans. |
| Binding | Implementation of one layer with one tool (e.g. `transform/dbt`, `ingestion/dlt`). Selected per platform in `harness.yaml`. |
| Renderer | The part of a binding that turns neutral artifacts into tool artifacts. Pure, deterministic, golden-tested. |
| Executor | The part of a binding that runs rendered artifacts (optional; some bindings are render-only). |
| Canonical SQL | The single SQL dialect agents write: an ANSI-based subset with a fixed function catalog (section 7). |
| Reference engine | The engine used to execute canonical SQL in tests and fixture checks. DuckDB in this phase, behind the connector interface (D-024). |
| Platform profile | Declarative capabilities and conventions of a target platform (section 8). |
| Conformance suite | Shared tests every binding of a layer must pass (section 12). |
| Sandbox | Per-migration schema/dataset where builds may happen. |
| Evidence | Harness-written verification artifacts. |
| Pack / standard | Industry knowledge bundle (section 15) / organization rule (section 14). |
| Reconciliation (L0 to L4) | Conservation checks between hops and against control figures (section 25). |
| Bridge | Named, predicate-defined explanation of a reconciliation difference (waterfall item). |
| Break | A reconciliation difference outside tolerance, tracked to resolution (25.4). |
| Control figure | Business-provided authoritative total used as an oracle (25.3). |
| Gate / sign-off | Approval checkpoint G1 to G6 and its signed record (section 27). |
| UAT package | Generated side-by-side review bundle for business acceptance (27.3). |
| Environment | `dev`, `uat`, `prod`, each with its own bindings config and promotion gate (29.1). |

---

## 3. Architecture

```mermaid
flowchart TB
  subgraph Neutral["Neutral layer: what agents and humans write"]
    ODCS[ODCS contracts]
    ODPS[ODPS products]
    ING[ingestion specs]
    TRF[transform specs + canonical SQL]
    PIP[pipeline specs]
    MET[pack metric definitions]
    MAN[migration manifests + parity]
  end
  subgraph Core["Harness core: no tool imports"]
    VAL[schemas, lint, standards, state, guard]
    SQL[canonical SQL: parse, validate, transpile]
    PLN[planner: picks bindings from profiles]
    VER[verify + parity engine]
    CON[conformance suites]
  end
  subgraph Bindings["Bindings: optional extras, at least 2 per layer"]
    BI[ingestion: dlt, sql_copy, lakeflow_connect, fabric_copy_job, openflow...]
    BT[transform: dbt, plain_sql, sqlmesh...]
    BO[orchestration: local, airflow, dagster, databricks_jobs, fabric_pipeline...]
    BS[semantic: sql_views, metricflow, ossie, cube...]
    BC[connectors: duckdb, sqlalchemy, adbc]
    BK[catalog: file, datahub, openmetadata]
  end
  subgraph Agent["Agent interface"]
    AG[AGENTS.md + Agent Skills + MCP + CLI]
  end
  Neutral --> Core
  Core --> Bindings
  Agent --> Core
  Bindings --> Platforms[(DuckDB, Databricks, Fabric, Snowflake, BigQuery, ClickHouse)]
```

Data flow for one migration (demo, default bindings):

```mermaid
flowchart LR
  OBJ[legacy view / procedure + Excel workbooks] -->|extract| BND[bundles + SQL]
  BND -->|lineage| TBL[system tables]
  SYS[(legacy system)] -->|discover| SC[sys contracts]
  TBL --> ING[ingestion specs]
  ING -->|ingestion binding| LND[(landing)]
  LND -->|transform specs: staging| STG[in contracts]
  STG -->|transform spec: mart, agent-written canonical SQL| MART[(sandbox mart)]
  BND -->|oracle query| ORC[(oracle result)]
  MART --> PAR{parity}
  ORC --> PAR
  PAR --> EV[evidence]
```

Responsibilities:

| Component | Owns | Never does |
| --- | --- | --- |
| Extractors | Legacy report files to bundles, deterministically | Call an LLM, guess semantics |
| Core | Validation, canonical SQL, planning, verification, parity, guard | Import a binding package |
| Renderers | Neutral artifacts to tool artifacts | Add behavior absent from the spec |
| Executors | Run rendered artifacts in sandboxes | Write outside sandboxes unless deploy is enabled |
| MCP server | Read context, query read-only, render, verify | Write repo files, deploy, approve |
| Agent | Write neutral artifacts, analysis, PRs | Edit oracles or rendered artifacts, deploy, approve |

---

## 4. Repository layout and neutrality enforcement

### 4.1 Layout

```
.
├── AGENTS.md  CLAUDE.md  README.md  README.vi.md  LICENSE  CHANGELOG.md  PROGRESS.md
├── harness.yaml                       # project config incl. bindings per layer and platform (5.9)
├── pyproject.toml  uv.lock            # core deps minimal; each binding is an optional extra
├── docs/  (SPEC, DECISIONS, problems/, COVERAGE, OPEN_QUESTIONS, REFERENCES, examples/, en/, vi/)
├── standards/  (standards.yaml, rules/*.yaml, sql/.sqlfluff, waivers.yaml)
├── packs/  (core, retail-ecommerce, telco, marketing)
├── platforms/
│   ├── _canonical/functions.yaml      # canonical SQL function catalog + test vectors (7.2)
│   └── <platform>/profile.yaml, typemap.yaml, functions.yaml (overrides)
├── catalog/products/{legacy,target}/  catalog/contracts/{system,landing,input,legacy,target,reference}/  catalog/conformed_dimensions.yaml
├── ingestion/<system>/<name>.ingest.yaml
├── transforms/<layer>/<domain>/<name>.transform.yaml + <name>.sql     # layer: staging | intermediate | mart
├── pipelines/<name>.pipeline.yaml
├── reconciliations/<scope>/<name>.recon.yaml   reconciliations/control_figures/<source>/<period>.yaml
├── monitors/<name>.monitor.yaml       # extra monitors; most monitors are derived from contracts (28)
├── governance/  (roles.yaml, approval_matrix.yaml, legal_holds.yaml, policies/{classification,access,retention,residency,ai_usage,change,purposes}.yaml)
├── waves/<wave>.yaml                  # groups of migrations for batch sign-off and promotion
├── reference_data/<domain>/<name>.refdata.yaml + <name>.csv   # (33)
├── deliveries/<name>.delivery.yaml    # scheduled deliveries replacing manual exports (34)
├── reports/<domain>/<name>.report.yaml   # neutral report specs (40)
├── infrastructure/<env>/<name>.resources.yaml   # platform resources as code (35)
├── ops/  (incidents/, silences.yaml)  # runbooks are generated into build/ops/
├── inventory/  (sources/sqlserver/, sources/workbooks/, usage/, inventory.yaml, plan.yaml)
├── migrations/<ID>-<slug>/  (migration.yaml, legacy/{bundle.yaml, <object>.sql, workbooks/, emulation.sql?, snapshot/}, analysis.md, signoffs/<gate>.yaml, evidence/)
├── build/                             # rendered artifacts per binding and platform (gitignored)
│   ├── ingestion/<binding>/<platform>/  transform/<binding>/<platform>/  orchestration/<binding>/  semantic/<binding>/
├── src/harness/
│   ├── core/                          # models, schemas, config, sql, lint, standards, state, guard, planner,
│   │                                  # verify, parity, inventory, conformance, evidence, masking, audit
│   ├── extractors/                    # base + sqlserver_object (full) + excel_workbook (full) + stubs + manual
│   ├── interfaces/                    # Protocols: Connector, IngestionBinding, TransformBinding,
│   │                                  # OrchestrationBinding, SemanticBinding, CatalogClient, Extractor
│   ├── bindings/
│   │   ├── connectors/{duckdb,sqlalchemy,adbc}/
│   │   ├── ingestion/{sql_copy,dlt,lakeflow_connect,fabric_copy_job,openflow,datastream,clickpipes,airbyte}/
│   │   ├── transform/{plain_sql,dbt,sqlmesh}/
│   │   ├── orchestration/{local,airflow,dagster,databricks_jobs,fabric_pipeline}/
│   │   ├── semantic/{sql_views,metricflow,ossie,cube}/
│   │   └── catalog/{file,datahub,openmetadata}/
│   ├── agent/                         # mcp_server, runner, prompts
│   └── cli.py
├── agent/skills/<skill>/SKILL.md   agent/prompts/migrate.md
├── evals/  (cases, reference, results)
├── demo/  (generate.py, docker-compose.yml, images.lock)
├── tests/  (unit, integration, golden, conformance/{ingestion,transform,orchestration,semantic,sql})
├── .claude/  .mcp.json  .github/
```

### 4.2 Neutrality enforcement (D-021)
- `harness.core` and `harness.interfaces` MUST NOT import any binding module or any tool package (`dbt`, `dlt`, `metricflow`, `sqlmesh`, `airflow`, `dagster`, platform SDKs, `duckdb`). This is enforced by an `import-linter` contract in CI.
- Core-allowed third-party packages: `pydantic`, `ruamel.yaml`, `jsonschema`, `typer`, `rich`, `sqlglot` (behind `harness.core.sql`; replaceable), `jinja2` (renderers only, passed in by bindings).
- Bindings register through Python entry points (`harness.bindings.<layer>`). The core discovers them at runtime; a missing extra yields a clear "binding not installed" error with the `uv` install command.
- Neutral artifacts MUST NOT contain tool syntax:
  - no Jinja, no `ref()`, no `{{ }}` in canonical SQL
  - no tool keys outside an explicit `binding_hints` block

  Lint rule NEU-001 enforces this.
- Rendered artifacts are never edited by hand; they are regenerated (MOD-005), and agents must not edit `build/` or exported tool projects.

---

## 5. Neutral specification formats

### 5.1 ODCS (contracts)
- `apiVersion: v3.2.0`, validated against the vendored release-pinned JSON Schema (D-001).
- `id` pattern `<kind>.<domain>.<name>`; kinds `sys`, `land`, `in`, `legacy`, `mart`, `ref`.

| Kind | Folder | Describes | Created by | Protected after |
| --- | --- | --- | --- | --- |
| `sys` | contracts/system | Operational table as-is | discovery + agent enrichment | owner approval |
| `land` | contracts/landing | Table as ingested on the platform | agent | owner approval |
| `in` | contracts/input | Curated input (staging output) marts may read | agent | owner approval |
| `legacy` | contracts/legacy | Output of one legacy dataset (oracle) | agent drafts, owner approves | state `analyzed` |
| `mart` | contracts/target | Migrated output port | agent drafts, owner approves | state `specified` |
| `ref` | contracts/reference | Reference data table (33) | steward | steward approval |

- `customProperties` with `harness.` prefix per Appendix A; `harness.kind` required.
- `servers` list physical bindings per platform/environment. In `land`, `in`, `mart` and `ref` contracts the platform MUST exist in `platforms/`. It is the server `type`, or `harness.platform` with `type: custom` when ODCS has no such type (Fabric). `sys` and `legacy` contracts name the source system type, such as `sqlserver`.
- Legacy contracts describe query results: `physicalType: query` if the schema accepts it, else `view` (Q-003). Either way `harness.legacyObject` names the object and the result set.

### 5.2 ODPS (products)
- `apiVersion: v1.1.0`, validated against the vendored release-pinned JSON Schema (D-001).
- Legacy products: `catalog/products/legacy/`, `deprecated` while migrating, then `retired`.
- Target products: `inputPorts` = `in.*` (or `land.*`) contracts marts read; `outputPorts` = `mart.*`.
- The ODPS 1.1 `context` block, when present, is returned verbatim to agents.

### 5.3 Migration manifest `migrations/<ID>/migration.yaml`
JSON Schema `src/harness/core/schemas/manifest.schema.json`; example `docs/examples/migration.yaml`.

| Field | Type | Req | Notes |
| --- | --- | --- | --- |
| `id`, `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory` | | yes | `pack` in retail-ecommerce, telco, marketing |
| `status`, `history` | | yes | section 9; history append-only with `oracle_hash` at approvals |
| `legacy.system`, `legacy.tool`, `legacy.object`, `legacy.dataset` | | yes | `tool` in sqlserver_object (full), ssrs, crystal, oracle_reports, bo, cognos, microstrategy, access, manual; `object` like `SalesDB.dbo.vw_ExportMonthlyRevenue`; `dataset` = result set index or name |
| `legacy.bundle` | path | from `extracted` | |
| `legacy.contract` | id | from `analyzed` | |
| `legacy.workbooks` | list[path] | no | workbook bundles (5.4.1) of the consuming workbooks; each bundle names its source file under `inventory/sources/workbooks/` |
| `legacy.upstream` | list | no | ETL procedures and helper objects in the lineage chain, each with its migration decision (`transform`, `ingest_output`, `drop`) |
| `legacy.oracle.mode` | enum | from `analyzed` | `live`, `emulated`, `snapshot`, `workbook_snapshot` |
| `legacy.oracle.snapshot` + `sha256` | | if snapshot | |
| `legacy.oracle.emulation` | path | no | demo only |
| `legacy.oracle.postfilter` | SQL predicate | when parity is checked against post-Excel numbers | owner-approved SQL equivalent of filters applied outside SQL (for example Excel pivot filters or report tool filters); may use `:Param` |
| `legacy.oracle.workbook_snapshot` | object | if `workbook_snapshot` is used | `{sheet, range, as_of, gating}`; `gating` is false unless the owner sets it (6.6) |
| `ingestion` | list[path] | from `ingestion_ready` | at least one; must cover all lineage tables |
| `transforms` | list[path] | from `ingestion_ready` | at least one; transform specs used (staging to mart) |
| `reconciliations` | list[id] | from `specified` | recon spec ids (25.2). Ids, not paths, because auto-generated recons live in `build/recon/` |
| `target.product`, `target.contract` | id | from `specified` | |
| `target.transform` | id | from `implemented` | mart transform spec id |
| `target.inputs` | list[id] | from `ingestion_ready` | at least one; subset of product input ports |
| `target.platforms` | list | from `specified` | at least one; platforms to verify on; reference engine always included |
| `parity` | object | from `specified` | 5.8 |
| `security.personas`, `performance` | | no | |
| `accepted_differences` | list | from `specified`, may be empty | 5.8 |
| `uat.cases` | list | from `uat` | `{name, report_params, compare_with: oracle or workbook_snapshot}`, plus an optional persona; chosen by the business (27.3) |
| `presentation` | list | from `analyzed` | at least one; `{ref, disposition, target_ref?, note?}` for every object and workbook item (39, PRS-001) |
| `reports` | list[path] | no | report specs replacing the workbooks (section 40) |
| `deliveries` | list[path] | no | delivery specs that replace `distribution` entries (34.2) |
| `distribution` | list | from `analyzed`, may be empty | how outputs reached people before (who ran the export, how files were shared), each mapped to a delivery or an approved retirement (DLV-001) |

"From `<state>`" means that the field is required in that state and every later one (D-050). It may be filled in earlier, and is then checked like any other value. A `blocked` or `retire_without_migration` migration needs what its last state on the main path needs.

### 5.4 Legacy bundle `legacy/bundle.yaml`
Extractor output, deterministic. Fields:
- `object`: `{server_hint, database, schema, name, type: view|procedure|function, definition_file, definition_sha256, created, modified}`
- `parameters[]` (procedures and functions): `{name, type, default, is_output}`
- `result_sets[]`:
  - each: `{index, name?, columns[]: {name, type, nullable}, source: described|inferred|golden}`
  - procedures may return several result sets
  - shapes come from `sp_describe_first_result_set` in live mode, from golden files in the demo
- `procedural_features`: temp tables, table variables, cursors, loops, dynamic SQL, transactions, writes (INSERT/UPDATE/DELETE/MERGE targets), multiple result sets, `RETURN` codes, error handling, linked servers
  - each feature is a flag plus locations
  - writes classify the object as `etl` unless `--treat-as-export` is approved
- `role`: `export`, `etl` or `helper` (computed from writes, usage and workbook links; overridable with approval)
- `lineage`:
  - `reads`, `writes` (tables and columns where parsable)
  - `depends_on` (views, functions, procedures via `sys.sql_expression_dependencies` live, or parsing in the demo)
  - `upstream_chain` (transitive ETL procedures that populate read tables)
- `workbooks[]`: summaries of linked workbook bundles (5.4.1)
- `distribution_hints[]`: from usage logs, SQL Agent jobs, workbook metadata
- `complexity`, `extractor`, `extracted_at`

#### 5.4.1 Workbook bundle `legacy/workbooks/<name>.workbook.yaml`
Fields:
- `file`: `{path, sha256, format: xlsx|xlsm|xlsb|xls, converted_from?}`. `.xls` (and `.xlsb` if found) are converted to `.xlsx` or `.xlsm` with LibreOffice headless in a sandbox with macros disabled; the original hash and converter version are recorded (D-040). VBA is detected in the original file, before conversion. Password-protected files are rejected with a clear message; owners remove the password before handing files over, and the harness never stores passwords.
- `data_sources[]`: data connections, Power Query queries (M text) and pasted-export sheets, each linked to an export object when it can be resolved
- `sheets[]`: used ranges, tables (ListObjects), named ranges
- `pivots[]`: `{name, sheet, cache_source, rows, columns, values: [{field, aggregation, show_as}], filters (page fields with selected items), calculated_fields, calculated_items, grand_totals}`
- `formulas[]`: formulas grouped by pattern (R1C1-normalized), with representative cells, the referenced ranges and functions used. Lookups into manually maintained sheets are flagged as hidden reference data.
- `power_query[]`: M steps with transformations flagged (filters, type changes, added columns, merges, timezone shifts)
- `vba` (D-049): `{detected, exports[]: {path, sha256}, modules[]}`
  - `detected`: whether the workbook contains a VBA project. When the harness cannot tell, the value is `true`.
  - `exports[]`: module text that a person exported from the VBA editor to `inventory/sources/workbooks/<workbook file name>.vba/`
  - `modules[]`: read from the exports only: module name, procedures, flags for data-changing operations (delete rows, remove duplicates, sort, filters), external connections
  - VBA without exports needs human review: the whole VBA project counts as one presentation item, so it needs a disposition (PRS-001) before G1.
- `charts[]`: type, title, series references
- `snapshot`: the exported data found in the workbook (sheet range), with as-of hints (file modified date, cells containing dates). Usable as a `workbook_snapshot` oracle.

Examples `docs/examples/bundle.yaml` and `docs/examples/workbook-bundle.yaml`.

### 5.5 Ingestion spec `ingestion/<system>/<name>.ingest.yaml`
Neutral intent to move one system object to one landing table. Fields:
- `id`, `system`, `source` (`connection`, `contract`, `object`), `landing` (`contract`, `naming`)
- `load`:
  - `mode`: full | incremental | cdc
  - `strategy`: append | replace | merge | scd2
  - `primary_key`, `cursor`, `deletes`, `soft_delete_column`, `columns`, `type_overrides`
- `schedule`, `schema_evolution`, `quality_on_land`, `sla`, `owner`
- `binding_hints.<binding>` (only keys the binding declares; ING-004)

Example `docs/examples/ingest.yaml`. Bindings MUST NOT invent behavior absent from the spec; unsupported fields are reported by the planner.

`schema_evolution` has one policy for each of `add_columns`, `type_change` and `drop_columns`:
- `allow`: a new column is loaded as nullable; a changed type goes on when landing can hold it; a lost column is null in new rows.
- `ignore`: a new column is left out; values are converted to the old type; a lost column is null in new rows. Each gives a warning.
- `fail`: the run stops before anything is written.

A lost column that is required, or that is a key, the cursor or the soft delete flag, always stops the run. A time that gains or loses its offset always stops the run too.

APIs, JSON and JSON lines leave out what is empty. An optional field that is missing there is null and not a lost column, and L0 still compares it.

`harness ingest run <spec> [--binding B] [--env dev]` runs a spec on the reference engine and compares source and landing (L0). `--binding` names another binding to compare; it lands in a sandbox schema of its own.

### 5.6 Transform spec `transforms/<layer>/<domain>/<name>.transform.yaml` + `<name>.sql` (D-022)
Neutral description of one relation built from others.

```yaml
id: tr.mart.retail.monthly_net_revenue
layer: mart                          # staging | intermediate | mart
description: Net revenue excl. VAT by month and region (RET-001).
output:
  contract: mart.retail.monthly_net_revenue
  name: mart_monthly_net_revenue     # relation name; platform naming rules applied by renderers
inputs:                              # alias used in SQL -> contract id or transform id
  orders: in.sales.orders
sql: monthly_net_revenue.sql         # canonical SQL; references inputs only by alias
materialization: table               # view | table | incremental
incremental:                         # only when materialization = incremental
  strategy: merge                    # merge | append | insert_overwrite
  unique_key: [report_month, region]
  cursor: {column: order_date, lookback: {value: 3, unit: day}}
grain: [report_month, region]
parameters: {}                       # named, typed, with defaults; referenced as :name in SQL
                                     # `business_timezone` is reserved: it comes from the output contract (D-047)
owner: retail-owner@example.com
binding_hints: {}                    # e.g. dbt: {tags: [finance]}, plain_sql: {}
```

Canonical SQL rules (section 7) apply to the `.sql` file:
- a single `SELECT` (CTEs allowed)
- inputs referenced as bare identifiers equal to their aliases
- no DDL or DML, no tool templating
- parameters as `:name`

Renderers rewrite aliases to physical relations through the AST, never with string replacement.

### 5.7 Pipeline spec `pipelines/<name>.pipeline.yaml`
Neutral orchestration intent:
- `id`, `description`, `nodes` (ingestion spec ids and transform spec ids; edges derived from inputs, extra edges allowed)
- `schedule` (cron + timezone)
- `retries` (count, backoff), `timeouts`, `sla`, `on_failure` (notify targets as abstract channels)
- `owner`, `binding_hints`

Example `docs/examples/pipeline.yaml`.

### 5.8 Parity spec (inside the manifest)
Fields:
- `profile`, `keys` (legacy to target column map), `measures` (column, optional `legacy_expr` in canonical SQL over oracle result columns to reproduce logic applied after export, such as an Excel ROUND column; abs/rel tolerance, reason), `attributes`, `normalize`
- `cases[]` (name, `legacy_params` for procedures, optional `legacy_filter` over oracle result columns for views, `target_filter` in canonical SQL)
- `max_key_mismatch`, `max_rows`, `fail_on_total`
- `accepted_differences[]` (case, key, measure, optional expected values, reason, approved_by, approved_on)

Rules: PAR-001 (reason for tolerance), PAR-003 (two or more cases incl. boundary). Example in `docs/examples/migration.yaml`.

### 5.9 Project config `harness.yaml`
Example `docs/examples/harness.yaml`. Keys:
- `project` (name), `standards`, `packs`
- `business` (`timezone`: IANA name, default `Asia/Ho_Chi_Minh`). Used when contracts are drafted; approved contracts keep their own value (D-047)
- `platforms` (enabled, reference engine, platforms with live credentials)
- `secrets` (`binding`: which secrets binding resolves every `*_secret_ref`, 35.2)
- `connections` (named, read-only; URLs, hosts and credentials through `*_secret_ref`, with an optional `default_url` for local demo databases)
- `legacy` (emulation)
- **`bindings`**: per layer, a default plus per-platform preference lists (first binding whose `supports()` passes wins). Layer names are those of section 10, including `report`; `ingestion` is split by source type. Secrets and extractors are chosen elsewhere (`secrets.binding`, `legacy.tool`)
- `environments` (`dev`, `uat`, `prod`: platform, connections, `schema_prefix`, `deploy` (default false), `promotion_gate`; 29.1)
- `alerting` (settings per alerting binding, such as sender and `*_secret_ref`; 28.3)
- `sandbox` pattern, `catalog`, `agent` (runner templates, limits), `shadow`, `evidence`, `audit`

`${VAR:-default}` expansion; no secrets in files.

### 5.10 Evidence `evidence/summary.json`
Records:
- versions: harness, standards, packs, contracts, platform profiles, **bindings with their tool versions**
- hashes: oracle, inputs, rendered artifacts
- steps with findings and hints
- parity per case, oracle mode, reference engine used

Example `docs/examples/evidence-summary.json`.

---

## 6. Legacy side: inventory and extraction (D-034)

### 6.1 Inventory
`harness inventory scan --source sqlserver --connection <name> [--workbooks <folder>] [--usage <csv>]`

**Object catalog.** Builds the catalog of views, procedures and functions from `sys.objects`, `sys.sql_modules`, `sys.parameters` and `sys.sql_expression_dependencies` (live, read-only), or from scripted definitions in `inventory/sources/sqlserver/` (demo).

**Usage.**
- live (SQL Server 2017 and 2019, D-040): `sys.dm_exec_procedure_stats` and `sys.dm_exec_query_stats` (since last restart), Query Store where enabled, and SQL Agent jobs and job steps from `msdb`. Required read-only permissions: `VIEW DEFINITION`, `VIEW SERVER STATE`, `VIEW DATABASE STATE` (Query Store), and `SQLAgentReaderRole` or read on `msdb` job tables. Missing permissions degrade the scan with a warning, never fail it.
- demo or offline: a usage CSV

**Workbooks.** Every workbook in the folder is scanned and linked to export objects through:
- connection and Power Query text
- sheet names matching object names
- column-set similarity between pasted data and result sets

**Classification.**
- roles: `export`, `etl`, `helper`
- per-object complexity score
- recommendations:
  - `migrate`: used, or linked to a workbook in use
  - `retire`: no executions in 180 days and no workbook modified in 180 days
  - `merge-with:<id>`: lineage and column overlap above 80 percent
  - `absorb`: an ETL procedure that becomes transforms of the exports that need it

`harness inventory plan [--create]` ranks by `usage x priority / complexity`, writes `inventory/plan.yaml`, and scaffolds one migration per export dataset. Upstream ETL procedures are attached to the migrations that need them (`legacy.upstream`). Shared ETL procedures are migrated once and referenced by all migrations that depend on them. `title`, `pack`, `owner`, `reviewers`, `priority` and `regulatory` come from `inventory/plan.yaml`, where a human completes them. `--create` skips an entry that lacks one of them and names what is missing. A scaffolded migration passes `harness lint`.

### 6.2 Extractor interface
`interfaces.Extractor`: `can_handle(path_or_ref)`, `extract(ref, out_dir) -> LegacyBundle`. Extractors are deterministic, offline (or read-only live), LLM-free and golden-tested.

### 6.3 SQL Server objects extractor (full)
- **Definitions.** Parses T-SQL definitions with `harness.core.sql` (dialect `tsql`) for views, procedures, inline and multi-statement table functions.
- **Lineage and features.** Extracts parameters, result sets, procedural features, reads and writes, dependencies, and the upstream ETL chain (5.4).
- **Procedures it cannot parse completely** (dynamic SQL, cursors) are still extracted with `parse_status: partial`. They get a `needs_human_review` flag and their text is kept verbatim.

### 6.4 Excel workbook extractor (full)
- Reads `.xlsx` and `.xlsm` with an open-source library (openpyxl or equivalent).
- Detects whether a workbook contains VBA, and never reads or executes the code inside it. Modules are listed from the text a person exported (5.4.1, D-049).
- Extracts Power Query M from the workbook's data mashup part where present.
- Produces workbook bundles (5.4.1).

Macros are never run. Formulas are not recalculated by default; the extractor records them. When cached values exist, `harness workbook recompute` can check that recomputing pivots from the snapshot data matches the cached pivot values (used for L3b, section 11.1).

### 6.5 Other extractors
- Stubs with documented approaches: SSRS (RDL parsing; datasets often call the same procedures), Crystal, Oracle Reports, BusinessObjects, Cognos, MicroStrategy, Access.
- A `manual` extractor validates hand-prepared bundles.

### 6.6 Oracle execution
Legacy SQL keeps its source dialect (`tsql`):
- `live`: executes the view (`select * from ...`) or procedure (`exec ...` with params) on the read-only legacy connection.
- `emulated` (demo): runs a transpiled definition on the reference engine. Procedures with procedural features need a reviewed `emulation.sql`, which lint requires when flags are present.
- `snapshot`: hashed files exported from the legacy system.
- `workbook_snapshot`: data found inside a user's workbook. It carries an as-of date, and because source data may have changed since, parity on it is reported separately and is not gating unless the owner marks it gating.

The legacy side never needs canonical SQL.

---

## 7. Canonical SQL (D-022)

### 7.1 Definition
Canonical SQL is the only SQL dialect agents write for transforms, metric reference SQL, parity `target_filter` and persona predicates. It is:
- **Syntax:** ANSI SQL SELECT (CTEs, joins, set operations, window functions, CASE, CAST, GROUP BY/HAVING, ORDER BY with LIMIT in final selects only).
- **Identifiers:** lowercase snake_case, unquoted; input aliases from the transform spec.
- **Types in CAST:** ODCS logical type names (`string`, `integer`, `number(p,s)`, `boolean`, `date`, `timestamp`), mapped per platform by type maps.
- **Functions:** only those in `platforms/_canonical/functions.yaml` (e.g. `coalesce`, `round`, `abs`, `date_trunc(unit, x)`, `format_year_month(x)`, `date_add(unit, n, x)`, `date_diff(unit, a, b)`, `to_local(ts, tz)`, `to_utc(ts, tz)`, `trim`, `lower`, `upper`, `concat`, `nullif`, `greatest`, `least`, `safe_divide(a, b)`), each with documented semantics (null handling, rounding mode, timezone behavior) and test vectors.
- **Fixed semantics (D-038):**
  - `round` rounds half away from zero, matching SQL Server and Excel `ROUND`; a different mode needs an explicit function (`round_half_even`).
  - Weeks start on Monday (ISO 8601); `date_trunc('week', x)` and `week_of_year` follow ISO. Legacy logic using `DATEFIRST` 7 (Sunday) is reproduced with `date_trunc_week(x, 'sunday')`, recorded in `analysis.md`.
  - Timestamps are stored in UTC on every target. A source that stores local time declares it with the ODCS option `logicalTypeOptions.defaultTimezone`; staging converts it with `to_utc(ts, '<that zone>')`.
  - Business days and report months use `to_local(ts, :business_timezone)`. The value of `:business_timezone` is `harness.businessTimezone` of the output contract, which a mart must declare when its SQL uses the parameter; renderers write it into the SQL as a literal, never hidden in a binding. `business.timezone` in `harness.yaml` (default `Asia/Ho_Chi_Minh`) only proposes the value when a contract is drafted.
- **Forbidden:** non-deterministic functions (`current_date`, `now`, `random`) unless passed as `:parameters`; vendor-specific functions; implicit casts between strings and dates; `select *` outside staging.

### 7.2 Function catalog and translation
- `platforms/_canonical/functions.yaml`: name, signature, semantics, null behavior, test vectors (inputs, expected output).
- Each platform's `functions.yaml` gives a translation when the transpiler's default output is wrong or missing.
- `harness sql check <file>` validates syntax, identifiers, input aliases and the function whitelist (NEU-002).
- `harness sql render <file> --platform p` prints the platform SQL.

### 7.3 Conformance (tests/conformance/sql)
Every canonical function's vectors run on the reference engine. For other platforms they are transpiled and compared against golden SQL (compile-level), and executed when credentials exist. A function may be used only if its vectors pass on every platform listed in `platforms.enabled`, or has an explicit `unsupported_on` entry that makes NEU-002 fail for those platforms.

---

## 8. Platforms

`platforms/<name>/profile.yaml` (example `docs/examples/platform-profile.databricks.yaml`):
- `name`, `version`, `status` (`full`, `render_only`, `planned`), `sql_dialect` (transpiler target)
- `naming` (case, max length, levels, reserved words), `sandbox` (isolation, pattern, cleanup)
- `bindings` capabilities per layer:
  - ingestion: per source system type, native binding, modes, deletes, maturity, artifact, deploy method, limits
  - transform: which transform bindings are supported, incremental strategies
  - orchestration: which bindings are supported
  - semantic: which bindings are supported
- `physical`: what `harness.physical` and `physical` (31) can ask for: table and file formats, compressions, partition transforms, limits on partition and cluster columns, whether both can be combined, sort order (D-052)
- `query` (connector binding, bytes-scanned availability), `security` (row access and masking mechanisms)

Every `unknown` or `preview` value links to an open question.

`typemap.yaml` maps ODCS logical types to physical types (render) and accepted alternates (conformance). `functions.yaml` overrides canonical function translations.

Platforms in scope (D-020): `duckdb` (reference, full), `databricks`, `fabric` (render_only, first native candidates), `snowflake`, `bigquery`, `clickhouse` (render_only).

---

## 9. Migration lifecycle

| # | State | Entry criteria (checked by `harness state set`) | Sign-off gate (section 27) | Protected from here |
| --- | --- | --- | --- | --- |
| 1 | `inventoried` | folder scaffolded | | |
| 2 | `extracted` | bundle valid, lineage computed | | `legacy/bundle.yaml`, `legacy/*.sql` |
| 3 | `analyzed` | `analysis.md` complete; `legacy.*` contract and `postfilter` drafted; `oracle_hash` recorded | **G1 Analysis** | legacy contract, postfilter, emulation, snapshot |
| 4 | `ingestion_ready` | lineage covered by ingestion specs; `sys`, `land`, staging transforms, `in` contracts drafted; ingestion conformance and L0/L1 reconciliation pass on the reference engine with two bindings | part of **G2 Spec** | ingestion specs, sys/land/in contracts, staging transforms |
| 5 | `specified` | `mart.*` contract, parity spec, recon specs, metricRefs drafted | **G2 Spec** | target contract, parity block, recon specs, control figures |
| 6 | `implemented` | mart transform spec + canonical SQL exist; verify ran | | |
| 7 | `verified` | verify (V1 to V14) green on the reference engine with both transform bindings and in `dev` where credentials exist; evidence committed | **G3 Build** | |
| 8 | `uat` | artifacts promoted to `uat` (hash-identical); UAT package generated | | |
| 9 | `approved` | UAT cases reviewed by business | **G4 UAT** | |
| 10 | `shadow` | promoted to `prod`; monitors and access policies active; runbook generated; N shadow cycles of parity + recon green | **G5 Go-live** (to enter `cut_over`) | |
| 11 | `cut_over` | ODPS ports flipped (`harness cutover`); consumer notice sent | | |
| 12 | `retired` | decommission checklist complete | **G6 Decommission** | |

Extra states: `blocked` (with reason) and `retire_without_migration` (needs G6-lite sign-off by the data owner).

Transitions:
- Only `harness state set <ID> <to>` changes state.
- A state can be entered only when the manifest has every field that 5.3 requires from it.
- A transition guarded by a gate requires a valid sign-off record (section 27).
- Agents can never perform gated transitions.
- Moving back to an earlier state needs a reason and is never done by an agent.

**`oracle_hash`** (D-046) is `sha256:` over a sorted list of the protected parts and their own hashes. It is recorded in `history` when the migration enters `analyzed` and `specified`.
- From `analyzed`: every file in `migrations/<ID>/legacy/`, the legacy contract, and the manifest block `legacy`.
- From `specified`, also: the target contract, the manifest blocks `parity`, `accepted_differences` and `reconciliations`, and the hand-written recon specs and control figures they use.
- Text files are hashed with LF line endings, other files as bytes, manifest blocks as JSON with sorted keys.
- V2 compares the last recorded hash with the current one. An approved change is recorded by moving back to an earlier state and entering `analyzed` or `specified` again.

---

## 10. Bindings by layer

All bindings implement the layer Protocol in `harness.interfaces`:

```python
class Binding(Protocol):
    name: str; layer: str; version: str
    def supports(self, artifact, profile) -> SupportReport: ...   # per-field capability check
    def render(self, artifact, profile, out: Path) -> RenderResult: ...  # pure, deterministic
    def validate(self, out: Path) -> list[Finding]: ...            # offline structural checks
    def execute(self, out: Path, ctx: ExecContext) -> ExecResult: ...   # optional; sandbox only
    def deploy(self, out: Path, env: str) -> DeployResult: ...     # optional; behind deploy flag
```

| Layer | Bindings: full (executed in conformance) | Bindings: render_only | Stubs |
| --- | --- | --- | --- |
| Connectors | duckdb, sqlalchemy | adbc | |
| Ingestion (database) | `sql_copy` (built-in, connector-based full/incremental/merge/soft delete), `dlt` | `lakeflow_connect`, `fabric_copy_job` | `openflow`, `datastream`, `clickpipes`, `airbyte` |
| Ingestion (file) | `file_copy` (built-in), `dlt` filesystem | platform auto-loaders | |
| Ingestion (api) | `http_copy` (built-in), `dlt` rest_api | | |
| Ingestion (stream) | | | `kafka`, `event_hubs`, `kinesis`, `pubsub` |
| Transform | `plain_sql` (ordered DDL/DML scripts per platform: create view/table as, MERGE for incremental, run manifest), `dbt` (generated project: models, sources from contracts, model contracts, tests) | | `sqlmesh` |
| Orchestration | `local` (harness executes the DAG in order) | `airflow` (DAG file), `databricks_jobs`, `fabric_pipeline` | `dagster` |
| Semantic | `sql_views` (harness compiles simple, ratio and derived metrics to canonical SQL views), `metricflow` (semantic models + metrics, queried for fixtures) | `ossie` (export, pinned 0.1.1, experimental) | `cube` |
| Catalog | `file` | `datahub` | `openmetadata` |
| Monitoring / data quality | `builtin` (harness runs checks via connectors), `soda` (SodaCL rendered from contracts and monitors, executed with Soda Core) | `platform_native` (Databricks, Fabric) | `great_expectations` |
| Alerting | `email` (SMTP), `slack` (incoming webhook), `webhook` (generic JSON) | | `teams`, `pagerduty` |
| Lineage | `openlineage_file` (OpenLineage events to files) | `openlineage_http` | |
| Access policy | `sql_grants` on the reference engine (emulated) | `databricks_uc`, `fabric`, `snowflake`, `bigquery`, `clickhouse` (grants, row filters, column masks) | |
| Sign-off / approvals | `git` (sign-off files + PR approvals through the forge API, GitHub first) | | `jira`, `servicenow` |
| Break and incident store | `file` | | `jira`, `servicenow` |
| Delivery | `local_file`, `email` | `object_storage`, `sftp`, platform schedulers | `delta_sharing`, `snowflake_share`, `analytics_hub`, `rest_api`, `reverse_etl` |
| Infrastructure | `local` | `terraform` | platform API bindings |
| Secrets | `env` | | `vault`, `azure_key_vault`, `aws_secrets_manager`, `gcp_secret_manager` |
| Privacy | built-in scanner and planner | | erasure executors |
| Docs site | built-in generator | | |
| Legacy extractors | `sqlserver_object`, `excel_workbook` | | `ssrs`, `crystal`, `oracle_reports`, `bo`, `cognos`, `microstrategy`, `access`; `manual` (full) |
| Report | `excel`, `evidence` (rendered; built when Node is present) | `lightdash` | `superset`, `metabase` |
| MDM | | | reserved layer `mdm` |

Rules:
- Two-binding rule (D-023): ingestion, transform, semantic, connectors, monitoring, alerting and report must each have two bindings passing their conformance suite (for report: `excel` executed plus `evidence` rendered and built). Exceptions:
  - orchestration (`local` executes; rendered bindings pass a structural equivalence suite: same nodes, edges, schedule, retries)
  - lineage, access policy, sign-off and break store: one full binding plus a documented interface in this phase
- **Planner.** `harness plan <artifact> --platform p` resolves the binding from `harness.yaml` preferences and profile capabilities, checks every field, and prints requested, supported, chosen binding and fallback. An unsupported required field with no fallback fails.
- **Artifact formats for native bindings** (Lakeflow Connect bundles, Fabric Copy job definitions, Airflow, MetricFlow YAML, Ossie) come from current official docs at implementation time, cited with retrieval dates in `docs/REFERENCES.md` (Q-006, Q-015).
- Rendered output goes to `build/<layer>/<binding>/<platform>/`. `harness export --layer transform --binding dbt --out <dir>` produces a standalone tool project for teams that want to own it; exported projects are outputs, not sources.

---

## 11. Verification pipeline (`harness verify <ID> [--platform p] [--binding transform=dbt]`)

Steps V1 to V5 fail fast; V6 to V14 always run to give complete feedback. By default, verify runs the transform layer with **each full transform binding** on the reference engine and compares their outputs (V5b).

| Step | Name | Checks |
| --- | --- | --- |
| V1 | standards | standards engine, incl. NEU rules |
| V2 | integrity | JSON Schemas; references; ports; kinds; state preconditions; `oracle_hash` unchanged; postfilter present when needed |
| V3 | canonical SQL | `harness sql check` on all transforms of the migration; function whitelist; aliases equal inputs |
| V4 | ingestion coverage | lineage covered; ingestion conformance on the reference engine with both full ingestion bindings |
| V5 | render + build | render with the selected transform binding; build all transforms of the migration into the sandbox |
| V5b | binding equivalence | both full transform bindings produce identical relations (row-level hash) on the reference engine |
| V6 | schema conformance | relations vs `in.*` and `mart.*` contracts via typemaps (binding-independent, through the connector) |
| V7 | quality | ODCS quality rules (SQL rules use `${table}`) and pack checks |
| V8 | metric conformance | for each `harness.metricRef`: execute the mart canonical SQL on the reference engine with pack fixtures bound to input aliases through `harness.columnMap`; compare to expected; also run the metric through both full semantic bindings |
| V9 | parity | 11.1 per case |
| V10 | security | personas: oracle with persona params + postfilter vs target with canonical predicate |
| V11 | performance | runtime/bytes vs budget where available |
| V12 | docs | analysis sections, descriptions present |
| V13 | reconciliation | L0 to L2 and L4 recon specs of the migration (section 25); open breaks above tolerance fail; bridge must explain the gap within tolerance |
| V14 | report parity | report specs of the migration: report conformance on the reference engine with both report bindings; L3b against replaced workbooks (40.2) |

Exit codes: `0` pass, `1` check failed, `2` config/usage, `3` infrastructure. Every finding has `rule`, `severity`, `message`, `hint`, `location`.

### 11.1 Parity engine
1. **Oracle.** Bind params into the legacy SQL; wrap it with the postfilter; execute per oracle mode.
2. **Target.** `select <mapped columns> from <sandbox relation> where <target_filter>`, rendered from canonical SQL.
3. **Collect.** Load both results into the reference engine in memory, bounded by `max_rows` (aggregate/bucket-hash mode is a stretch goal).
4. **Normalize and grain.** Normalize, rename to target names; duplicate keys fail as a grain violation.
5. **Compare.** Full outer join on keys:
   - classify keys as matched, measure mismatch, missing in target, missing in legacy
   - tolerance: `abs(a-b) <= abs_tol` or `abs(a-b) <= rel_tol * max(abs(a), abs(b))`
   - attributes compared exactly
6. **Accepted differences.** Apply them; an acceptance with non-matching expected values is a failure.
7. **Totals.** Per measure; fail only with `fail_on_total`.
8. **Output.** `parity.md` (masked), `diffs/*.csv`, hints by Appendix D category.

---

## 12. Conformance suites (the proof of neutrality)

| Suite | Applies to | Checks |
| --- | --- | --- |
| `conformance/sql` | canonical functions on each platform | vectors executed on the reference engine; compile golden elsewhere |
| `conformance/ingestion` | ingestion bindings | landing matches `land.*`; full load counts; incremental picks exactly changed rows; merge keeps PK unique; soft deletes flagged; schema evolution policy honoured |
| `conformance/transform` | transform bindings | each demo transform: identical output across bindings (row hash); contracts satisfied; incremental run after source change equals full rebuild |
| `conformance/orchestration` | orchestration bindings | same nodes, edges, schedule, retries; `local` executes the demo pipeline end to end |
| `conformance/semantic` | semantic bindings | every pack metric gives fixture-expected results through each full binding; export bindings list unsupported constructs explicitly |
| `conformance/connectors` | connectors | type round-trips, read-only enforcement, row limits |
| `conformance/recon` | recon engine | scripted gaps produce expected breaks; bridges explain injected differences exactly |
| `conformance/monitoring` | monitoring bindings | identical pass/fail for fresh, stale, drifted, anomalous and failing-quality scenarios |
| `conformance/alerting` | alerting bindings | delivery to test doubles, payload schema, dedupe, throttling, silences |
| `conformance/policy` | access policy bindings | persona queries on the reference engine see exactly the allowed rows and masked columns; rendered grants match golden files |

A binding is promoted from `render_only` to `full` only by passing its suite (against a real sandbox when it targets a cloud platform), with evidence committed.

---

## 13. Source discovery
`harness discover <connection> [--schema s] [--tables ...] [--from-lineage ID]` introspects through the connector (ANSI `information_schema` first, driver inspector as fallback) and writes draft `sys.*` contracts (columns, types to logical types, nullability, keys, row estimate, empty descriptions, `classification: unclassified`). Agents enrich descriptions and classification only; owners approve.

---

## 14. Standards (organization rules as code)

Files: `standards/standards.yaml`, `standards/rules/*.yaml`, plugins with `@rule("ID")`, `standards/waivers.yaml` (expiry enforced).

Each rule: `id`, `title`, `severity`, `applies_to`, `params`, `message`, `fix_hint`, `rationale`, `layer` (org, pack:<name>, core).

Precedence: approved manifest override > org standards > industry pack > core pack > ODCS/ODPS defaults. Findings report their layer.

Initial rules:

| ID | Severity | Rule |
| --- | --- | --- |
| CON-001..012 | error/warning | ODCS valid; purpose; one owner; descriptions; classification; measures with semanticType + EN/VI synonyms; rowCount + PK quality; latency SLA; `harness.kind`; `migratedFrom`; id pattern; breaking change needs major bump |
| PRD-001..004 | error/warning | ODPS valid; ports resolve; input ports cover `target.inputs`; legacy products deprecated or retired |
| ING-001..004 | error/warning | ingestion spec valid; incremental needs cursor; merge needs key; landing columns equal source columns; binding_hints only declared keys |
| TRF-001 | error | transform spec valid; output contract exists; inputs are contracts or transforms |
| TRF-002 | error | marts read only `in.*` inputs listed in `target.inputs` |
| TRF-003 | error | layer folder matches `layer`; relation name prefix by layer (`stg_`, `int_`, `mart_`) |
| TRF-004 | error | `grain` declared; equals the output contract primary key |
| TRF-005 | error | incremental transforms declare unique_key and cursor |
| NEU-001 | error | no tool syntax in neutral artifacts (Jinja, `ref(`, `source(`, `{{`, tool-specific keys outside `binding_hints`) |
| NEU-002 | error | canonical SQL uses only whitelisted functions and alias inputs |
| NEU-003 | error | core imports no binding or tool package (import-linter) |
| NEU-004 | error | each layer has at least two full bindings registered and passing conformance (CI) |
| NAM-001..004 | error/warning | snake_case; suffix conventions; banned abbreviations |
| MOD-004 | error | no non-deterministic functions in marts except via parameters |
| MOD-005 | error | rendered and generated files unchanged by hand |
| SQL-001 | error | formatting of canonical SQL (sqlfluff `ansi` with `standards/sql/.sqlfluff`) |
| PAR-001..004 | error/warning | tolerance reasons; regulatory zero tolerance; two cases incl. boundary; accepted differences cap |
| SEC-001..002 | error | masking in MCP; no secrets |
| DOC-001..002 | error | analysis sections; EN/VI doc mirrors |
| PCK-001..003 | error | pack valid; at least 3 fixtures per metric incl. edge case; formula change needs major bump |
| REC-001 | error | every ingestion spec, staging transform and metricRef mart has its auto recon (or an approved override) |
| REC-002 | error | tolerance > 0 in recon specs needs reason; bridge predicates are canonical SQL |
| REC-003 | error | control figures are signed and hashed |
| GOV-001 | error | every output port has an access policy; every restricted column has a masking rule |
| GOV-002 | error | every contract has a retention class |
| GOV-003 | warning, error after 30 days | policies past their review date |
| GOV-004 | error | CODEOWNERS equals the file generated from `roles.yaml` |
| SGN-001 | error | sign-off records valid: roles per matrix, forge-verified principals, separation of duties, evidence hashes current |
| SGN-002 | error | profile `enterprise`: every gate has approvals from at least two distinct humans, none of them the author (also when one person holds several roles) |
| SGN-003 | error | a `break_glass` sign-off has a post-hoc review by the normal roles within 2 business days |
| SGN-004 | error | profile `solo` is used only when every connection and environment is synthetic (demo) |
| TRF-006 | error | marts use registered conformed dimensions instead of re-deriving them |
| TRF-007 | error | incremental facts declare lookback and an unknown-member key for late-arriving dimensions |
| PHY-001 | warning | `physical` items unsupported on a target platform are marked optional |
| RDM-001 | error | reference data: unique key, non-overlapping effective ranges, steward approval on change |
| DLV-001 | error | every `distribution` entry has a delivery or an approved retirement decision (G5) |
| DLV-002 | error | delivery recipients are governance groups, never raw addresses |
| PRV-001 | error | every column tagged `harness.personalData` has a purpose from `purposes.yaml` and a masking rule |
| PRS-001 | error | every presentation item in the object and workbook bundles has a disposition |
| LGC-001 | error | objects with procedural features have a reviewed `emulation.sql` (demo) or run in `live` mode |
| LGC-002 | error | every upstream ETL procedure in `legacy.upstream` has a migration decision |
| LGC-003 | error | business logic found in workbooks (`mart`, `refdata` dispositions) has a negative test |
| RPT-001 | error | report specs reference only output ports or pack/project metrics, never landing or staging relations |
| RPT-002 | error | every replaced workbook is listed in `replaces` of at least one report spec, or retired with approval |
| SEC-003 | error | secrets never appear in evidence, logs, audit or MCP output (tested) |

---

## 15. Industry packs

### 15.1 Layout
`pack.yaml`, READMEs (EN/VI), `glossary/terms.yaml`, `metrics/<id>.yaml`, `metrics/fixtures/<id>/<case>.yaml`, `reference-contracts/<entity>.odcs.yaml`, `checks/`, `parity-profiles/`, `source-systems/`, `skills/`, `evals/`, `seeds/`, plus optional `binding_templates/<binding>/` (e.g. MetricFlow templates). Packs are pinned in `harness.yaml` and locked in `packs.lock`. A pack with migrations (non-empty `provides.evals`) declares `id_prefix` in `pack.yaml`: 2 to 5 capital letters, unique across packs, used in the ids of its migrations (D-053).

### 15.2 Metrics (D-004)
- **Canonical definition (tool-neutral):** `metrics/<id>.yaml` with:
  - `id`, `version`, `type` (`simple`, `ratio`, `derived`, `cumulative`)
  - names and descriptions EN/VI
  - `measure` (aggregation + canonical SQL expression over a reference entity), `filters` (canonical SQL)
  - `numerator`/`denominator` or `expression` for ratio/derived, `grain`, `unit`, `edge_cases`
  - `fixtures`, synonyms EN/VI, `owner_sme`, `parameters`
- `reference_sql` is generated from the definition by the `sql_views` binding, not hand-written.
- Bindings: `sql_views` and `metricflow` (full), `ossie` export (render_only), `cube` (stub). Binding templates live in packs or in bindings, never in the canonical definition.

### 15.3 Fixtures
`{description, inputs: {<reference_entity>: rows}, expected: rows, tolerance}`. At least three per metric (normal, boundary, edge case). SMEs own them; agents may draft in pack PRs only.

### 15.4 Packs in scope
All packs reach `stable` (D-053). `core` holds what every pack shares. The demo packs `retail-ecommerce`, `telco` and `marketing` carry the 8 demo migrations of 15.5, with the contents below. Functional and industry packs follow 15.4.1. Contents of the demo packs, carried forward unchanged:
- **retail-ecommerce:**
  - metrics: gross_merchandise_value, net_revenue, orders_count, average_order_value, units_sold, return_rate, refund_amount, sell_through_rate, inventory_turnover, stock_cover_days, conversion_rate, basket_size
  - reference entities: orders, order_lines, products, stores, customers, returns, inventory_snapshots, web_sessions
- **telco:**
  - metrics: active_subscribers, net_adds, churn_rate, arpu, mou, data_usage_per_subscriber, recharge_amount, recharge_count, prepaid_postpaid_mix
  - reference entities: subscribers, subscriber_status_history, plans, recharges, usage_daily
- **marketing:**
  - metrics: ad_spend, impressions, clicks, ctr, cpc, cpm, conversions, cpa, roas, cac, attributed_revenue (last touch with lookback)
  - reference entities: campaigns, ad_spend_daily, touchpoints, conversions, fx_rates
- **Every industry and functional pack, demo packs included,** has:
  - 30+ glossary terms EN/VI
  - at least 10 metrics, each with fixtures (15.3); the demo packs have the metrics listed above
  - reference entities for every metric input
  - checks, parity profiles and source-system notes
  - evals matching its demo migrations (15.5)
- **core:** generic glossary, currency/timezone/non-negative/date-continuity checks, parity profiles `default`, `financial_amounts`, `counts`.
- **Multi-currency and multi-timezone (D-038):**
  - Every monetary measure in a pack carries a currency column or a declared constant currency.
  - Every event timestamp is UTC. The business timezone is declared per mart contract (`harness.businessTimezone`), proposed from `business.timezone` in `harness.yaml`; a telco operator per country uses one mart per country or converts with a timezone column. Packs never set it: metrics take local dates.
  - Metrics that sum money across currencies must convert through the `fx_rates` reference entity with a declared rate rule (rate date, rate type); mixing currencies without conversion fails PCK rules.
  - Defaults: reporting currency VND, business timezone `Asia/Ho_Chi_Minh`, MSISDN pattern for Vietnam; all are project parameters.

#### 15.4.1 Functional and industry packs (D-053)
Group names come from the section titles of UN ISIC Rev. 5 (which supersedes Rev. 4; the titles used here are the same in both) and NAICS 2022; a pack that straddles sections sits where most of its reports belong. Functions found in every industry have no section. Content is written by the project; the sources rule of D-053 applies.

| Group | Packs (`id_prefix`) | Areas |
| --- | --- | --- |
| cross-industry functions | `finance` (FIN), `hr` (HRM), `supply-chain` (SCM), `sales-service` (SLS) | general ledger, payables and receivables, budget; headcount, payroll, attrition; procurement, inventory, fulfilment; pipeline, orders, service cases and SLAs |
| financial and insurance | `banking` (BNK), `insurance` (INS), `capital-markets` (CAP) | deposits, loans, cards, payments; property and casualty, life, policies and claims; funds, portfolios, trades |
| human health | `healthcare-provider` (HCP), `health-payer` (HPY), `life-sciences` (LSC) | encounters, admissions, capacity (FHIR); members, claims, premiums; trials, sites, adverse events (OMOP, CDISC) |
| mining and utilities | `utilities` (UTL), `oil-gas` (OAG), `mining` (MIN) | meters, consumption, outages, billing for power, water and gas; production, reserves; extraction, haulage, grades |
| transportation and accommodation | `transport-logistics` (TRL), `hospitality` (HOS) | shipments, freight, fleets, ports, flights; bookings, occupancy, rates, restaurants |
| agriculture, manufacturing and construction | `manufacturing` (MFG), `automotive` (AUT), `construction` (CST), `agriculture` (AGR) | production orders, yield, OEE, quality; vehicles, dealers, warranty; projects, cost to complete; farms, harvests, inputs |
| education, public administration and real estate | `education` (EDU), `public-sector` (PUB), `nonprofit` (NPO), `real-estate` (REA) | students, enrolment, results; cases, permits, budgets; donors, grants, programs; properties, leases, occupancy |
| consumer goods, information and arts | `consumer-goods` (CPG), `media-entertainment` (MED) | sell-in, sell-out, distribution; subscriptions, content, audiences, events |

The demo packs keep `RET`, `TEL` and `MKT`. A prefix is never a family of rule ids (such as `CON`), so a migration id cannot read as a rule.

### 15.5 Demo migration catalog (D-012 as amended by D-034)

All objects and workbooks are synthetic. Business logic is deliberately split between SQL and Excel, as in real estates.

| ID | Pack | Export object | Workbook | Hidden quirks (minimum; location in brackets) | Oracle |
| --- | --- | --- | --- | --- | --- |
| RET-001 | retail-ecommerce | view `dbo.vw_ExportMonthlyRevenue` | `Doanh thu theo thang.xlsx`: pivot by region | VAT `/1.1` [SQL]; pending included, cancelled and soft-deleted excluded [SQL]; rounding after sum [Excel formula]; region trimmed [SQL] | emulated + workbook_snapshot |
| RET-002 | retail-ecommerce | proc `dbo.usp_ExportTopProducts @FromDate, @ToDate, @TopN` (temp table) | `Top san pham.xlsx` | returns netted in return-date month [SQL]; gift category excluded [Excel pivot filter]; ties by product code [SQL] | emulated (emulation.sql) |
| RET-003 | retail-ecommerce | proc `dbo.usp_ExportInventoryTurnover @Quarter` | `Vong quay ton kho.xlsm` | average inventory from quarter start/end snapshots [SQL]; closed stores excluded [Excel VBA deletes rows] | snapshot |
| TEL-001 | telco | view `dbo.vw_ExportArpu` | `ARPU.xlsx` | revenue shown in thousand VND [Excel formula]; test SIM prefixes excluded [Excel pivot filter + manual list sheet]; denominator = average daily actives [SQL] | emulated |
| TEL-002 | telco | proc `dbo.usp_ExportChurn @MonthEnd`, upstream ETL proc `dbo.usp_LoadSubscriberDaily` writes `dbo.SubscriberDaily` | `Churn.xlsx` | churn = no recharge 90 days at month end [SQL]; denominator = active at month start [SQL]; port-outs are churn [ETL proc] | emulated (emulation.sql) |
| TEL-003 | telco | view `dbo.vw_ExportRechargeDaily` | `Nap tien theo kenh.xlsx` (Power Query) | source timestamps UTC, business day UTC+7 [Power Query adds 7 hours]; unmapped channels to OTHER [SQL] | emulated |
| MKT-001 | marketing | proc `dbo.usp_ExportCampaignSpendRevenue @Month` | `ROAS.xls` (legacy format, converted, D-040) | USD spend converted with first-day-of-month FX [Excel VLOOKUP into a manually maintained FX sheet]; last touch 7 days [SQL]; paused campaigns included [SQL] | emulated |
| MKT-002 | marketing | view `dbo.vw_ExportTouchpointConversions` | `Chuyen doi theo kenh.xlsm` | direct only if sole touch [SQL]; 30-day lookback [SQL]; duplicates removed by order_id [Excel VBA RemoveDuplicates] | emulated |

Rules:
- Each quirk has a negative test failing a specific step with a specific hint (wrong transforms in `tests/golden/wrong_transforms/`).
- Quirks located in Excel must be detected by the workbook extractor and appear in `analysis.md` with their cell or query location.
- Hidden reference data found in workbooks (FX sheet, test SIM list) must become reference data specs (section 33).
- Each group of 15.4.1 adds at least two demo migrations, one for each of two of its packs, with ids from their `id_prefix`. Each has an export object, a workbook and quirks split between SQL and Excel, like the 8 above, and is listed in its problem with its quirks and oracle mode (D-053). The global acceptance criteria (24) cover the 8 migrations above; each group's problem accepts its own.

### 15.6 Synthetic data (`demo/generate.py`)
Deterministic, scalable, under 30 seconds at scale 1 for the 8 demo migrations, plus at most 10 seconds for each group of 15.4.1. Generates:
- three SQL Server-shaped systems on the reference engine, plus one for each group of 15.4.1, plus scripted T-SQL definitions of views, export procedures and ETL procedures
- object usage CSV and SQL Agent-like job list; some objects never used (retire candidates)
- the 8 workbooks with pivots, formulas, a Power Query query, manual reference sheets and pasted export snapshots; RET-003 and MKT-002 contain VBA, with their modules also exported as text (never executed)
- the RET-003 snapshot
- golden expected oracle outputs

Obviously fake identities only.

---

## 16. Agent interface (vendor-neutral)

### 16.1 AGENTS.md
Canonical rules, two parts:
- **Building the harness.**
- **Running a migration.** Protection matrix, definition of done per state, Appendix D playbook. Agents write only neutral artifacts and never edit `build/` or exported projects. Stop after two failed verifies with the same symptom.

### 16.2 Agent Skills (`agent/skills/<name>/SKILL.md`)
Agent Skills format (YAML frontmatter `name`, `description` + markdown):

| Skill | Output |
| --- | --- |
| `migration-orient` | next-step plan |
| `analyze-legacy-export` | `analysis.md`: SQL logic, upstream ETL chain, workbook logic (pivots, formulas, Power Query, VBA) with locations |
| `classify-presentation` | manifest `presentation` dispositions; refdata candidates from workbooks |
| `draft-legacy-contract` | `legacy.*` + `postfilter` draft |
| `discover-and-enrich-sources` | `sys.*` contracts |
| `author-ingestion-spec` | ingestion specs + `land.*` |
| `author-staging-transforms` | staging transform specs + canonical SQL + `in.*` |
| `draft-target-contract-and-parity` | `mart.*` + parity draft + metricRefs |
| `author-mart-transform` | mart transform spec + canonical SQL |
| `diagnose-parity-failure` | hypothesis log + fix |
| `author-report-spec` | report specs replacing workbooks |
| `prepare-migration-pr` | PR body |

### 16.3 MCP server (`harness mcp serve`)
Read-only plus render and verify; all calls audited; masking applied. Tools:
- context: `list_migrations`, `get_migration_context`, `get_contract`, `get_product`
- knowledge: `search_glossary`, `get_metric`, `get_reference_contract`, `get_standards`, `get_platform_profile`, `list_bindings`
- data: `discover_schema`, `query_legacy`, `query_target`, `profile_table`, `lineage`
- canonical SQL: `check_sql` (canonical validation), `render_sql` (canonical to platform, for inspection)
- planning and rendering: `plan` (binding planner for any neutral artifact), `render` (into `build/`)
- checks: `check_standards`, `verify`
- workflow: `request_state_change`

No repo-writing tools, no deploy tools.

### 16.4 Guardrail layers
CODEOWNERS; `harness guard` in CI (label `oracle-change-approved`); `oracle_hash` checked in V2; agent hooks (Claude Code `protect-paths.sh` delegating to `harness guard --hook` when available); read-only connections.

`harness guard --hook --path <rel>` protocol, usable by any agent vendor's hook system:
- allow: exit `0` and print `guard-hook-ok` on stdout
- block: exit `2` and print `guard-hook-block` plus the reason on stderr
- any other result means unavailable, and the caller falls back to its static rules

The policy is state-aware: it uses the migration state, the approval status of the file, and the mode (`HARNESS_MODE=build` allows demo oracle edits).

**Mode resolution (D-043).** `HARNESS_MODE` and `HARNESS_ALLOW_SPEC_EDIT` are read from the process environment first, then from the `env` block of `.claude/settings.local.json` (git-ignored, per worktree). This works the same in a terminal CLI and in IDE extensions that cannot prefix a launch command. Only the human changes modes, with `.claude/mode.sh build|runtime|spec-on|spec-off|show`.

The agent cannot change its own guardrails:
- `protect-paths.sh` blocks edits to `.claude/settings*.json`, `.claude/hooks/` and `.claude/mode.sh`.
- `guard-bash.sh` blocks shell commands that touch them, set mode variables, or redirect into `docs/SPEC.md` or `docs/DECISIONS.md`.
- `permissions.deny` repeats these rules.

The Bash guard is defense in depth, not a sandbox; `harness guard` in CI remains the enforcement.

### 16.5 Adapters
- **Claude Code (first-class, D-026):** `CLAUDE.md` imports `@AGENTS.md`; `.claude/skills` exposes `agent/skills`; `.claude/settings.json` hooks; `.mcp.json`.
- **Others:** documented in `docs/en/agent-guide.md` (AGENTS.md + skills + MCP).

### 16.6 Headless runner
`harness agent run <ID> --runner <name>`:
- worktree per migration, excluding `evals/reference`
- verify-feedback loop with budgets
- run logs under `.harness/runs/`

`agent batch` for parallel runs. Runner command templates live in `harness.yaml`; flags are verified per vendor (Q-009). The Claude Code template must not skip hooks or project skills.

---

## 17. Evals
- Case: `{id, migration, start_state, goal_state, reference, timeouts}`.
- Runner: temp worktree without references, reset state, run the agent, then:
  - run verify
  - compare the agent's mart with the reference mart, using both transform bindings
- Metrics: pass@1, pass@k, iterations, wall time, tokens/cost when reported, standards findings, guard violations (must be 0).
- Output: results JSON + `report.md`. CI is manual or nightly.

---

## 18. Catalog, status, observability
- `CatalogClient`: `file` (full), `datahub` (render_only: ODCS ingestion recipes via its `odcs` source, products via SDK, results as assertions), `openmetadata` (stub). Git is the source of truth.
- `harness status` (md/html/json): states, verify results per platform and binding, parity, coverage, waivers.
- JSON logs, run IDs, MCP audit JSONL.

---

## 19. CI/CD (GitHub Actions)

| Workflow | Jobs |
| --- | --- |
| `ci.yml` | ruff, mypy, pytest (unit, integration, golden), import-linter (NEU-003) |
| `conformance.yml` | all conformance suites on the reference engine; render/compile matrix for every platform with dummy credentials; NEU-004 two-binding check |
| `standards.yml` | standards check, waiver expiry, SARIF |
| `contracts.yml` | schema validation, breaking-change check |
| `migration-pr.yml` | guard, verify affected migrations on the reference engine with both transform bindings, comment `parity.md` |
| `packs.yml` | pack validation, fixtures through both semantic bindings, PCK-003 |
| `docs.yml` | EN/VI mirror, links |
| `governance.yml` | GOV and SGN rules, CODEOWNERS regeneration diff, forge identity check on sign-off PRs, policy review dates |
| `ops-scheduled.yml` | scheduled in `dev` (and later `prod` via platform schedulers): recon, monitors, shadow parity, break aging, SLO report |
| `evals.yml` | manual/nightly |
| `release.yml` | package + changelog |

---

## 20. Security and data handling
- Synthetic data only, with masking exercised.
- Secrets via environment only; detect-secrets in CI.
- Read-only connections for oracles and agent queries.
- Writes only into sandboxes unless deploy is explicitly enabled.
- No network in unit tests.

---

## 21. Cutover
- `harness cutover <ID>` prepares a PR flipping contract and product statuses, appending history, and drafting a consumer notice.
- `harness retire <ID>` after the deprecation window.

---

## 22. Engineering standards
- Python 3.12, uv, typer, pydantic v2, ruamel.yaml, jsonschema, sqlglot (behind `harness.core.sql`).
- Bindings as optional extras: `[duckdb]`, `[sqlalchemy]`, `[mssql]`, `[excel]`, `[dlt]`, `[dbt]`, `[metricflow]`, `[soda]`, `[airflow]`, `[databricks]`, `[fabric]`, `[snowflake]`, `[bigquery]`, `[clickhouse]`, `[datahub]`, `[mcp]`.
- License MIT (D-037). The repository is public (D-048); a ruleset on `main` requires the `guard` and `checks` status checks.

### 22.1 Local services (`demo/docker-compose.yml`, D-036)

| Service | Profile | Default | Purpose |
| --- | --- | --- | --- |
| SQL Server 2019 Developer edition | `legacy` | on | legacy estate for `live` oracle mode, catalog scan, DMVs, Query Store and a SQL Agent-like job table, all from synthetic data |
| DataHub quickstart | `catalog` | off | catalog integration tests (`odcs` source, harness client) |
| Lightdash self-hosted (with its Postgres) | `bi` | off | upload and validate `lightdash` report binding output |
| Mailpit or SMTP test double | `alerts` | off | alerting is tested with in-process test doubles; no real Slack or SMTP in dev (Q-022 closed) |

Rules:
- `harness demo setup` starts the `legacy` profile by default and loads the synthetic estate. With `--no-docker`, or when Docker is unavailable, it falls back to `emulated` oracles and prints a warning.
- Tests assert that `live` (SQL Server) and `emulated` (DuckDB) oracle outputs are identical for every demo case. This proves the emulation, so CI jobs without Docker can still rely on it.
- Images are pinned by digest in `demo/images.lock`. Resource needs are documented (DataHub and Lightdash are heavy; they stay opt-in).
- The SQL Server image is published for x86-64 only. On ARM machines (Apple Silicon) it runs under emulation or is skipped; documented in getting-started.
- `uv sync --extra dev-all` installs everything for development.
- Quality gates: ruff, mypy strict on `src/harness/core` and `src/harness/interfaces`, import-linter, pytest.
- Coverage at least 85 percent on core parity, standards, sql, state, guard, planner, and on extractors/sqlserver_object and extractors/excel_workbook.
- English code and comments; EN/VI user docs.
- `--json` on every command.

---

## 23. Documentation deliverables
- `README.md` + `README.vi.md`.
- `docs/en` + `docs/vi` mirrored: getting-started, concepts, neutrality-and-bindings, canonical-sql, lifecycle, authoring-contracts, ingestion, transforms, pipelines, writing-a-pack, writing-a-binding, standards, agent-guide, cli-reference (generated), extractors, catalog, cutover, troubleshooting, glossary.

---

## 24. Global acceptance criteria (harness definition of done)

Each criterion is owned by the problem whose "Solved when" list cites it (`docs/problems/`). The harness is done when every criterion passes on a clean clone.
1. `uv sync --extra dev-all && uv run harness demo setup && uv run harness verify RET-001` passes in under 5 minutes on a laptop, with the `legacy` Docker profile and with `--no-docker`.
2. All 8 demo migrations reach `verified` on the reference engine with **both** transform bindings, and V5b shows identical outputs.
3. Every conformance suite passes with at least two full bindings per layer (NEU-004); import-linter passes (NEU-003).
4. Every wrong-transform golden test fails at its intended step with its intended hint.
5. Rendering for databricks, fabric, snowflake, bigquery, clickhouse passes golden and structural validation for ingestion, transform and orchestration; the planner reports fallbacks correctly.
6. Standards check passes; injected violations report correct IDs and layers; expired waivers fail.
7. Every pack metric passes fixtures through `sql_views` and `metricflow`; Ossie export lists unsupported constructs.
8. `harness guard` blocks oracle changes without the label; the Claude Code hook blocks edits to approved oracles outside build mode.
9. MCP tool tests pass, incl. masking and write rejection.
10. `harness evals run --runner claude --pack retail-ecommerce` runs end to end when an API key is present.
11. EN/VI docs mirror check passes; CI green on a clean clone.
12. Reconciliation:
    - L0 to L2 and L4 run for all demo migrations
    - an injected ingestion gap creates an L0 break with root cause `ingestion_gap` after diagnosis
    - every L2 difference is fully explained by bridge items
13. Sign-off:
    - every gate transition is refused without a valid record
    - changing any evidence file invalidates the record and regresses the state
    - an agent identity is rejected as approver
    - profile `solo`: signed-commit approval works end to end on the demo; the guard refuses `solo` with a non-synthetic connection
    - profile `enterprise`: forge approvals and separation-of-duties rules hold against a mocked forge
14. A UAT package is generated for RET-001 in EN and VI with side-by-side cases, recon bridges and the sign-off checklist.
15. Monitoring:
    - `builtin` and `soda` agree on all monitoring conformance scenarios
    - email and Slack alerts are delivered to test doubles with dedupe and silences honoured
    - schema drift is detected after `harness demo mutate --drift`
16. Operations:
    - `harness promote RET-001 --to uat` refuses without G3 and succeeds with it, with hash-identical artifacts
    - runbooks generate for all demo ports
    - backfill and rerun are idempotent
    - the decommission checklist and the SLO report generate
17. Governance:
    - CODEOWNERS is generated from `roles.yaml`
    - GOV rules pass
    - OpenLineage events are emitted for ingestion, transform and recon runs
    - the MCP server refuses data above the `ai_usage` classification ceiling
18. Source types: MKT-001 (CSV drops) and MKT-002 (mock REST API) ingest through both full bindings of their type with L0 reconciliation green.
19. Modeling patterns: every pattern in 32 passes transform conformance with both bindings; TEL-002 SCD2 history and RET-003 periodic snapshot match golden outputs.
20. Reference data: a channel-mapping change produces an impact report and needs steward approval; RDM-001 catches overlapping effective ranges.
21. Deliveries: RET-001's manual monthly export (from the distribution block) is replaced by a delivery of the Excel report, which passes parity against the legacy export; DLV-001 blocks G5 when a distribution entry is unmapped.
22. Infrastructure and secrets: `harness infra render --env dev` produces Terraform that passes structural validation; a secret value never appears in any output (SEC-003 test).
23. Lifecycle and privacy: retention classes render per platform; legal holds respected; `privacy scan` flags the synthetic personal columns; `privacy erasure-plan` lists every affected relation and delivery.
24. Docs: `harness docs build` produces the EN/VI data dictionary site with lineage graphs.
25. Presentation: every pivot field, formula pattern, Power Query step and VBA operation in the 8 demo workbooks has a disposition, and every Excel-located quirk has a passing negative test.
26. Legacy extraction:
    - inventory finds all export, ETL and helper objects and links all 8 workbooks to their export objects
    - retire candidates are flagged
    - the TEL-002 upstream ETL procedure becomes a shared transform
27. Reports:
    - every demo migration has a report spec
    - the `excel` binding produces workbooks whose cell values equal the harness-computed datasets
    - the `evidence` binding renders (and builds when Node is present) with matching query results
    - `lightdash` renders content-as-code YAML
    - V14 passes on every demo migration

---

## 25. Reconciliation (multi-level)

Parity (L3) proves the new report equals the old one. Reconciliation proves numbers are conserved at every hop and match business control figures, during migration and forever after cutover.

### 25.1 Levels

| Level | Left vs right | Auto-generated from | Typical checks |
| --- | --- | --- | --- |
| L0 | system object vs landing | each ingestion spec | row count per partition (load date or business date), control totals on columns flagged `harness.controlTotal` (default: all monetary columns), max cursor, deleted-row count, column checksums (`row_hash` canonical function) |
| L1 | landing vs staging (`in.*`) | each staging transform | row conservation: `left = right + quarantined`, each quarantined row has a reason code |
| L2 | inputs vs mart | each mart with `harness.metricRef` measures | tie-out of totals using the metric definition, with a **bridge** explaining every difference |
| L3 | legacy dataset vs mart | migration parity (11.1) | key-level parity |
| L4 | mart vs control figures | `reconciliations/control_figures/` | totals per period equal business-provided figures (e.g. finance close) |

### 25.2 Recon spec `reconciliations/<scope>/<name>.recon.yaml`
Fields:
- `id`, `level`, `description`, `owner`, `severity` (`critical`, `high`, `medium`, `low`)
- `left` / `right`: `{ref: <contract id | ingestion spec id | control figure file>, filter: <canonical SQL>}`
- `grain`: partition keys (e.g. `[business_date]`, `[report_month, region]`); `left_grain_expr` / `right_grain_expr` map grain keys to canonical SQL expressions when a side lacks the column
- `counts: true|false`
- `measures[]`: `{name, left_expr, right_expr (canonical SQL), agg, abs_tolerance, rel_tolerance, reason}`
- `checksums`: `{columns, method: row_hash}`
- `bridge[]`: `{name, description, predicate (canonical SQL on left), expected: reduces|increases}`. The harness computes each bridge item's contribution; the unexplained remainder must be within tolerance.
- `schedule`: where it runs, as a node type `recon` in pipeline specs
- `binding_hints`

Example `docs/examples/recon.yaml`. Auto-generated recons are materialized into `build/recon/` and can be overridden by a hand-written spec with the same id (override needs owner approval).

### 25.3 Control figures
`reconciliations/control_figures/<source>/<period>.yaml`: `{source, period, provided_by, provided_at, figures: [{grain values, measure, value, unit}], sign_off: <path>}`. They are oracles: protected and signed by the data owner (G2 or later). The harness never derives them from the data it checks.

### 25.4 Breaks
Every partition and measure outside tolerance becomes a **break** in the break store (`file` binding: `.harness/breaks/*.jsonl`; ticketing bindings later). Fields:
- identity: `id`, `recon_id`, `env`, `partition`, `measure`
- values: `left`, `right`, `diff`, `unexplained`
- `first_seen`, `last_seen`, `occurrences`
- `status` (open, investigating, explained, resolved, accepted)
- `root_cause` code: timing, filter, mapping, source_data_quality, ingestion_gap, transformation_bug, legacy_bug, control_figure_error, other
- `owner`, `resolution`, `linked_incident`, `accepted_by` (only for status accepted, with approval per matrix)

Breaks age against SLAs by severity (`governance/policies/change.yaml`). Open critical breaks block gates G3 to G5.

### 25.5 Commands
- `harness recon generate` materializes auto recons.
- `harness recon run [--id|--level|--migration|--wave] --env <env>`
- `harness recon report` writes markdown/HTML with bridge waterfalls.
- `harness breaks list|show|update`

Verify step V13 runs L0, L1, L2 and L4 for the migration.

---

## 26. Governance

### 26.1 Roles and principals `governance/roles.yaml`
Abstract roles:
- `data_owner`, `data_steward`, `sme`, `platform_owner`, `compliance`, `security`
- `migration_lead`, `uat_tester`, `ops_oncall`, `governance_board`

They are mapped per domain to principals. Agents are never principals for approval roles. CODEOWNERS is generated from this file (`harness governance codeowners`), never hand-edited.

**Governance profiles (D-041).** `governance/roles.yaml` declares `profile: solo | enterprise`.
- **`solo`** (default in this repository; personal project, synthetic data only):
  - one human holds every role
  - sign-offs are recorded with `harness signoff record` and bound to a signed commit by that human; no forge PR approval is needed, because a forge does not let authors approve their own pull requests
  - every record carries `governance_profile: solo`
  - agents still never approve
  - the guard refuses the `solo` profile if any connection or environment points at non-synthetic data (SGN-004)
- **`enterprise`**: the team-based model below, with forge-verified approvals. It is a product capability of the harness, fully implemented and tested against a mocked forge, and becomes active when the harness is used in an organization.

**Enterprise principal model (D-037, profile `enterprise`):**
- **Teams, not people.**
  - Approval roles map to forge teams (`@org/<domain>-data-owners`), never to individual users.
  - People join or leave teams; `roles.yaml` changes only when the structure changes.
  - Each approval team has at least two members, so absence never blocks a gate and author and approver can differ.
- **Identity.** `governance/principals.yaml` maps forge usernames to corporate identities (email, employee ID hash, organizational unit). It is reviewed quarterly and on every leaver event, because GitHub Team has no SSO-backed mapping. `harness governance audit` reports:
  - team members missing from the map
  - stale entries
  - teams below two members
- **Team naming:**

| Role | Team | Typical holder |
| --- | --- | --- |
| `data_owner` | `<domain>-data-owners` | business head accountable for the numbers (for example retail finance or sales operations manager) |
| `data_steward` | `<domain>-data-stewards` | BA or analytics lead who owns definitions and reference data |
| `sme` | `<domain>-sme` | the power users who built and maintained the legacy workbooks |
| `uat_tester` | `<domain>-uat` | people who read the report every month |
| `migration_lead` | `migration-leads` | tech lead of the migration squad |
| `platform_owner` | `data-platform-owners` | data platform lead and architects |
| `ops_oncall` | `data-oncall` | on-call data engineers |
| `compliance` | `privacy-compliance` | DPO or privacy and compliance officers |
| `security` | `infosec` | security team |
| `governance_board` | `data-governance-board` | CDO or head of data plus domain data owners |
| maintainers of the harness | `harness-maintainers` | owners of `docs/SPEC.md`, bindings and standards |

- **Holding several roles (pilot).** One person may hold several roles. Self-approval stays forbidden: the author of a change never approves it. Each gate needs approvals from at least two distinct humans, none of them the author, even when one person holds every required role.
- **Break-glass.** `governance_board` may approve an emergency change alone. The record is marked `break_glass: true` and must get a post-hoc review by the normal roles within 2 business days; SGN-003 fails otherwise.

### 26.2 Approval matrix `governance/approval_matrix.yaml`
For each gate (G1 to G6) and each artifact type (contracts by kind, ingestion specs, transforms by layer, recon specs, control figures, accepted differences, waivers, policies, packs, platform profiles, bindings):
- the required roles (`all_of`, `any_of`)
- separation-of-duties rules:
  - the author cannot approve
  - at least two distinct humans per gate, even when one person holds several roles (SGN-002)
  - for regulatory migrations, the G3 approver differs from the G4 approver
  - compliance is required for regulatory migrations and for policy changes

### 26.3 Policies as code `governance/policies/`
- `classification.yaml`: levels, masking method per level (hash, partial, redact), who may see unmasked.
- `access.yaml`: which roles or groups may read each output port, per classification and row-level rule. Rendered by access-policy bindings to platform grants, row filters and column masks; verified by persona tests (V10) and by a policy conformance suite on the reference engine.
- `retention.yaml`: retention for evidence, sign-offs, snapshots, legacy archives, audit logs, breaks, incident records.
- `residency.yaml`: allowed regions per classification; checked against platform profiles and connections.
- `ai_usage.yaml`:
  - maximum classification an agent may see unmasked (default: `internal`)
  - allowed MCP tools per environment
  - allowed LLM providers and regions
  - prompt and response logging requirements
  - rule: no data from `uat` or `prod` reaches agents unless the policy allows it

  Enforced by the MCP server and the runner.
- `change.yaml`: semver rules, deprecation windows, consumer notice periods, break SLAs by severity, freeze windows.

Rules GOV-001.. (section 14):
- every output port has an access policy
- every restricted column has a masking rule
- every artifact has a retention class
- policies have owners and review dates; an expired review is a warning, and an error after 30 days

### 26.4 Lineage
- **Static lineage** from specs, down to column level where SQL parsing allows: legacy report, system tables, ingestion, landing, staging, marts, metrics. Exported with `harness lineage export --format openlineage|json|mermaid`.
- **Runtime lineage:** executors emit OpenLineage run events (start, complete, fail, with input and output datasets and facets for row counts and recon results) through the lineage bindings, so any OpenLineage-compatible catalog can consume them.

### 26.5 Audit trail
An append-only audit log (`.harness/audit/` plus committed records where they matter) of:
- state transitions, sign-offs, waivers, accepted differences and break acceptances
- guard decisions, policy changes, deploys and promotions
- agent tool calls

Kept per `retention.yaml`.

---

## 27. Sign-off

### 27.1 Gates

| Gate | Before state | Reviewed material | Required roles (default matrix) |
| --- | --- | --- | --- |
| G1 Analysis | `analyzed` | `analysis.md` (including the owner interview on distribution, D-040), legacy contract, postfilter, oracle hash | data_owner + sme |
| G2 Spec | `specified` (and `ingestion_ready`) | sys/land/in/mart contracts, ingestion specs, staging transforms, parity spec, recon specs, control figures, metricRefs | data_owner + platform_owner (+ compliance if regulatory) |
| G3 Build | `verified` | evidence (V1 to V14) for reference engine and `dev`, binding equivalence, wrong-transform tests unaffected | migration_lead (code owner) |
| G4 UAT | `approved` | UAT package (27.3) on `uat` | data_owner + uat_tester |
| G5 Go-live | `cut_over` | shadow results (parity + recon), runbook, active monitors and alert routes, deployed access policies, consumer notice, rollback plan | data_owner + platform_owner + ops_oncall |
| G6 Decommission | `retired` | decommission checklist (29.7), archive evidence, retention satisfied | data_owner + platform_owner (+ compliance if regulatory) |

### 27.2 Sign-off records `migrations/<ID>/signoffs/<gate>.yaml`
Fields:
- `gate`, `migration`
- `approvals[]`, each with:
  - `role`, `principal`, `at`
  - `decision`: approve | reject | approve_with_conditions
  - `conditions[]`, each `{id, text, due, closed_at}`
  - `comment`
  - `evidence[]`: `{path, sha256}`
- `status` (computed)

Example `docs/examples/signoff.G4.yaml`.

Workflow:
1. `harness signoff request <ID> <gate>` builds the review bundle, lists the evidence hashes, and opens a PR with the draft record.
2. Each approver runs `harness signoff record <ID> <gate> --role r --decision d` (or edits through the PR UI).
3. Profile `enterprise`: the record counts only when the PR is approved on the forge by the same principal. The `git` approvals binding verifies this through the forge API; GitHub is first. Profile `solo`: the record counts when it is committed in a signed commit (SSH or GPG) by the single human principal; the signature is verified locally.
4. If any referenced evidence hash changes later, the sign-off is invalidated automatically, the migration returns to the previous state, and owners are notified.
5. Conditions must be closed before the next gate.

Wave sign-off: `waves/<wave>.yaml` lists migrations; `harness signoff request --wave W --gate G` produces one review bundle with per-migration sections. Each migration still gets its own record.

### 27.3 UAT package
`harness uat package <ID> --env uat` writes `build/uat/<ID>/` (Markdown + HTML + CSV, EN and VI):
- scope and owners
- KPI definitions from the packs
- for each UAT case: side-by-side legacy vs new tables with differences highlighted
  - cases are defined by the business in `uat.cases` of the manifest: parameter sets, including persona views
- reconciliation summary with bridges
- accepted differences with justification
- known limitations
- the sign-off checklist

Data is synthetic in this phase.

---

## 28. Monitoring

### 28.1 What is monitored

| Monitor | Source | Default rule |
| --- | --- | --- |
| Freshness | ODCS `slaProperties.latency` | breach when newest data is older than latency |
| Volume | landing and mart row counts | anomaly when outside a rolling band (configurable; default median ± 3 MAD over 28 runs) |
| Schema drift | live introspection vs `sys.*` / `land.*` contracts | any added, removed or retyped column; additions follow `schema_evolution` policy |
| Quality | ODCS quality rules + pack checks | as defined, severity from the rule |
| Reconciliation | recon specs L0 to L2, L4 | breaks (25.4) |
| Shadow parity | L3 during `shadow` | any failure |
| KPI drift | pack metrics on marts | relative change beyond metric-level thresholds (pack `monitoring` hints) |
| Pipeline health | orchestration binding run status | failed or late runs |
| Cost and performance | platform query metadata where available | over `harness.costBudget` |

### 28.2 Extra monitors `monitors/<name>.monitor.yaml`
Fields: `id`, `target` (contract or port), `type`, `params`, `schedule`, `severity`, `routing` override, `owner`.

### 28.3 Execution, results, alerting
- Monitoring bindings:
  - `builtin` and `soda` are full; both pass the monitoring conformance suite: identical pass/fail on scripted fixture scenarios (fresh, stale, drifted, anomalous)
  - `platform_native` is render_only
- Results are stored in the monitoring store (`file`: `.harness/monitoring/` as JSONL) and optionally pushed to the catalog.
- Alerting bindings: `email`, `slack`, `webhook`.
  - Routing: by contract `team` and support channels plus severity.
  - Deduplication, throttling, escalation after N repeats, maintenance windows (`ops/silences.yaml`).
  - Every alert links to its runbook section.
- Commands: `harness monitor generate|run|status --env <env>`. Monitors run as `monitor` nodes in pipeline specs.

---

## 29. Operations

### 29.1 Environments and promotion
- `environments` in `harness.yaml`: `dev`, `uat`, `prod`. Each has platform, connections, schema naming, `deploy` flag, and required gate for promotion (`uat`: G3, `prod`: G4).
- `harness promote <ID|--wave W> --to uat|prod`:
  - checks gates and open critical breaks
  - re-renders artifacts and verifies they are hash-identical to those verified (only environment config differs)
  - deploys through bindings when deploy is enabled, otherwise writes a deployment bundle for platform teams
  - records the promotion in the audit trail

### 29.2 Runbooks
`harness runbook <port>` generates `build/ops/runbooks/<port>.md` (EN/VI) with:
- purpose, owners and on-call roles
- pipeline, schedule and upstream dependencies; SLAs and SLOs
- monitors and alert routes
- common failures and fixes (from pack source-system notes and resolved break root causes)
- rerun and backfill commands; rollback steps; contacts

Regenerated on every change.

### 29.3 Rerun and backfill
- `harness backfill <pipeline|transform> --from --to --env` renders and triggers backfill runs through the orchestration binding.
- Transforms MUST be idempotent. The transform conformance suite proves that a rerun gives an identical result and that an incremental run equals a full rebuild.

### 29.4 Incidents
- `harness incident open|update|close` keeps records in `ops/incidents/<id>.md`:
  - severity per `change.yaml`
  - linked alerts and breaks, timeline, impact on ports and consumers
- A postmortem template is required for severity high and critical.
- Incidents may produce follow-ups: contract changes, recon or monitor changes, accepted-difference proposals.

### 29.5 SLOs and error budgets
- Per output port: freshness SLO, successful-build SLO and quality pass-rate SLO, from contract SLAs with defaults in `change.yaml`.
- `harness slo report --env prod --month` reports burn and breaches.

### 29.6 FinOps
- Cost per port, per environment, per run where the platform exposes it.
- Budgets from `harness.costBudget`, with alerts on breach.
- A monthly report.

### 29.7 Decommission
`harness decommission plan <ID>` generates a checklist:
- archive final legacy snapshots and oracle evidence per `retention.yaml`
- list legacy SQL Agent jobs, shared-folder exports and workbooks (from the inventory and the `distribution` block) to disable or archive
- revoke `EXECUTE`/`SELECT` on retired export objects, then drop them after the retention window
- revoke access to legacy outputs
- set the legacy ODPS port to `retired`
- notify consumers

Completing the checklist with evidence is G6.

### 29.8 Change management after cutover
- Contract changes follow semver and `change.yaml`. Consumers are taken from ODPS subscriptions and support channels.
- Breaking changes need a new major version port running in parallel for the deprecation window, with the same reconciliation and monitoring.

### 29.9 Reproducibility and recovery
- Everything is rebuildable from Git plus ingestion replay.
- `packs.lock`, binding versions and platform profile versions are recorded in evidence.
- The harness can re-run any historical verification at a given commit (`harness verify <ID> --at <sha>`) for audits.

### 29.10 Program operations
Waves and capacity planning in `waves/`. The status board shows:
- burn-down by wave and state
- time and cost per migration (from runner logs)
- open breaks, incidents and conditions per gate

---

# Part B. Architecture coverage extensions

Sections 30 to 39 close the gaps found in the coverage review (`docs/COVERAGE.md`). They follow the same rules: a neutral artifact, bindings, conformance, standards, protection.

## 30. Source types beyond relational databases

The ingestion spec gains `source.type`: `database` (default), `file`, `api`, `stream`, `saas`. Type-specific blocks:

| Type | Spec block | Bindings (pilot) |
| --- | --- | --- |
| `database` | as in 5.5 | `sql_copy`, `dlt` (full); native renders |
| `file` | `{location (local path, sftp, object storage URI by connection), pattern, format: csv|xlsx|parquet|json|jsonl, options (delimiter, encoding, header, sheet), arrival: {expected_cron, late_after}, file_key (for idempotency), archive_after_load}` | `file_copy` (built-in), `dlt` filesystem (full) |
| `api` | `{connection, endpoint, method, pagination (page, cursor, offset, link), auth_ref (secret name), params, record_path, incremental: {param, cursor_field}, rate_limit}` | `http_copy` (built-in), `dlt` rest_api (full) |
| `stream` | `{connection, topic, format: json|avro|protobuf, schema_ref, start: earliest|latest, delivery: at_least_once|exactly_once, landing_mode: append|upsert}` | stubs (`kafka`, `event_hubs`, `kinesis`, `pubsub`) |
| `saas` | `{connector (e.g. salesforce), objects, incremental}` | native renders where profiles declare them; `dlt` verified sources |

Rules:
- Every source type needs a `sys.*` contract describing its records (for files and APIs, discovery infers a draft from samples).
- L0 reconciliation adapts per type: files use per-file row counts and checksums plus manifest totals when provided; APIs use page and record counts plus source totals endpoints when available.

Demo: MKT-001 ad spend arrives as daily CSV drops; MKT-002 touchpoints come from a mock REST API started by `harness demo setup`.

## 31. Physical design

Landing contracts and transform specs MAY declare a neutral physical design. A transform spec has it in the `physical` block. A landing contract has it in the custom property `harness.physical`, because ODCS allows no other keys (D-051). Fields:
- `table_format`: `native | iceberg | delta | hudi`
- `file_format`, `compression`
- `partition_by`: list of `{column, transform: identity|day|month|year|bucket(n)}`
- `cluster_by`
- `sort_by`
- `retention_class` (36), in transform specs only; a contract has `harness.retentionClass`
- `optional`: bool, default `false`

Rules:
- In a landing contract, every column of the block MUST be in the contract, and the ODCS fields `partitioned` and `partitionKeyPosition` are not used, because they cannot hold a partition transform.
- Renderers translate the block per platform using profile capabilities. Unsupported items are reported by the planner and ignored only if marked `optional: true`.
- Physical design never changes results. The transform conformance suite runs with and without the block and must give identical outputs.

## 32. Modeling patterns

Transform specs gain `pattern`, defaulting to `select`. Each pattern has canonical semantics, is rendered by every transform binding, and is covered by conformance tests.

| Pattern | Required spec fields | Semantics |
| --- | --- | --- |
| `select` | sql | relation = query result |
| `fact_transaction` | sql, grain, keys | one row per business event |
| `fact_periodic_snapshot` | sql, grain, `snapshot_period` | one row per entity per period, rebuilt or merged by period |
| `fact_accumulating_snapshot` | sql, grain, `milestones` | one row per process instance, milestone timestamps updated |
| `dimension_scd0` / `scd1` | sql, `natural_key` | overwrite rules per type |
| `dimension_scd2` | sql, `natural_key`, `tracked_columns`, `valid_from`, `valid_to`, `is_current`, `hard_deletes` | history rows with closed intervals; rendered as MERGE (plain_sql) or snapshots (dbt) |
| `snapshot` | sql, `unique_key`, `strategy: timestamp|check`, `updated_at` or `check_columns` | capture change history of a source |
| `bridge` | sql, keys, `weight` | many-to-many resolution |
| `calendar` | `start`, `end`, `fiscal_year_start_month`, `week_start`, `holidays_ref` | generated date dimension (core pack) |

Further rules:
1. **Surrogate keys** use the canonical function `surrogate_key(col, ...)` with defined hashing and null handling.
2. **Conformed dimensions** are registered in `catalog/conformed_dimensions.yaml` (dimension, owning product, contract id). Marts in other products must reference the registered contract instead of re-deriving the dimension (TRF-006).
3. **Late-arriving data:** incremental transforms declare `lookback`. Facts referencing missing dimension members use a declared `unknown_member` key (TRF-007).
4. Demo coverage:
   - TEL-002 uses `dimension_scd2` for subscriber status
   - RET-003 uses `fact_periodic_snapshot` for inventory
   - the core pack `calendar` feeds every month-based mart
5. **Extension points.** `mode: streaming` is reserved in the transform spec schema; validation rejects it with "not supported in this phase". ODCS 3.2 vector types pass through contracts untouched.

## 33. Reference data management

### 33.1 Spec
`reference_data/<domain>/<name>.refdata.yaml` + `<name>.csv`:
- `id`, `description`, `owner`, `steward`
- `contract` (an `in.*` or dedicated `ref.*` contract; contract kind `ref` added to 5.1, folder `contracts/reference/`)
- `key`, `effective_dating`: `{from_column, to_column}` or none
- `source`: `manual | system | external`
- `update_cadence`, `approval`: roles per the matrix

### 33.2 Lifecycle
- Changes to reference data are PRs.
- Every change runs:
  - quality checks: unique key, non-overlapping effective ranges, referential checks against consumers
  - impact analysis via lineage: which marts and metrics change, with before/after totals computed on the reference engine
- A change needs data steward approval. Changes that move control-figure-backed numbers need data owner approval.

### 33.3 Rendering and use
- Transform bindings load reference data as tables (`plain_sql`: create and insert; `dbt`: seeds).
- Transforms reference it by alias like any input.
- Demo coverage:
  - TEL-003 channel mapping
  - TEL-001 test SIM prefix list
  - MKT-001 monthly FX rates
  - RET-002 gift category list

### 33.4 Master data
Golden records, matching and survivorship are out of scope. The binding layer `mdm` is reserved: an MDM system can publish golden entities as `in.*` contracts consumed like any input.

## 34. Serving and distribution

### 34.1 Access modes
Each ODPS output port declares `customProperties` `harness.accessModes`: `sql`, `semantic`, `delivery`, `share`, `api`, `reverse_etl`. Access policies (26.3) apply to every mode.

### 34.2 Deliveries (replacing manual exports and distribution)
In the legacy estate, someone ran the view or procedure, pasted the result into Excel, refreshed pivots and emailed or shared the file. Those consumers must not be lost.
- **Capture.** Distribution is captured in the manifest `distribution` block from:
  - inventory hints (usage times, SQL Agent jobs, workbook metadata such as author, modified dates and shared-folder paths)
  - owner interviews recorded in `analysis.md`

  Each entry: `{who_ran, cadence, parameters, file_naming, channel, audience_groups}`. Recipients are governance groups, never raw addresses.
- **Spec.** `deliveries/<name>.delivery.yaml`:
  - `source`: output port + canonical SQL filter + parameters
  - `format`: csv | xlsx | parquet | pdf-table, with `options`
  - `schedule`
  - `channel`: email | object_storage | sftp | share_folder
  - `recipients` (governance groups only, never raw addresses in specs)
  - `naming` pattern, `retention`
- **Bindings.** `local_file` and `email` (full, with test doubles); `object_storage` and `sftp` (render plus local emulation); platform-native schedulers (render).
- **Delivery parity (G5 requirement).** For each distribution entry, a delivery (often an Excel report rendered from a report spec, section 40) exists with the same cadence, parameters, format family and audience, or a documented retirement decision. The delivered content passes parity against the legacy export for the sample period.

### 34.3 Sharing, APIs, reverse ETL
Interface only: output port access modes plus stub bindings (`delta_sharing`, `snowflake_share`, `analytics_hub`, `rest_api`, `reverse_etl`). The planner lists them; nothing executes in this phase.

## 35. Platform resources as code and secrets

### 35.1 Resource specs
`infrastructure/<env>/<name>.resources.yaml` describes resources the harness needs per environment, neutrally:
- schemas or datasets or catalogs per zone, with naming from profiles
- compute (size class `xs|s|m|l|xl`, auto-stop, concurrency) mapped per platform
- connections (type, host references, `secret_ref` names)
- service identities and their role assignments (from governance roles)
- storage locations

Bindings:
- `local` (full: creates schemas on the reference engine)
- `terraform` (render HCL for supported providers; validated with `terraform validate` when available, otherwise structural checks)
- platform API bindings (stub)

`harness infra plan|render --env` shows the drift between spec and rendered state. Deploy stays behind flags.

### 35.2 Secrets
Specs reference secrets by name only (`secret_ref`). Secret bindings:
- `env` (full: environment variables)
- `vault`, `azure_key_vault`, `aws_secrets_manager`, `gcp_secret_manager` (stubs)

Rules:
- Connections fail closed when a secret is missing.
- Secrets never appear in evidence, logs, audit records or MCP results (SEC-003, tested).

## 36. Data lifecycle

- **Retention classes** in `governance/policies/retention.yaml`: `{class, keep_for, archive_after, archive_location_ref, purge, time_travel_days, legal_hold_allowed}`. Every contract has one (GOV-002).
- **Renderers** turn classes into platform mechanisms, using profile capabilities:
  - table properties for time travel and vacuum
  - partition expiration and TTL
  - scheduled purge jobs as pipeline nodes
- **Legal hold:** `governance/legal_holds.yaml` lists contracts or partitions exempt from purge; renderers must respect it and tests verify it.
- **Archival** of legacy outputs and evidence at decommission follows the same classes (29.7).

## 37. Privacy

- **PII scanner.** `harness privacy scan <contract|connection>` samples data (synthetic in this phase) and applies pattern and dictionary detectors: email, phone (configurable regional patterns), national ID patterns (configurable), names, addresses, card-like numbers. It suggests `classification` and `harness.personalData` tags. Suggestions never change contracts automatically.
- **Tags.** `harness.personalData`: `{category, subject_key: true|false, purpose: [..], lawful_basis_ref}` on properties. Purposes must be in `governance/policies/purposes.yaml`; access policies can restrict by purpose.
- **Personal data inventory.** `harness privacy inventory` lists every contract and column holding personal data with lineage to marts, deliveries and shares (for records of processing).
- **Erasure and rectification.** `harness privacy erasure-plan --subject-key <col>=<value>` uses lineage to list every relation, delivery archive and backup class containing the subject, with the platform mechanism per retention class. In this phase it produces a plan only; execution is a binding stub.
- **Regimes (D-039).** Policies carry parameter sets per regime, selected per domain and per data subject population:
  - `vn_pdpl`: Vietnam Law on Personal Data Protection No. 91/2025/QH15 and its guiding Decree 356/2025/ND-CP, both in force since 2026-01-01
  - `eu_gdpr`: for EU data subjects

  The harness provides the structure (categories including sensitive data, lawful bases, purposes, retention minimums and maximums, cross-border transfer flags, impact assessment references, breach notification contacts). Compliance fills and approves the values; the harness never encodes a legal interpretation. When both regimes apply to a column, the stricter configured rule wins and the conflict is reported.

## 38. Data documentation

`harness docs build` generates a static, searchable site (EN/VI) from:
- products, ports, contracts (columns, classification, quality, SLAs)
- glossary and metric definitions
- lineage graphs, reconciliation and monitoring status, owners

It is binding-independent, built in CI and publishable anywhere. Catalog pushes (DataHub) remain optional projections.

## 39. Presentation logic disposition

Legacy reporting mixes data logic and presentation logic, and in this estate much of it lives in Excel. During analysis, every item from the object bundle and its workbook bundles is classified in the manifest `presentation` block as `{ref, disposition, target_ref?, note}`. Items covered:
- result-set columns not needed downstream
- pivot fields, filters, calculated fields and items
- formula patterns
- Power Query steps
- VBA operations
- sorting, grouping, conditional formatting, totals, charts

| Disposition | Meaning | Where it goes |
| --- | --- | --- |
| `mart` | business logic needed for correct numbers (e.g. a pivot filter excluding test SIMs, a VBA dedupe) | mart transform |
| `refdata` | manually maintained lists or tables (e.g. FX sheet) | reference data spec (33) |
| `semantic` | reusable aggregation or ratio | pack metric or project metric |
| `parameter` | user-selected filter | report spec parameter + target filter column |
| `report` | presentation (layout, formatting, labels, unit scaling for display, chart choice) | report spec (40) |
| `drop` | obsolete, with owner approval | nothing |

Rules:
- Every item has a disposition (PRS-001).
- Business logic found in Excel (`mart`, `refdata`) is a parity risk. It needs a negative test, like quirks in SQL.

---

## 40. Report layer (D-035)

### 40.1 Report spec `reports/<domain>/<name>.report.yaml`
A neutral definition of a report:
- `id`, `title_en`, `title_vi`, `owner`, `audience` (governance groups)
- `replaces` (workbooks or legacy datasets)
- `datasets[]`: `{name, from: output port | metric query, select: canonical SQL over the port or a metric request {metrics, dimensions, filters, grain}}`
- `parameters[]`: `{name, type, default, allowed_values_from}`
- `pages[]`, each with `blocks[]`:
  - `text` (markdown, EN/VI)
  - `kpi`
  - `table`
  - `pivot`: `{rows, columns, values: [{field, aggregation}], filters, totals}`
  - `chart`: `{type: bar|line|area|column|pie|scatter, x, y, series}`
- `formatting`: number formats, units for display, conditional rules
- `refresh`: schedule or on-demand, plus deliveries

No tool syntax (NEU-001). Example `docs/examples/report.yaml`.

### 40.2 Report bindings

| Binding | Status | Output |
| --- | --- | --- |
| `excel` | full | `.xlsx` built with an open-source library: data sheets, Excel tables, pre-aggregated pivot-like tables, native charts, formatting; no macros. It keeps the format users already work in, and deliveries can send it. |
| `evidence` | render + optional build | Evidence project pages (markdown + SQL + components) with sources pointing at output ports. When Node is available, `npm run build` is run in conformance. |
| `lightdash` | render | Lightdash chart and dashboard YAML (content as code), plus metric and dimension metadata. Requires the `dbt` transform binding and a Lightdash server for upload (Q-029). |
| `superset`, `metabase` | stub | listed by the planner |

Rules:
- **Two-binding rule for the report layer:** `excel` (executed) plus `evidence` (rendered and built when Node is present) must pass the report conformance suite.
- **Report conformance:**
  1. Every dataset in the spec is computed by the harness on the reference engine (the expected values).
  2. Each binding's output is checked against those values: `excel` by reading cell values back; `evidence` by running its queries through the connector and checking the rendered page data when built.
  3. Structural checks (pages, blocks, parameters) apply to every binding.
- **Report parity (L3b, verify step V14):** for each replaced workbook, the numbers users saw are compared with the report spec outputs for the same parameters:
  - pivot values recomputed from the workbook snapshot using the extracted pivot definition, or the cached pivot values
  - formula results of the cells marked as report totals

  Differences explained by `workbook_snapshot` as-of dates are reported, not gated, unless the owner marks the case gating.

---

## Appendix A. `customProperties` registry (`harness.*`)

| Key | On | Value |
| --- | --- | --- |
| `harness.kind` | contract | `sys`, `land`, `in`, `legacy`, `mart`, `ref` |
| `harness.migratedFrom` | mart contract | `legacy.*@<version>` |
| `harness.legacyObject` | legacy contract | `<database>.<schema>.<object>#<result set index or name>` |
| `harness.legacyWorkbooks` | legacy contract | list of source workbook paths under `inventory/sources/workbooks/` |
| `harness.metricRef` | mart property | `<pack>/<metric>@<major>` |
| `harness.implementsReference` | in contract | `<pack>/<entity>@<major>` |
| `harness.columnMap` | in contract | reference column to a column of this contract (plain string) or a constant `{const: <string, number or boolean>}` (D-054) |
| `harness.regulatory` | mart contract | bool |
| `harness.rowAccessPolicy` | mart contract | description + canonical predicate template |
| `harness.costBudget` | mart contract | `{max_seconds, max_bytes_scanned}` |
| `harness.ingestionSpec` | land contract | ingestion spec id |
| `harness.physical` | land contract | neutral physical design (31), without `retention_class` (D-051) |
| `harness.transform` | in/mart contract | transform spec id producing it |
| `harness.replaces` / `harness.replacedBy` | product | product id |
| `harness.controlTotal` | land/in/mart property | bool; include in L0 to L2 control totals |
| `harness.retentionClass` | contract | class from `governance/policies/retention.yaml` |
| `harness.accessPolicy` | mart contract | policy id from `governance/policies/access.yaml` |
| `harness.accessModes` | output port (ODPS) | list of `sql`, `semantic`, `delivery`, `share`, `api`, `reverse_etl` |
| `harness.personalData` | property | `{category, subject_key, purpose[], lawful_basis_ref}` |
| `harness.platform` | server (ODCS) | platform name from `platforms/`, only with `type: custom` |
| `harness.businessTimezone` | mart contract | IANA time zone; value of `:business_timezone` in its transform (D-047) |

## Appendix B. Type mapping
Per platform `typemap.yaml`. Minimum logical types: `string`, `integer`, `number(p,s)`, `boolean`, `date`, `timestamp` (with timezone flag), `time`, `array`, `object`. Unmappable types fail V6 naming platform and column.

## Appendix C. Protection matrix

| Path | Who may change | Approval | Enforcement |
| --- | --- | --- | --- |
| `docs/SPEC.md`, `docs/DECISIONS.md` | humans | maintainer | CODEOWNERS, hook (always) |
| `migrations/*/legacy/**`, manifest `legacy.oracle` | extract tool; humans | owner + label | hash, guard, CODEOWNERS, hook |
| `catalog/contracts/legacy/**` | agent drafts before `analyzed` | owner | hash, guard, CODEOWNERS, hook |
| `catalog/contracts/{system,landing,input}/**`, `ingestion/**`, `transforms/staging/**` | agent drafts before `ingestion_ready` | owner + platform owner | guard, CODEOWNERS |
| `catalog/contracts/target/**`, manifest `parity` and `accepted_differences` | agent drafts before `specified` | owner (+ compliance if regulatory) | hash, guard, CODEOWNERS, hook |
| `transforms/mart/**`, `transforms/intermediate/**`, `pipelines/**` | agent | reviewer | normal review |
| `packs/*/metrics/**` incl. fixtures | SMEs | pack maintainer | CODEOWNERS, PCK rules, hook |
| `platforms/**`, `src/harness/bindings/**` | platform owners | platform owner | CODEOWNERS, conformance |
| `standards/**` | governance | governance | CODEOWNERS |
| `build/**`, exported tool projects, `migrations/*/evidence/**` | harness only | none | MOD-005, hook, guard |
| `evals/reference/**` | humans | maintainer | excluded from agent worktrees, CODEOWNERS |
| `reconciliations/**` (hand-written specs and overrides) | agent drafts before `specified` | data_owner | guard, CODEOWNERS |
| `reconciliations/control_figures/**` | data owners only | data_owner sign-off | hash, guard, CODEOWNERS, hook |
| `governance/**` | governance board | per approval matrix | CODEOWNERS (generated), guard |
| `migrations/*/signoffs/**` | approvers via `harness signoff` + forge approval | per approval matrix | forge identity check, hash binding to evidence |
| `monitors/**`, `ops/**` | ops and owners; agents may draft | ops_oncall | review |
| `reference_data/**`, `catalog/contracts/reference/**` | stewards; agents may draft | data_steward (+ data_owner if control-figure impact) | guard, CODEOWNERS |
| `deliveries/**` | agents draft | data_owner | review, DLV rules |
| `reports/**` | agents draft | data_owner (+ audience representative at UAT) | review, RPT rules, V14 |
| `inventory/sources/**` (scripted definitions, workbooks, usage exports) | extract and inventory tools; humans | owner | hash, guard, CODEOWNERS, hook |
| `infrastructure/**` | platform owners; agents may draft | platform_owner | CODEOWNERS |
| `governance/legal_holds.yaml`, `governance/policies/purposes.yaml` | compliance | compliance | CODEOWNERS, hook |

## Appendix D. Parity diagnosis playbook (in order)
1. **Grain.** Duplicate keys, join fan-out.
2. **Filters.** Status mappings, bounds, filters applied in Excel (pivot filters, VBA row deletes, Power Query steps) and the postfilter, RLS parameters.
3. **Time.** Source timezone vs business day, truncation, period edges, fiscal calendars.
4. **Units and currency.** Thousands, cents, FX rate rule, VAT.
5. **Rounding.** Round vs sum order, scale, rounding mode (check canonical function semantics).
6. **Nulls.** NULL vs empty vs zero, `count(col)` vs `count(*)`, outer joins.
7. **Reference data.** Mappings, OTHER buckets, test records, late dimensions.
8. **Ingestion.** Missed incremental rows, soft deletes, landing type coercion; compare ingestion bindings.
9. **Binding divergence.** If V5b fails, the bug is in a renderer, not in the agent's SQL: report it, do not work around it.
10. **Legacy bug.** Stop, prove it, propose an accepted difference; never change tolerances.
