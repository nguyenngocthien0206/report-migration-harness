# References

Official sources to read before implementing the related part. Claude Code MUST re-check these at implementation time and add the retrieval date next to anything it relies on. Retrieval dates below are from the kickoff research (2026-12-17).

## Standards
- ODCS (Open Data Contract Standard), Bitol: https://bitol-io.github.io/open-data-contract-standard/latest/home and https://github.com/bitol-io/open-data-contract-standard (schemas, examples, releases)
- ODPS (Open Data Product Standard), Bitol: https://bitol-io.github.io/open-data-product-standard/latest and https://github.com/bitol-io/open-data-product-standard
- ODCS 3.2 overview (context block, semantic types, vectors): https://barc.com/odcs-3-2-data-contract-standard/
- DataHub ODCS guide (validation, `odcs` ingestion source, supported versions 3.0.0 to 3.2.0, quality syntax): https://docs.datahub.com/docs/standards/odcs
- Apache Ossie (formerly Open Semantic Interchange): https://ossie.apache.org/ and spec repository linked from there
- MetricFlow (Apache 2.0): https://github.com/dbt-labs/metricflow

## Tooling
- Data Contract CLI: https://github.com/datacontract/datacontract-cli and CI docs https://docs.datacontract.com/ci-cd
- dlt: https://dlthub.com/docs/dlt-ecosystem/destinations/ and SQL source https://dlthub.com/docs/dlt-ecosystem/verified-sources/sql_database
- sqlglot: https://github.com/tobymao/sqlglot
- dbt model contracts and unit tests: https://docs.getdbt.com

## Legacy (SQL Server and Excel)
- SQL Server catalog views (`sys.objects`, `sys.sql_modules`, `sys.parameters`, `sys.sql_expression_dependencies`): https://learn.microsoft.com/sql/relational-databases/system-catalog-views/catalog-views-transact-sql
- `sp_describe_first_result_set`: https://learn.microsoft.com/sql/relational-databases/system-stored-procedures/sp-describe-first-result-set-transact-sql
- Query Store: https://learn.microsoft.com/sql/relational-databases/performance/monitoring-performance-by-using-the-query-store
- sqlglot T-SQL dialect: https://github.com/tobymao/sqlglot
- openpyxl: https://openpyxl.readthedocs.io/
- oletools (olevba, VBA listing without execution): https://github.com/decalage2/oletools

## Report layer
- Evidence (MIT, BI as code with SQL and markdown): https://github.com/evidence-dev/evidence and https://docs.evidence.dev (component syntax verified while solving `report-layer`, Q-028)
- Lightdash docs (charts and dashboards as code via `lightdash download` / `lightdash upload`; the CLI requires Node, NPM and dbt): https://docs.lightdash.com (exact pages verified while solving `report-layer`, Q-029)

## Platforms (native ingestion)
- Databricks Lakeflow Connect, managed connectors: https://docs.databricks.com/en/ingestion/lakeflow-connect.html
- Databricks SQL Server ingestion with bundles: https://docs.databricks.com/aws/ingestion/lakeflow-connect/sql-server-pipeline
- Fabric Copy job: https://learn.microsoft.com/en-us/fabric/data-factory/what-is-copy-job
- Fabric Copy job CDC: https://learn.microsoft.com/en-us/fabric/data-factory/cdc-copy-job
- Fabric Copy job CI/CD (Git integration): https://learn.microsoft.com/fabric/data-factory/cicd-copy-job
- Snowflake Openflow SQL Server (CDC): https://docs.snowflake.com/en/user-guide/data-integration/openflow/connectors/sql-server-cdc/about

## Agent interface
- Claude Code memory, CLAUDE.md and AGENTS.md import: https://code.claude.com/docs/en/claude-md
- Claude Code hooks reference: https://code.claude.com/docs/en/hooks and guide https://code.claude.com/docs/en/hooks-guide
- Claude Code skills (Agent Skills standard): https://code.claude.com/docs/en/skills
- Claude Code subagents: https://code.claude.com/docs/en/sub-agents
- Claude Code permissions: https://code.claude.com/docs/en/permissions

## Pinned schema record (filled while solving `artifact-validation`)
| Schema | Source URL | Release tag | sha256 | Retrieved |
| --- | --- | --- | --- | --- |
| ODCS 3.2.0 | | | | |
| ODPS 1.1.0 | | | | |
