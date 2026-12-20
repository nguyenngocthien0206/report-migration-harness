# COVERAGE: data architecture components vs this toolbox

Purpose: show, component by component, what the harness covers, where in `docs/SPEC.md`, and what is deliberately left as an extension point. Two lenses are used:
- **A.** Platform layers of a modern data architecture.
- **B.** DAMA-DMBOK knowledge areas.

Status legend:
- **Full:** neutral spec + at least two bindings or an executable engine, tested in the pilot.
- **Render:** neutral spec + rendered artifacts validated offline; execution on real platforms later.
- **Interface:** neutral spec + interface + stub binding; no execution in the pilot.
- **Out:** out of scope this phase, with an extension point named.

## A. Platform layers

| # | Component | Status | Neutral artifact | Bindings (pilot) | SPEC |
| --- | --- | --- | --- | --- | --- |
| 1 | Legacy estate inventory (SQL Server export, ETL and helper objects; workbooks; usage; retire candidates) | Full | inventory.yaml, plan.yaml | sqlserver_object, excel_workbook | 6 |
| 2 | Legacy logic: T-SQL views and procedures (params, result sets, procedural features, ETL chain) and Excel logic (pivots, formulas, Power Query, VBA from exported text) | Full (SQL Server, Excel) / Interface (SSRS, Crystal, BO, Cognos, MicroStrategy, Access) | object and workbook bundles, presentation disposition | sqlserver_object, excel_workbook, manual; stubs | 5.4, 6, 39 |
| 3 | Source systems: relational DBs (batch, incremental, CDC) | Full (batch, incremental) / Render (CDC, native bindings only) | sys contracts, ingestion specs | sql_copy, dlt; Lakeflow Connect, Fabric Copy job (render) | 5.5, 13 |
| 4 | Source systems: files (CSV, Excel, Parquet, JSON drops, SFTP, object storage) | Full (CSV, JSON, Parquet in local folders) / Interface (Excel, SFTP, object storage) | ingestion spec `source.type: file` | file_copy, dlt filesystem | 30 |
| 5 | Source systems: APIs and SaaS | Full (REST APIs) / Interface (SaaS) | ingestion spec `source.type: api` | http_copy, dlt rest_api | 30 |
| 6 | Source systems: event streams (Kafka, Event Hubs, Kinesis, Pub/Sub) | Interface | ingestion spec `source.type: stream` | stubs (render later) | 30 |
| 7 | Source schema discovery and drift | Full | sys contracts | information_schema / inspector connectors | 13, 28 |
| 8 | Storage zones (landing, staging, intermediate, marts) | Full | contract kinds, transform layers | all transform bindings | 5.1, 5.6 |
| 9 | Physical design (table format, partitioning, clustering, file format, compression) | Render | `physical` block of transforms, `harness.physical` of landing contracts | per-platform renderers | 31 |
| 10 | Data modeling patterns (facts, dimensions, SCD 0/1/2, snapshots, bridges, conformed dimensions, surrogate keys, late-arriving data) | Full | transform `pattern` | plain_sql, dbt | 32 |
| 11 | Reference data (mappings, code lists, FX rates, calendars, exclusion lists) | Full | refdata specs + data files | plain_sql, dbt seeds | 33 |
| 12 | Master data (golden records, matching, survivorship) | Out | extension point: `mdm` binding layer | none | 33.4 |
| 13 | Transformation (batch SQL) | Full | transform specs + canonical SQL | plain_sql, dbt | 5.6, 7, 10 |
| 14 | Streaming transformation | Out | extension point: transform `mode: streaming` | none | 32 |
| 15 | Semantic layer and metrics | Full | pack metrics | sql_views, metricflow; ossie export | 15 |
| 16 | Serving: SQL access to output ports | Full | ODPS output ports + access policies | connectors, policy bindings | 26.3, 34 |
| 17 | Serving: scheduled deliveries (replacing manual exports and file sharing) | Full | delivery specs | local_file, email; object storage, sftp (render) | 34 |
| 18 | Serving: data sharing, APIs, reverse ETL | Interface | output port `access_modes` | stubs | 34.3 |
| 19 | Reports and dashboards | Full / Render | report specs | excel (full), evidence (render + build), lightdash (render); superset, metabase (stubs) | 40 |
| 20 | Orchestration and scheduling | Full / Render | pipeline specs | local; Airflow, Databricks Jobs, Fabric pipeline (render) | 5.7, 10 |
| 21 | Data quality rules and testing | Full | ODCS quality, pack checks, fixtures | builtin, soda | 11, 28 |
| 22 | Reconciliation and control totals | Full | recon specs, control figures, bridges, breaks | recon engine | 25 |
| 23 | Migration equivalence (parity) | Full | parity spec | parity engine | 11.1 |
| 24 | Monitoring and observability | Full | derived monitors + monitor specs | builtin, soda | 28 |
| 25 | Alerting and incident management | Full | routing, incidents | email, slack, webhook | 28, 29.4 |
| 26 | Metadata, catalog, glossary | Full / Render | ODCS, ODPS, glossary | file; DataHub (render) | 16, 18 |
| 27 | Lineage (static and runtime, column level where parsable) | Full | specs | OpenLineage file transport | 26.4 |
| 28 | Data documentation site (data dictionary) | Full | generated from specs | static site generator (built-in) | 38 |
| 29 | Governance: roles, approvals, separation of duties | Full | governance/ | git approvals | 26, 27 |
| 30 | Security: classification, masking, access, row-level security | Full / Render | policies | sql_grants (reference); platform renders | 26.3 |
| 31 | Privacy: PII discovery, purpose limitation, personal data inventory, erasure | Full (scan, inventory, plan) / Interface (execution) | classification + `harness.personalData` tags | built-in scanner | 37 |
| 32 | Secrets and credentials | Full (env) / Interface (vaults) | secret references by name | env; Vault, Azure Key Vault, AWS Secrets Manager stubs | 35.2 |
| 33 | Platform resources as code (schemas, compute, connections, identities) | Render | resource specs | local (full on reference engine); Terraform (render) | 35 |
| 34 | Environments and promotion (dev, uat, prod) | Full | environments in harness.yaml | git + deploy bindings | 29.1 |
| 35 | CI/CD and DataOps | Full | workflows | GitHub Actions | 19 |
| 36 | Data lifecycle: retention, archival, purge, legal hold, time travel | Render | retention classes | platform renders | 36 |
| 37 | Backup, recovery, reproducibility | Full | Git + replay + evidence | built-in | 29.9 |
| 38 | Cost and performance (FinOps) | Full where platform exposes metadata | budgets | platform query metadata | 29.6 |
| 39 | Sign-off and UAT | Full | sign-off records, UAT package | git approvals | 27 |
| 40 | Operations (runbooks, backfill, SLOs, decommission) | Full | generated | built-in | 29 |
| 41 | Program management (waves, burn-down, effort and cost per migration) | Full | waves/ | status board | 29.10 |
| 42 | AI agent enablement (rules, skills, tools, guardrails, evals) | Full | AGENTS.md, skills, MCP | Claude Code adapter + generic | 16, 17 |
| 43 | ML feature serving, vector data | Out | ODCS 3.2 vector types are passed through | none | 32 |
| 44 | Unstructured documents and content | Out | none | none | none |

## B. DAMA-DMBOK knowledge areas

| Knowledge area | Covered by |
| --- | --- |
| Data governance | 26 governance, 27 sign-off, 14 standards, approval matrix, waivers, audit |
| Data architecture | 3 architecture, 8 platforms, 10 bindings, `docs/COVERAGE.md`, ODPS products and ports |
| Data modeling and design | ODCS contracts, 32 modeling patterns, 31 physical design, conformed dimensions registry |
| Data storage and operations | 31 physical design, 35 resources, 36 lifecycle, 29 operations, 29.9 recovery |
| Data security | 26.3 policies, 37 privacy, 35.2 secrets, masking in MCP, `ai_usage` policy |
| Data integration and interoperability | 5.5 and 30 ingestion, 34 serving and deliveries, OpenLineage, Ossie export, ODCS/ODPS |
| Document and content management | Out of scope |
| Reference and master data | 33 reference data (full); MDM out of scope with an extension point |
| Data warehousing and BI | transforms, semantic layer, deliveries, 40 report layer (Excel and open-source BI-as-code) |
| Metadata management | catalog, glossary, lineage, 38 data docs, evidence versions |
| Data quality | ODCS quality, pack checks, 25 reconciliation, 28 monitoring, breaks |

## Known gaps accepted for this phase
- Streaming ingestion execution and streaming transforms (spec types reserved, stubs only).
- MDM golden records, ML feature stores, unstructured content.
- Pixel-perfect replication of Excel layouts and charts; proprietary BI tools.
- Live execution on cloud platforms (render-only until a sandbox exists, Q-007).
