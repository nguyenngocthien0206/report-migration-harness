# Problems

The harness is built by solving problems, not by following numbered milestones. Each file in this folder states one problem: what hurts, why it matters, what is in scope, and how we know it is solved.

## How to work with problems
- **Pick:** `/next-problem` lists problems whose dependencies are solved and recommends one with a reason. You choose.
- **Solve:** `/solve <slug>` runs one problem end to end: plan, tests, code, verify, review, record.
- **Add:** `/new-problem <description>` drafts a new problem file for your approval. New problems are normal: solving one often reveals the next.
- **One problem, one branch, one PR:** branch `problem/<slug>`.
- **Status values:** `open`, `in-progress`, `solved`, `dropped` (with a reason in the log). Only you mark a problem `solved`, after its "Solved when" list passes and `spec-guardian` returns PASS.
- **Dependencies** say what must be solved first; they are not a schedule. Any unblocked problem may be picked.
- **Slugs** are stable names used in commits, branches and `PROGRESS.md`. Never renumber or rename; drop and add instead.

## Index

| Problem | Statement | Depends on | Status |
| --- | --- | --- | --- |
| [`skeleton`](skeleton.md) | There is no codebase, and nothing stops core code from depending on a tool | none | solved |
| [`artifact-validation`](artifact-validation.md) | Neutral artifacts cannot be loaded or validated, so broken references and tool syntax slip through | `skeleton` | solved |
| [`oracle-protection`](oracle-protection.md) | Nothing stops an agent from editing the truth it is graded against | `artifact-validation` | solved |
| [`signoff`](signoff.md) | Approvals are not recorded, not bound to evidence, and an agent could approve | `oracle-protection` | solved |
| [`standards`](standards.md) | Organization rules live in people's heads | `artifact-validation` | solved |
| [`pack-framework`](pack-framework.md) | Domain knowledge cannot be packaged and reused | `artifact-validation` | solved |
| [`legacy-estate`](legacy-estate.md) | There is no realistic legacy estate to practice on | `skeleton` | solved |
| [`legacy-sql-extraction`](legacy-sql-extraction.md) | Business logic hidden in SQL Server views, procedures and ETL chains is invisible | `legacy-estate`, `artifact-validation` | solved |
| [`excel-logic-extraction`](excel-logic-extraction.md) | Business logic hidden in Excel workbooks is invisible | `legacy-estate`, `artifact-validation` | solved |
| [`legacy-oracle`](legacy-oracle.md) | There is no reproducible answer to "what does the legacy return?" | `legacy-sql-extraction`, `excel-logic-extraction` | solved |
| [`canonical-sql`](canonical-sql.md) | Agents would write vendor SQL that only runs on one platform | `skeleton` | solved |
| [`ingestion`](ingestion.md) | Data cannot be moved into the new platform without picking a tool | `canonical-sql`, `legacy-estate` | solved |
| [`transforms`](transforms.md) | Transform logic is tied to one tool | `canonical-sql`, `ingestion` | solved |
| [`modeling-patterns`](modeling-patterns.md) | Dimensions, history and snapshots are rebuilt by hand in every mart | `transforms` | solved |
| [`reference-data`](reference-data.md) | Mappings, FX rates and exclusion lists live in spreadsheets nobody reviews | `transforms`, `signoff` | solved |
| [`verify-pipeline`](verify-pipeline.md) | There is no single command that proves a migration is correct | `transforms`, `standards`, `pack-framework` | solved |
| [`reconciliation`](reconciliation.md) | Totals do not tie out, and nobody can explain the difference | `ingestion`, `transforms` | solved |
| [`parity`](parity.md) | We cannot prove the new output equals the old one, or say why it does not | `verify-pipeline`, `legacy-oracle` | solved |
| [`semantic-layer`](semantic-layer.md) | Metrics are defined differently in every tool | `pack-framework`, `transforms` | solved |
| [`industry-packs`](industry-packs.md) | Retail migrations start from a blank page, and no pack shows how it is done | `semantic-layer`, `modeling-patterns`, `reference-data` | solved |
| [`telco-pack`](telco-pack.md) | Telco migrations start from a blank page | `industry-packs` | solved |
| [`marketing-pack`](marketing-pack.md) | Marketing migrations start from a blank page | `industry-packs` | solved |
| [`functional-packs`](functional-packs.md) | Finance, HR, supply chain and sales reports re-derive the same definitions in every industry | `industry-packs` | open |
| [`financial-services-packs`](financial-services-packs.md) | Banking, insurance and capital markets migrations start from a blank page | `industry-packs` | open |
| [`healthcare-packs`](healthcare-packs.md) | Healthcare provider, payer and life sciences migrations start from a blank page | `industry-packs` | open |
| [`mining-utilities-packs`](mining-utilities-packs.md) | Utilities, oil and gas and mining migrations start from a blank page | `industry-packs` | open |
| [`transport-accommodation-packs`](transport-accommodation-packs.md) | Transport, logistics and hospitality migrations start from a blank page | `industry-packs` | open |
| [`manufacturing-packs`](manufacturing-packs.md) | Manufacturing, automotive, construction and agriculture migrations start from a blank page | `industry-packs` | open |
| [`public-sector-packs`](public-sector-packs.md) | Education, public sector, nonprofit and real estate migrations start from a blank page | `industry-packs` | open |
| [`consumer-media-packs`](consumer-media-packs.md) | Consumer goods and media migrations start from a blank page | `industry-packs` | open |
| [`agent-runtime`](agent-runtime.md) | An agent cannot run a migration end to end safely | `parity`, `signoff`, `industry-packs` | in-progress |
| [`report-layer`](report-layer.md) | Rebuilt reports would be hand-made in a BI tool and impossible to verify | `semantic-layer`, `excel-logic-extraction`, `telco-pack`, `marketing-pack` | solved |
| [`lightdash-live`](lightdash-live.md) | Nobody knows whether Lightdash accepts the files that the harness renders | `report-layer` | open |
| [`evidence-successor`](evidence-successor.md) | The Evidence binding is pinned to a version that nobody develops any more | `report-layer` | open |
| [`deliveries`](deliveries.md) | People who received the old Excel files would silently stop getting them | `report-layer` | open |
| [`uat-and-environments`](uat-and-environments.md) | There is no safe path from dev to production | `signoff`, `parity` | open |
| [`monitoring-and-alerting`](monitoring-and-alerting.md) | Nobody notices when a migrated pipeline breaks | `reconciliation` | open |
| [`access-and-privacy`](access-and-privacy.md) | Access rules and personal data handling are undefined | `transforms`, `signoff` | open |
| [`orchestration`](orchestration.md) | Pipelines are wired by hand in one scheduler | `transforms`, `reconciliation` | open |
| [`platform-rendering`](platform-rendering.md) | The harness only proves itself on the reference engine | `ingestion`, `orchestration`, `access-and-privacy` | open |
| [`catalog-and-lineage`](catalog-and-lineage.md) | Nobody can find the data or see where it came from | `transforms` | open |
| [`operations`](operations.md) | Running many migrations is a program, not a script | `deliveries`, `monitoring-and-alerting`, `uat-and-environments` | open |
| [`evals`](evals.md) | We cannot tell whether a new model or prompt makes agents better or worse | `agent-runtime`, `telco-pack`, `marketing-pack` | open |
| [`docs-and-ci`](docs-and-ci.md) | The harness is hard to learn and easy to break | `operations`, `evals` | open |
| [`postgres-mysql-sources`](postgres-mysql-sources.md) | Logic hidden in PostgreSQL and MySQL views and routines is invisible | `legacy-oracle`, `legacy-sql-extraction` | open |
| [`oracle-db-source`](oracle-db-source.md) | Logic hidden in Oracle Database views and PL/SQL packages is invisible | `legacy-oracle`, `legacy-sql-extraction` | open |
| [`sap-hana-source`](sap-hana-source.md) | Logic hidden in SAP HANA calculation views and SQLScript is invisible | `legacy-oracle`, `legacy-sql-extraction` | open |
| [`oracle-otbi-source`](oracle-otbi-source.md) | Logic hidden in Oracle Fusion OTBI analyses and BI Publisher reports is invisible | `legacy-oracle`, `excel-logic-extraction` | open |
| [`teradata-source`](teradata-source.md) | Logic hidden in Teradata views, macros and BTEQ scripts is invisible | `legacy-oracle`, `legacy-sql-extraction` | open |
| [`etl-tool-sources`](etl-tool-sources.md) | Logic hidden in SSIS packages and Informatica mappings is invisible | `legacy-sql-extraction`, `transforms` | open |
| [`bi-tool-sources`](bi-tool-sources.md) | Logic hidden in Power BI and Tableau reports is invisible | `excel-logic-extraction`, `semantic-layer` | open |
| [`doris-starrocks-targets`](doris-starrocks-targets.md) | Migrations cannot target Apache Doris or StarRocks | `platform-rendering` | open |
| [`open-lakehouse-targets`](open-lakehouse-targets.md) | Migrations cannot target an open lakehouse on Iceberg, Delta or Hudi | `platform-rendering` | open |
| [`redshift-target`](redshift-target.md) | Migrations cannot target Amazon Redshift | `platform-rendering` | open |
