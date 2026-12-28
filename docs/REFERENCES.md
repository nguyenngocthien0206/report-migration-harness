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
- oletools (olevba, VBA listing without execution): https://github.com/decalage2/oletools. Not used: the owner chose to detect VBA only (Q-033)

## Report layer
- Evidence (MIT, BI as code with SQL and markdown): https://github.com/evidence-dev/evidence. Since August 2026 https://docs.evidence.dev describes the new Evidence Core; the npm version is documented at https://legacy-docs.evidence.dev (Q-028, see "Report layer: Evidence, Lightdash, openpyxl" below)
- Lightdash docs (charts and dashboards as code via `lightdash download` / `lightdash upload`; the CLI requires Node, NPM and dbt): https://docs.lightdash.com (Q-029, see the same section)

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

## Project tooling (verified while solving `skeleton`)

All rows retrieved 2026-12-17. "Latest" means the version PyPI or the GitHub release API reported on that date. The table was read from metadata; `uv.lock` proves that `dev-all` resolves together (DuckDB 1.5.6).

### Build, lint, test and CI
| Tool | Version | Source | Verified |
| --- | --- | --- | --- |
| uv | 0.13.17 | https://docs.astral.sh/uv/concepts/projects/dependencies/ , https://docs.astral.sh/uv/concepts/projects/sync/ , https://docs.astral.sh/uv/concepts/projects/config/ , https://docs.astral.sh/uv/reference/settings/ | Extras go in `[project.optional-dependencies]` and are not synced by default (`--extra X`, `--all-extras`); no default-extras setting seen. `uv sync` is exact (removes unselected packages); `uv run` is inexact (does not remove extraneous packages, so extras from an earlier `uv sync --extra X` stay). The `dev` group in `[dependency-groups]` is synced by default (`tool.uv.default-groups`, default `["dev"]`). `--locked` errors when `uv.lock` is outdated; `--frozen` skips that check. All extras are resolved together; incompatible ones need `tool.uv.conflicts` |
| Self-referencing extra | n/a | https://packaging.python.org/en/latest/guides/writing-pyproject-toml/ | `all = ["your-project-name[gui, cli]"]` is documented, and uv is named as supporting it. Uses the distribution name, not the import name |
| uv_build | `>=0.13.17,<0.14` | https://docs.astral.sh/uv/concepts/build-backend/ , https://docs.astral.sh/uv/concepts/projects/init/ | Default backend of `uv init`. Default module is `src/<normalized distribution name>/`; a different import package needs `[tool.uv.build-backend] module-name = "harness"` (`module-root` defaults to `src`). Entry points and scripts require a build system |
| import-linter | 2.17 (BSD-2-Clause, Python >=3.11) | https://import-linter.readthedocs.io/en/stable/get_started/configure/ , https://import-linter.readthedocs.io/en/stable/contract_types/forbidden/ , https://import-linter.readthedocs.io/en/stable/release_notes/ , source at tag `v2.17` (`cli.py`, `contracts/forbidden.py`) | `[tool.importlinter]`: `root_package` or `root_packages`, `include_external_packages`, `exclude_type_checking_imports`; contracts in `[[tool.importlinter.contracts]]` (`name`, `type`, optional `id`). `forbidden`: `source_modules`, `forbidden_modules` (both accept `*` and `**` as whole name segments), `allow_indirect_imports` (default false), `as_packages` (default true), `ignore_imports`. External names must be top level (`django`, not `django.db`) and need `include_external_packages = true`. An external module missing from the graph is skipped without error; a missing internal module is an error (2.16+). `--config` is deprecated since 2.17: pass the file as a positional argument (`.toml` read as TOML, else INI). Exit codes 0 and 1 |
| typer | 0.29.4 (MIT, Python >=3.11) | https://typer.tiangolo.com/tutorial/options/version/ , https://typer.tiangolo.com/release-notes/ , source at tag `0.29.4` (`exceptions.py`, `core.py`, `_click/exceptions.py`) | `--version`: `bool \| None` option with `callback` and `is_eager=True`; the callback prints and raises `typer.Exit()`. Click is vendored since 0.26.0 and is no longer a dependency, so `except click.UsageError` does not catch typer errors. Public: `typer.BadParameter`, `typer.TyperException`, `typer.Exit`, `typer.Abort`. `UsageError` (parent of `BadParameter`) is only in the private `typer._click.exceptions`. Usage errors exit 2; `Abort` exits 1; Ctrl+C exits 130 |
| mypy | 2.5.0 | https://mypy.readthedocs.io/en/stable/config_file.html , source at tag `v2.5.0` (`main.py`, `config_parser.py`, `options.py`) | `files` is global only and is used when no path is given on the command line. Do not put `strict = true` in `[[tool.mypy.overrides]]`: it is accepted without a warning, but the source applies it to the global options. Per-module flags equal to strict: `disallow_any_generics`, `disallow_subclassing_any`, `disallow_untyped_calls`, `disallow_untyped_defs`, `disallow_incomplete_defs`, `check_untyped_defs`, `disallow_untyped_decorators`, `warn_unused_ignores`, `warn_return_any`, `strict_equality`, `extra_checks` = true and `implicit_reexport = false`. The 13th strict flag, `warn_redundant_casts`, is global only |
| ruff, ruff-pre-commit | 0.17.7, rev `v0.17.7` | https://github.com/astral-sh/ruff-pre-commit | Hook ids `ruff-check` and `ruff-format` |
| detect-secrets | rev `v1.5.0` (2024-05-06, still the latest release) | https://github.com/Yelp/detect-secrets | Hook id `detect-secrets`, `args: ['--baseline', '.secrets.baseline']`. Create: `detect-secrets scan > .secrets.baseline`. Update: `detect-secrets scan --baseline .secrets.baseline` |
| actions/checkout | v7.0.1, `3d3c42e5aac5ba805825da76410c181273ba90b1` | https://github.com/actions/checkout/releases | Floating tag `v7` exists and points to the same commit |
| astral-sh/setup-uv | v10.4.2, `36300bab3f61b84e19f32b6bd26b7897f3c7e951` | https://github.com/astral-sh/setup-uv , https://docs.astral.sh/uv/guides/integration/github/ | No floating major tags since v8.0.0: `@v10` does not exist, use the full tag or the SHA. Input `python-version: "3.12"` sets `UV_PYTHON` and overrides `.python-version` |

### Binding extras (SPEC 22)
Every distribution below accepts Python 3.12 according to its `requires_python`, except oletools, which declares none. Source of version, licence and dependencies: `https://pypi.org/pypi/<distribution>/json`.

| Extra | Distribution (latest) | Import | Licence | Notes |
| --- | --- | --- | --- | --- |
| `duckdb` | duckdb 2.0.1 (newest 1.x: 1.5.6) | `duckdb` | MIT | soda-duckdb needs `duckdb<2` |
| `sqlalchemy` | sqlalchemy 2.1.10 | `sqlalchemy` | MIT | |
| `mssql` | pyodbc 5.5.0 | `pyodbc` | MIT-0 | `mssql+pyodbc://` dialect is built into SQLAlchemy. Linux needs unixODBC installed separately (https://github.com/mkleehammer/pyodbc/wiki/Install) |
| `mssql` (alternative) | mssql-python 1.19.0 | `mssql_python` | MIT, but its dependency mssql-python-odbc is proprietary (Microsoft) | Official Microsoft driver, GA, no driver manager needed. `mssql+mssqlpython://` since SQLAlchemy 2.1 (https://docs.sqlalchemy.org/en/21/dialects/mssql.html) |
| `excel` | openpyxl 3.1.5 | `openpyxl` | MIT | oletools 0.60.2 (BSD) was rejected (Q-033): it has a mandatory dependency on pcodedmp 1.2.6, which is **GPLv3** |
| (none, **rejected**) | xlwt 1.3.0 (2017-08-22, the last release) | `xlwt` | BSD on PyPI; parts carry a 4-clause and an LGPL licence, see the notes | Rejected while solving `legacy-estate`: mixed licence and archived repository. Our own code writes the `.xls`. Retrieved 2026-12-18. No dependencies, no `requires_python`, classifiers stop at Python 3.6, wheel `py2.py3-none-any`; not run on 3.12 here. Repository archived on 2020-05-04, read-only (https://github.com/python-excel/xlwt). `LICENSE` (https://raw.githubusercontent.com/python-excel/xlwt/master/LICENSE, read as a summary): 3-clause BSD, plus the 4-clause pyExcelerator licence with an advertising clause, plus LGPL text for the pyXLWriter portions of `xlwt.Utils` |
| `excel` extra (`excel_workbook`) | olefile 0.47 (2023-12-01) | `olefile` | BSD-2-Clause plus the permissive PIL licence (https://raw.githubusercontent.com/decalage2/olefile/master/LICENSE.txt) | Retrieved 2026-12-18. No runtime dependencies; `requires_python` >=2.7, not 3.0 to 3.4; classifiers up to 3.12. Reads compound files. Writing only overwrites an existing stream with data of **exactly the same size**; creating a new file is not documented (https://olefile.readthedocs.io/en/latest/Howto.html) |
| `dlt` | dlt 1.33.0 | `dlt` | Apache-2.0 | Own extras include `duckdb` and `sql_database` |
| `dbt` | dbt-core 1.12.8, dbt-duckdb 1.12.0 | `dbt` (`dbt.cli.main`, `dbt.adapters.duckdb`) | Apache-2.0 | dbt-core now depends on metricflow |
| `metricflow` | metricflow 0.214.0, dbt-core 1.12.8, dbt-duckdb 1.12.0 | `metricflow`, `dbt.adapters.duckdb` | Apache-2.0 | dbt-core 1.12.8 requires `metricflow<1.0,>=0.213.0`. dbt-metricflow is not used: its `mf` CLI checks for updates over the network (corrected 2026-12-23, see "Semantic layer") |
| `soda` | soda-duckdb 4.35.0 (pins soda-core 4.35.0) | `soda_duckdb`, `soda_core` | **Elastic License 2.0** in the repository; PyPI says "Proprietary" | On public PyPI. v4 replaces SodaCL with data contracts (https://docs.soda.io/reference/migrate-from-v3-to-v4). v3 (soda-core-duckdb 3.5.6) has an Apache-2.0 licence file but needs `duckdb<1.1.0` |
| `airflow` | apache-airflow 3.4.1 | `airflow`, `airflow.sdk` | Apache-2.0 | `apache-airflow-task-sdk` 1.4.1 also pulls in apache-airflow-core |
| `databricks` | databricks-sqlalchemy 2.0.10, databricks-sql-connector 4.11.0 | `databricks.sqlalchemy`, `databricks.sql` | Apache-2.0 | Published by Databricks; `databricks://` |
| `fabric` | no Fabric-specific SQLAlchemy dialect found | as `mssql` | as `mssql` | TDS endpoint on port 1433, Microsoft Entra ID only, no SQL authentication (https://learn.microsoft.com/en-us/fabric/data-warehouse/connectivity). The SQLAlchemy docs do not mention Fabric |
| `snowflake` | snowflake-sqlalchemy 2.1.0 | `snowflake.sqlalchemy` | Apache-2.0 | Published by Snowflake; needs `sqlalchemy>=2.0.44,<2.2`. PyPI lists 2.1.0 as latest while the README still calls 2.1 a pre-release |
| `bigquery` | sqlalchemy-bigquery 1.19.0 | `sqlalchemy_bigquery` | MIT | Published by Google, GA; source moved to `googleapis/google-cloud-python` |
| `clickhouse` | clickhouse-connect 1.14.0 with extra `sqlalchemy` | `clickhouse_connect` | Apache-2.0 | Published by ClickHouse; `clickhousedb://`; Core only, no full ORM support |
| `datahub` | acryl-datahub 1.9.0.5 | `datahub` | Apache-2.0 | |
| `mcp` | mcp 2.3.0 | `mcp` (`from mcp.server import MCPServer`) | MIT | v2 API; v1 examples may not apply |

Import names forbidden in the core without an extra of their own, read from the published wheels on 2026-12-17 (`https://pypi.org/project/<distribution>/`): dagster 1.13.34 (`dagster`), sqlmesh 0.237.0 (`sqlmesh`), great-expectations 1.25.0 (`great_expectations`), openlineage-python 1.56.0 (`openlineage`), adbc-driver-manager 1.13.0 (`adbc_driver_manager`), mssql-python 1.19.0 (`mssql_python`), google-cloud-bigquery 3.47.2 (`google`).

Constraints that shape the lock. The `soda` extra is outside `dev-all`, but uv locks all extras together:
- `duckdb<2` (soda-duckdb), so the lock stays on DuckDB 1.5.x.
- `ruamel.yaml>=0.18.17,<0.19` (soda-core); the latest is 0.19.1, so core must allow 0.18.x.
- `sqlalchemy>=2.0.50,!=2.1.0` (airflow-core) and `<2.2` (snowflake-sqlalchemy).
- uv resolves for the whole `requires-python` range and ignores upper bounds (https://docs.astral.sh/uv/concepts/resolution/). Airflow declares `!=3.15.*`; its effect on our lock was not verified.

## Pinned schema record (filled while solving `artifact-validation`)
| Schema | Source URL | Release tag | sha256 | License | Retrieved |
| --- | --- | --- | --- | --- | --- |
| ODCS 3.2.0 | https://raw.githubusercontent.com/bitol-io/open-data-contract-standard/v3.2.0/schema/odcs-json-schema-v3.2.0.json | `v3.2.0` (published 2026-09-08, not a pre-release) | `edb41f33ec46e84780e99872ab2bd67f074959d2bf3e9c9fc54e61f8982b0d93` | Apache-2.0, https://raw.githubusercontent.com/bitol-io/open-data-contract-standard/v3.2.0/LICENSE | 2026-12-17 |
| ODPS 1.1.0 | https://raw.githubusercontent.com/bitol-io/open-data-product-standard/v1.1.0/schema/odps-json-schema-v1.1.0.json | `v1.1.0` (published 2026-09-08, not a pre-release) | `b7eae1af15b3c6b18e5dffaa2119212acb38ec73286933c76d16c8712e0d90d1` | Apache-2.0, https://raw.githubusercontent.com/bitol-io/open-data-product-standard/v1.1.0/LICENSE | 2026-12-17 |
| Ossie 0.1.1 (`semantic/ossie` binding) | https://raw.githubusercontent.com/apache/ossie/osi-0.1.1-rc1/core-spec/osi-schema.json | `osi-0.1.1-rc1` (the only tag; `version.txt` 0.1.1) | `c1e9adec39562786aa78809665fba568797b15f4c53a0847d9cbcf2dead1bc94` | Apache-2.0 (code) / CC BY 4.0 (spec); the schema file's licence is not stated, both allow vendoring with attribution. https://raw.githubusercontent.com/apache/ossie/osi-0.1.1-rc1/README.md | 2026-12-23 |

The tag is the pin, not `main` (D-001). After the release, commit https://github.com/bitol-io/open-data-contract-standard/commit/448f7b9 (PR #360, 2026-10-29) changed `oneOf` to `anyOf` in `DataQualityOperators` in the same ODCS file on `main`. It is the only commit to that file since the tag. With the pinned file, a `library` or `sql` quality rule must have exactly one operator (`mustBe`, `mustBeGreaterThan`, ...); on `main` it may combine several.

### Confirmed ODCS 3.2.0 facts
Read in the pinned schema and in the docs at tag `v3.2.0`, 2026-12-17.
- `synonyms` (schema objects and properties): array of objects, plain strings are invalid. `synonym` is required; optional `id`, `description`, `locale`, `source`, `status`, `customProperties`; no other keys. `locale` is documented as a BCP 47 tag (`en-US`, `fr-FR`), but the schema only checks that it is a string. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/schema.md
- Servers: every server needs `server` and `type`; `type` is a closed enum that includes `custom` and has no `fabric`. `type: custom` adds only optional fields (`host`, `port`, `database`, `schema`, `catalog`, `warehouse`, `endpointUrl`, ...). Unknown keys are rejected, so other details go in `customProperties`, which is allowed on every server. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/infrastructure-servers.md
- `physicalType` on schema objects: free string. `table`, `view`, `topic` and `file` are examples, not an enum, so `query` is valid (Q-003). https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/schema.md
- `library` quality: `metric` is required, one of `nullValues`, `missingValues`, `invalidValues`, `duplicateValues`, `rowCount`. The docs define `arguments.properties` (array of property names) for schema-level `duplicateValues`, and `arguments.validValues` or `arguments.pattern` for `invalidValues`. The schema types `arguments` only as an object, so it does not catch wrong argument names. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/data-quality.md
- `slaProperties[]`: `property` and `value` are required. `unit` is a free string, so `h` and `d` both validate. The docs name only `d`, `day`, `days`, `y`, `yr`, `years` "etc." and "Units use the ISO standard"; `latency` with `unit: d` is the official example, and `h` is not listed. A unit list is only proposed (RFC-0070, https://github.com/bitol-io/tsc/issues/153). https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/service-level-agreement.md

Added 2026-12-22 for the `standards` problem. Read in the vendored schema `src/harness/core/schemas/vendor/odcs-json-schema-v3.2.0.json` (line numbers below) and in the docs at tag `v3.2.0`.
- Library metric table (data-quality.md, columns "Metric", "Level", "Description", "Arguments", "Arguments Example"), verbatim cells:
  - `nullValues` | Property | "Counts null values in a column/field" | None
  - `missingValues` | Property | "Counts values considered as missing (empty strings, N/A, etc.)" | "`missingValues`: Array of values considered missing"
  - `invalidValues` | Property | "Counts values that don't match valid criteria" | "`validValues`: Array of valid values" and "`pattern`: Regex pattern"
  - `duplicateValues` | Property | "Counts duplicate values in a column" | **None**
  - `duplicateValues` | Schema | "Counts duplicate values across multiple columns" | "`properties`: Array of property names" | example `properties: ['tenant_id', 'order_id']`
  - `rowCount` | Schema | "Counts total number of rows in a table/object store" | None
- Official schema-level duplicate example (heading "Duplicates (Schema-Level)"): under `schema: - name: orders`, a `quality` entry with `id: orders_unique_tenant_order`, `description: The combination of tenant_id and order_id must be unique`, `metric: duplicateValues`, `mustBe: 0`, `arguments:` / `properties:` (comment "Properties refer to the property in the schema.") / `- tenant_id` / `- order_id`. So the key is **`arguments.properties`**, a list of property names. At property level `duplicateValues` takes no arguments (official example: `metric: duplicateValues`, `mustBeLessThan: 10`, `unit: rows`).
- Official schema-level row count example (heading "Row count (Schema-Level)"): under `schema: - name: orders`, `quality: - id: orders_row_count`, `metric: rowCount`, `mustBeBetween: [100, 120]`; no `unit`, no `arguments`.
- Schema check: `DataQualityLibrary.arguments` is only `{"type": "object"}` (line 2998), so neither the key name `properties` nor the level (property vs schema) of a metric is enforced by the schema. Quality `unit` (line 2824): free string, "popular values are `rows` or `percent`, but any value is allowed".
- Docs defect: in the `invalidValues` `pattern` example, `pattern:` is indented at the same level as `arguments:`, so as written it is a sibling key, not a child. The metric table says it is an argument.
- `slaProperties[].property`: free string in the schema (line 3267, "Specific property in SLA, check the periodic table"); `slaProperties` itself: "There is no limit on the type of properties". The docs "Recommend SLA properties follow the Data QoS periodic table" and list, case-insensitive with short forms: `availability` (av), `throughput` (th), `errorRate` (er), `generalAvailability` (ga), `endOfSupport` (es), `endOfLife` (el), `retention` (re), `frequency` (fy, "frequency of update"), **`latency` (ly, "preferred to freshness")**, `timeToDetect` (td), `timeToNotify` (tn), `timeToRepair` (tr). The docs example also uses `timeOfAvailability`, which is not in that list, so the list is open. `latency` is documented; its official example is `property: latency`, `value: 4`, `unit: d`, `element: tab1.txn_ref_dt`. `value` accepts string, number, integer, boolean or null (line 3271); `property` and `value` are required (line 3330); `unit` is "No - unless needed by property". Units: only `d`/`day`/`days` and `y`/`yr`/`years` are named ("etc. Units use the ISO standard"); **`h` and `m` are not documented** (unchanged from the 2026-12-17 note above).
- **`semanticType` is in ODCS 3.2.0**, on properties: `$defs/SchemaBaseProperty.properties.semanticType` (line 2245; `SchemaBaseProperty` is the base of `SchemaProperty` and `SchemaItemProperty`), its only occurrence in the file. `"type": "string"`, `"enum": ["column", "measure", "dimension"]`, `"default": "column"`; description: "`column` (the default) is a physical column in the underlying data store; `measure` is an aggregated value (e.g., `SUM(revenue)`) whose aggregation expression is held in `transformLogic`; `dimension` is a categorical attribute used for grouping and filtering. See RFC 0034." schema.md at `v3.2.0` has the same row (Required: No) and one example, `semanticType: measure`. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/schema.md
- `team.members[].role` (`$defs/TeamMember.role`, line 3156): **free text**, `"type": "string"`, "The user's job role; Examples might be owner, data steward. There is no limit on the role." No enum; team.md examples use "Data Scientist" and "Owner". Only `username` is required on a member (line 3188). Not to be confused with top-level `roles[].role` (`$defs/Role`, line 3234), the name of an IAM role, required there. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/team.md
- Sources: https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/data-quality.md , https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/service-level-agreement.md

Added 2026-12-22 for the `verify-pipeline` problem (executing quality rules in V7). Read in the vendored schema (line numbers below) and in https://raw.githubusercontent.com/bitol-io/open-data-contract-standard/v3.2.0/docs/data-quality.md. `main` was read only to check for changes after the tag: its data-quality.md says the same on every point below.
- Where rules go: `quality` (`$defs/DataQualityChecks`) exists only on schema objects (line 2190) and on properties (`SchemaBaseProperty`, line 2313). The contract has no top-level `quality`.
- Rule object (`$defs/DataQuality`, line 2762): `unevaluatedProperties: false` (line 2883). Common optional fields are `id`, `name`, `description`, `type`, `unit`, `dimension`, `severity`, `businessImpact`, `method`, `schedule`, `scheduler`, `tags`, `authoritativeDefinitions` and `customProperties`. The type-specific fields (`metric`, `arguments`, `query`, `engine`, `implementation`, the operators) are allowed only through the matching branch. So `query` on a library rule, or `mustBe` on a custom rule, fails validation.
- `type` (line 2818): enum `text`, `library`, `sql`, `custom`, with `"default": "library"`. The library branch applies when `type: library` **or** `metric` is present (line 2830). The docs say: "The type for library metrics is `library`, which can be omitted, if a `metric` property is defined."
- Library metrics: the enum is exactly `nullValues`, `missingValues`, `invalidValues`, `duplicateValues`, `rowCount` (line 2991), and nothing else. `rule` is deprecated ("Use metric instead", line 2993). Level, description and arguments per metric are in the bullets above. Docs: "These metrics return a numeric value come with an operator to compare if the metric is valid and in the expected range." Official argument examples:
  - `arguments.missingValues: [null, '', 'N/A', 'n/a']`. Null is listed explicitly.
  - `arguments.validValues: ['pounds', 'kg']`.
  - `arguments.pattern: '^[A-Z]{2}...'`. In the example it is mis-indented as a sibling of `arguments` (see above).
- **Silent in the docs:**
  - Whether `duplicateValues` counts all rows in duplicate groups, the extra rows only, or the distinct duplicated values. The schema-level wording is "Checks for duplicate rows based on a combination of properties".
  - Whether `missingValues` counts nulls when `null` is not in the list.
  - Whether `invalidValues` counts nulls.
  - Whether both `validValues` and `pattern` may be given.
- `unit` (line 2824): free string with no schema default. Its description is "popular values are `rows` or `percent`, but any value is allowed". The default is stated only in a docs YAML comment in the `missingValues` example: `unit: rows # rows (default) or percent`.
  - Percent is on a 0 to 100 scale. In the official example, `metric: nullValues`, `mustBeLessThan: 1`, `unit: percent` is described as "There must be less than 1% null values in the column".
  - **What the percentage is of is not stated** in the docs or the schema.
- Operators (`$defs/DataQualityOperators`, line 2892): `mustBe`, `mustNotBe`, `mustBeGreaterThan`, `mustBeGreaterOrEqualTo`, `mustBeLessThan`, `mustBeLessOrEqualTo`, `mustBeBetween`, `mustNotBeBetween`. They are spelled exactly like this, and there is no `mustBeGreaterThanOrEqualTo`.
  - Types in the schema: the four ordered comparisons are `number`. `mustBe` and `mustNotBe` have **no type**, so any JSON value validates; the docs table says `number`. The two Between operators are arrays of exactly 2 unique numbers, "Smallest number first in the array" (not enforced).
  - Both library rules (line 2984) and sql rules (line 3009) apply the operators via `allOf`. Under `oneOf`, a rule needs exactly one operator; zero or two fail.
  - Docs math symbols: `=`, `≠`, `>`, `≥`, `<`, `≤`, `∈`, `∉`.
  - **Between bounds:** the schema says only "Must be between the two numbers". The docs say "`mustBeBetween` is the equivalent to `mustBeGreaterThan` and `mustBeLessThan`", and illustrate `mustBeBetween: [0, 100]` as `mustBeGreaterThan: 0` plus `mustBeLessThan: 100` in one rule. That reads as exclusive bounds, but no sentence says "inclusive" or "exclusive". The illustrated two-operator rule is itself invalid against the pinned `oneOf` (valid on `main` after PR #360). For `mustNotBeBetween` the docs say nothing beyond `∉`. Q-057.
- `sql` (`$defs/DataQualitySql`, line 3005): `query` (string) is required. Schema description: "Query string that adheres to the dialect of the provided server". Docs: "A single SQL query that returns either a numeric or boolean value for comparison". Neither says "one row, one column", nor how a boolean compares with an operator.
  - **Placeholders are inconsistent across official sources:**
    - The docs SQL section: "`{object}` and `{property}` are automatically replaced by the current object" (example `SELECT COUNT(*) FROM {object} WHERE {property} IS NOT NULL`).
    - The docs operator section: `{table}` and `{column}`.
    - The schema `examples`: `SELECT COUNT(*) FROM ${table} WHERE ${column} IS NOT NULL` (line 3016).
  - No source says at which level each placeholder is allowed. All docs SQL examples are standalone `quality:` snippets. Q-056.
- `custom` (`$defs/DataQualityCustom`, line 3021): `engine` and `implementation` are both required (line 3040).
  - `engine`: free string. Schema examples: `soda`, `great-expectations`, `monte-carlo`, `dbt`. The docs say "Any value is authorized here but common values are `soda`, `greatExpectations`, `montecarlo`", so the spellings differ between schema and docs.
  - `implementation`: `oneOf` string or object in the schema. The docs say type `string`, "A text (non-parsed) block of code required for the third-party DQ engine to run", and both official examples (Soda, Great Expectations) use a YAML block scalar `implementation: |`.
  - Custom rules have no operators.
- `dimension` (line 2787): closed enum `accuracy`, `completeness`, `conformity`, `consistency`, `coverage`, `timeliness`, `uniqueness`. The docs list a synonym for each (`ac`, `cp`, `cf`, `cs`, `cv`, `tm`, `uq`), but the schema enum rejects the synonyms.
- `severity` (line 2810): free string, schema `examples` `info`, `warning`, `error`. Docs: "The severity of the DQ rule.", with no values.
- `businessImpact` (line 2771): free string, schema `examples` `operational`, `regulatory`. Docs: "Consequences of the rule failure."
- Implementer context, not ODCS: the Data Contract CLI SQL rule page (https://cli.datacontract.com/quality-rules/sql, unversioned, retrieved 2026-12-22) treats the placeholders as synonyms.
  - For the object: `${model}`, `${table}`, `${object}`. For the property, at property level only: `${field}`, `${column}`, `${property}`.
  - "The `$` is optional". "The query must return a single value".
  - It describes Between as a "[min, max] range" without saying whether the bounds are inclusive.

### Confirmed ODPS 1.1.0 facts
Read in the pinned schema and in the docs at tag `v1.1.0`, 2026-12-17.
- `status`: the docs say valid values are `proposed`, `draft`, `active`, `deprecated`, `retired`. The schema lists them only as `examples`, so it accepts any string. https://github.com/bitol-io/open-data-product-standard/blob/v1.1.0/docs/fundamentals.md
- Ports: `contractId` is an optional string and `customProperties` an optional array on `inputPorts[]` and `outputPorts[]`; only `name` is required. Management ports have `customProperties` but no `contractId`. https://github.com/bitol-io/open-data-product-standard/blob/v1.1.0/docs/product-information.md
- `outputPorts[].type`: free string; `tables` is used in the docs example. Input ports have no `type`, and unknown keys on a port are rejected. Same docs page.

## Agent hooks and CI guard (verified while solving `oracle-protection`)

All bullets retrieved 2026-12-17. The Claude Code and GitHub docs are hosted pages without a version tag; minimum versions are given where the docs state them. "Inference" marks a conclusion that no source states directly.

### Claude Code hooks
- PreToolUse stdin is JSON with `cwd`, `hook_event_name`, `tool_name` and `tool_input`. Bash has `tool_input.command`; Write and Edit have `tool_input.file_path`. `cwd` follows `cd` and worktrees, so it is not always the repository root. https://code.claude.com/docs/en/hooks
- `file_path` is always absolute for Write, Edit and Read: `~` and relative paths are expanded before hooks run. On Windows it has backslashes. Same page.
- NotebookEdit uses `notebook_path` (string) in the Agent SDK input type. The docs do not say that it is absolute, and the passages read on the hooks page do not cover NotebookEdit. https://code.claude.com/docs/en/agent-sdk/typescript
- Exit codes: `0` lets the call proceed (unless JSON output denies it), and Claude does not see stderr. `2` blocks a PreToolUse call and gives stderr to Claude; on PostToolUse it only shows stderr to Claude, because the tool already ran. Any other code is a non-blocking error: the call proceeds. Corrected 2026-12-28: when stdout is a valid hook JSON object, another code is ignored and the JSON fields decide, unless `onFailure` is `block`. https://code.claude.com/docs/en/hooks
- Timeout: 600 seconds by default for command hooks, set with `timeout` (seconds). A timed-out PreToolUse hook does **not** block the call. `"onFailure": "block"` (v2.1.295 or later) makes a timeout, a failed start, invalid JSON output, or an exit code other than 0 or 2 block it. Same page (rechecked 2026-12-28).
- `CLAUDE_PROJECT_DIR` can be read by hook scripts and, added 2026-12-28, by stdio MCP servers. It is the directory the session started in (the worktree with `--worktree`) and stays the same when Claude enters a worktree later. Same page. Worktree sessions of the desktop app are different: it usually points at the main checkout (https://code.claude.com/docs/en/worktrees).
- `env` in settings files reaches every subprocess Claude Code starts, and hooks inherit that environment. Exceptions are `OTEL_*` exporter variables, credentials when `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, and a list of names that project and local settings cannot set. A settings value normally overrides the shell. Project and local values apply after the workspace is trusted (at startup with `-p`), and a saved change is reapplied to a running local session. https://code.claude.com/docs/en/settings-reference#env and https://code.claude.com/docs/en/hooks
- `.claude/settings.local.json` in a git worktree: Claude Code uses the file at the **main checkout's root**, not one per worktree (the root location applies since v2.1.211; exceptions include Windows). `.claude/settings.json`, and so its hooks, is read from the session's primary working directory, which is the worktree in a terminal session. Rechecked 2026-12-28; details under "Agent runtime". https://code.claude.com/docs/en/settings
- Edit deny rules cover the file tools and the Bash file commands Claude Code recognizes, not a script that opens files itself. https://code.claude.com/docs/en/permissions

### Detecting an AI agent
- `CLAUDECODE=1` is set in subprocesses Claude Code spawns: Bash and PowerShell tools, tmux sessions, hooks, status line commands and stdio MCP servers. IDE extensions also set it in their integrated terminals, so a human typing there has it too. https://code.claude.com/docs/en/env-vars
- `CLAUDE_CODE_CHILD_SESSION=1` (v2.1.172 or later) is set for the Bash, PowerShell and Monitor tools, hooks and status line commands, not for stdio MCP servers. The docs recommend it to check for a direct spawn by a tool call or hook. Same page.
- `AI_AGENT`: no adopted cross-vendor standard found. Claude Code has set it for subprocesses since 2.1.120 (changelog only, value not documented; not found on the env-vars page): https://raw.githubusercontent.com/anthropics/claude-code/v2.1.120/CHANGELOG.md. Vercel promotes it as a standard: https://github.com/vercel/vercel/blob/main/packages/detect-agent/README.md. The agents.md proposal is still open and dropped `AGENT` in favour of `AI_AGENT`: https://github.com/agentsmd/agents.md/issues/136

### GitHub Actions
- `pull_request` runs by default only for `opened`, `synchronize` and `reopened`. `labeled` and `unlabeled` exist and must be listed in `types`. No run starts while the pull request has a merge conflict. https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- `edited` covers "The title or body of a pull request was edited, or the base branch of a pull request was changed", so it must be listed too. Read from https://docs.github.com/api/webhooks/v1?category=pull_request&version=free-pro-team@latest, the data behind https://docs.github.com/en/webhooks/webhook-events-and-payloads#pull_request
- Labels: `contains(<array>, 'x')` matches a whole element and ignores case. The docs example is `github.event.issue.labels.*.name`; no official example with `pull_request.labels` was found. https://docs.github.com/en/actions/reference/workflows-and-actions/expressions
- Re-run: same `GITHUB_SHA` and `GITHUB_REF` as the original event (https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs). GitHub stores the original event payload and reuses it (2019 changelog, https://blog.github.com/changelog/2019-09-30-github-actions-deterministic-re-runs-for-workflows/). Inference: a re-run sees the old labels.
- `github.base_ref` is the target branch of the pull request. https://docs.github.com/en/actions/reference/workflows-and-actions/contexts
- `actions/checkout` defaults to the ref or SHA of the event, which for `pull_request` is the merge commit of `refs/pull/<n>/merge`. `fetch-depth` defaults to 1; `0` fetches all branches and tags with `+refs/heads/*:refs/remotes/origin/*`, so `origin/<base>` exists. https://github.com/actions/checkout/blob/v7.0.1/README.md and https://github.com/actions/checkout/blob/v7.0.1/src/ref-helper.ts
- Required checks must pass on the latest commit SHA. `success`, `skipped` and `neutral` count as successful, and a job skipped by `if:` reports success. Which result counts when several runs report the same check name on one SHA was not found in the docs. https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks
- `concurrency` with `cancel-in-progress: true` cancels the running and pending runs of the same group; the docs say ordering is not guaranteed. Documented groups: `${{ github.workflow }}-${{ github.ref }}` and `${{ github.head_ref || github.run_id }}`. https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency

## Canonical SQL and platforms (verified while solving `canonical-sql`)

All facts retrieved 2026-12-18. Vendor pages are hosted docs without a version tag, except DuckDB: `duckdb.org/docs/stable` is now 2.0, so the versioned 1.5 pages were read (the lock has DuckDB 1.5.x). Links in brackets are listed at the end of this section. "Inference" marks a conclusion that no source states. "Not documented" means the cited page does not say; the fix is a test vector run on the engine.

### sqlglot 30.40.0
Read in the installed wheel `sqlglot-30.40.0` (same version as `uv.lock`, sdist sha256 `89be7ff8…dc538`). Paths are the same in the repository at tag `v30.40.0`.
- Dialect names (`Dialects` enum, [sg-dialect]): `duckdb`, `databricks`, `fabric`, `snowflake`, `bigquery`, `clickhouse`; `tsql` and `spark` exist too. `fabric` is a dialect of its own: `class Fabric(TSQL)` [sg-fabric].
- What `fabric` changes compared with `tsql` [sg-fabric], [sg-fabric-gen], [sg-fabric-parse]:
  - Identifiers are case-sensitive (`NormalizationStrategy.CASE_SENSITIVE`). `TIMESTAMP` is a datetime type, where in T-SQL it means ROWVERSION.
  - Type mapping: TIMESTAMP, TIMESTAMPNTZ, TIMESTAMPTZ, DATETIME and SMALLDATETIME become `DATETIME2`; TINYINT becomes `SMALLINT`; NCHAR and NVARCHAR become `CHAR` and `VARCHAR`; JSON and XML become `VARCHAR(MAX)`; MONEY becomes `DECIMAL(19, 4)`. The precision of temporal types other than DATE is capped at 6 (default 6).
  - A cast to TIMESTAMPTZ inside `AT TIME ZONE` is written as `CAST(x AS DATETIMEOFFSET(n))`, and the result is wrapped in `CAST(... AS DATETIME2(n))`.
  - `CREATE TABLE`: VARCHAR or CHAR without a length becomes `VARCHAR(MAX)` when generated, and `(1)` when parsed. HAVING and QUALIFY can use select aliases.
- `:name` placeholders:
  - Parsing: the base parser builds `exp.Placeholder(this=<name text>)` when `:` comes before an identifier-like token (`PLACEHOLDER_PARSERS[TokenType.COLON]`, `COLON_PLACEHOLDER_TOKENS = ID_VAR_TOKENS`) [sg-parser]. Snowflake also accepts a number (`:1`) [sg-parse-sf].
  - Databricks and Snowflake set `COLON_IS_VARIANT_EXTRACT = True`, so `col:name` directly after a column is a JSON or VARIANT path, not a placeholder [sg-parse-dbx], [sg-parse-sf].
  - Generation: the base `placeholder_sql` writes `:name` (`NAMED_PLACEHOLDER_TOKEN = ":"`) [sg-gen]. Fabric, T-SQL, Snowflake and BigQuery do not override it; Databricks (Spark) overrides it only for `{name}` widgets [sg-gen-spark]. DuckDB writes `$name` only when `this` is an `Identifier`, and a parsed `:name` holds a string, so it stays `:name` [sg-gen-duckdb]. ClickHouse writes `{name: <kind>}` [sg-gen-ch].
  - Inference: a parsed `:name` comes out as `{name: }` on ClickHouse, which is not valid, and as `:name` on BigQuery, whose parameters use `@`. Replace placeholders with literals before generating (`exp.replace_placeholders(expr, **values)` [sg-builders]), as SPEC 7.1 already requires.
- `exp.Anonymous`: an unknown function name is parsed as `exp.Anonymous(this=name, expressions=args)` [sg-parser]. `anonymous_sql` writes the name and the generated arguments unchanged, apart from case [sg-gen]. Function names are upper-cased by default (`NORMALIZE_FUNCTIONS = "upper"`), but BigQuery and ClickHouse set `NORMALIZE_FUNCTIONS = False` and keep the case as written [sg-dialect].
- Canonical names that sqlglot already knows are parsed into typed nodes, with argument order and meaning taken from the read dialect, not passed through: `round` (`exp.Round`), `greatest`/`least`, `safe_divide` (`exp.SafeDivide`), `date_trunc` (`exp.DateTrunc`), `date_add` (`exp.DateAdd`), `date_diff`/`datediff` (`exp.DateDiff`), `week_of_year`/`weekofyear` (`exp.WeekOfYear`) [sg-exp]. No class exists for `to_local`, `to_utc`, `format_year_month`, `round_half_even`, `surrogate_key` or `date_trunc_week`, so these are parsed as `exp.Anonymous`. Inference: the harness has to translate them itself.

### round(x, n)
| Platform | Function | Ties on DECIMAL | Ties on floating point | Half to even |
| --- | --- | --- | --- | --- |
| duckdb | `round(v, s)` [duck-num] | not documented | not documented | `round_even(v, s)` = `roundbankers(v, s)` [duck-num] |
| databricks | `round(expr, targetScale)`: "HALF_UP"; `round(2.5, 0)` = 3, `round(2.25, 1)` = 2.3 [dbx-round] | away from zero | not documented | `bround` (HALF_EVEN) [dbx-bround] |
| fabric | `ROUND(x, length [, function])`; a non-zero third argument truncates [ms-round] | "rounding half away from zero"; `ROUND(-1.15, 1)` = -1.2 [ms-round] | the page makes no distinction; float in gives float out | none documented |
| snowflake | `ROUND(x [, scale [, mode]])`, default mode `HALF_AWAY_FROM_ZERO` [sf-round] | away from zero | "A floating point number might not round as expected"; a mode argument is not allowed for FLOAT [sf-round] | `ROUND(x, n, 'HALF_TO_EVEN')`, fixed-point types only |
| bigquery | `ROUND(X [, N [, rounding_mode]])`: "Rounds halfway cases away from zero" [bq-math] | away from zero | the same sentence, no float caveat; a mode argument on FLOAT64 is an error | `'ROUND_HALF_EVEN'`, NUMERIC and BIGNUMERIC only [bq-math] |
| clickhouse | `round(x[, N])` [ch-round] | away from zero | **banker's rounding (half to even)** | `roundBankers` [ch-round] |

Inference: the canonical vector `round(1.005, 2) = 1.01` holds only for DECIMAL input; for binary floating point the result depends on the stored value (Snowflake shows 1.005 as its example).

### date_trunc (month, ISO week)
| Platform | Function | Result type | Week start |
| --- | --- | --- | --- |
| duckdb | `date_trunc(part, x)` | "Always returns a TIMESTAMP, even when the input is a DATE" [duck-date] | not documented for `'week'` on the pages read |
| databricks | `date_trunc(unit, expr)`; `trunc(expr, unit)` | TIMESTAMP [dbx-date_trunc]; DATE [dbx-trunc] | WEEK = Monday (both) |
| fabric | `DATETRUNC(datepart, date)` | same type and scale as the input [ms-datetrunc] | `week` follows `@@DATEFIRST` (U.S. English default 7 = Sunday); `iso_week` = Monday [ms-datetrunc] |
| snowflake | `DATE_TRUNC(part, expr)` | same type as the input [sf-date_trunc] | follows `WEEK_START`; the default 0 truncates to Monday [sf-datetime-fns] |
| bigquery | `DATE_TRUNC(d, part)`, `DATETIME_TRUNC`, `TIMESTAMP_TRUNC(ts, part [, tz])` | same type as the first argument [bq-date] | `WEEK` = Sunday, `ISOWEEK` = Monday [bq-date]; TIMESTAMP_TRUNC truncates in UTC unless a zone is given [bq-ts] |
| clickhouse | `dateTrunc(unit, x)`, `toStartOfMonth`, `toMonday`, `toStartOfWeek(t, mode)` | Date or Date32 for year, quarter, month and week; `toStartOfMonth` and `toMonday` return Date [ch-date] | `toStartOfWeek` mode 0 (default) = Sunday, mode 1 = Monday; `dateTrunc('week')` start not stated in the passages read [ch-date] |

### hour_start
Retrieved 2026-12-25, for the physical type each typemap renders for `timestamp`. Docs only, not run on an engine.

| Platform | Function | Result type | Notes |
| --- | --- | --- | --- |
| duckdb | `date_trunc('hour', ts)`; the docs example gives `1992-09-20 20:00:00` [duck-ts] | TIMESTAMP: the page does not say, but the overload in the source at v1.5.6 is `(VARCHAR, TIMESTAMP) -> TIMESTAMP` [duck-src-trunc] | |
| databricks | `date_trunc('HOUR', expr)` takes "A `DATE`, `TIMESTAMP`, or `STRING`"; TIMESTAMP_NTZ is not listed [dbx-date_trunc] | TIMESTAMP [dbx-date_trunc] | see below: avoid it for TIMESTAMP_NTZ |
| fabric | `DATETRUNC(hour, x)`, applies to Warehouse in Microsoft Fabric [ms-datetrunc] | same type and fractional scale as the input, so datetime2(6) [ms-datetrunc] | |
| snowflake | `DATE_TRUNC('HOUR', x)` [sf-date_trunc] | "the same type as the input value" [sf-date_trunc]; inference: TIMESTAMP_NTZ, which the page does not name | |
| bigquery | `DATETIME_TRUNC(x, HOUR)` [bq-datetime] | "The same data type as the first argument", so DATETIME [bq-datetime] | the time zone argument exists only for TIMESTAMP input |
| clickhouse | `toStartOfHour(x)`, `dateTrunc('hour', x)` [ch-date] | DateTime or DateTime64, depending on a setting; see below | |

- databricks:
  - TIMESTAMP_NTZ is promoted to TIMESTAMP when a function takes only TIMESTAMP [dbx-type-rules]. Inference: `date_trunc` accepts a TIMESTAMP_NTZ through this promotion.
  - Casting back to TIMESTAMP_NTZ gives the local time in the session time zone; casting TIMESTAMP_NTZ to TIMESTAMP keeps the year to second fields [dbx-cast]. No page read says the round trip is safe, or what happens to a local time that a DST change skips. Inference: a UTC value inside the skipped hour of the session zone cannot keep its fields, so the result can be wrong by an hour. The round trip is safe only when the session zone has no such gap (for example UTC).
  - `timestampadd` and `timestampdiff` are documented for TIMESTAMP only, and `timestampadd` returns TIMESTAMP [dbx-tsadd], [dbx-tsdiff], so they do not avoid the session zone on paper. The `hour` page lists TIMESTAMP and TIME only [dbx-hour].
  - `extract(field FROM source)` lists TIMESTAMP_NTZ as a source and returns INTEGER for every field except SECOND [dbx-extract]. `make_timestamp_ntz(year, month, day, hour, min, sec)` returns TIMESTAMP_NTZ, for years 1 to 9999 [dbx-make_ntz]. Operations on TIMESTAMP_NTZ are "performed without taking any time zone into account" [dbx-ntz].
  - Inference: `make_timestamp_ntz(extract(YEAR FROM x), extract(MONTH FROM x), extract(DAY FROM x), extract(HOUR FROM x), 0, 0)` does not depend on the session zone. NULL input is not documented for `make_timestamp_ntz`; settle it with a vector.
  - Status: the TIMESTAMP_NTZ type itself is in **Public Preview**; precision 7 to 9 is Beta (DBR 19 and above) [dbx-ntz].
- clickhouse:
  - With `enable_extended_results_for_datetime_functions = 0` (the default) `toStartOfHour` returns DateTime for every argument type; with 1 it returns DateTime64 for DateTime64 input [ch-set-enable]. The `dateTrunc` page says only "DateTime64 or DateTime" for `hour` [ch-date].
  - DateTime covers 1970-01-01 00:00:00 to 2106-02-07 06:28:15 [ch-dt]; DateTime64 up to precision 7 covers years 0000 to 9999 [ch-dt64]. The settings page warns of wrong results outside 1970 to 2149 when the setting is 0 [ch-set-enable]; use the narrower DateTime range.
  - `toStartOfInterval(x, INTERVAL 1 HOUR)` keeps DateTime64 and its scale since 26.11 (setting `to_start_of_interval_preserves_argument_type`); earlier versions return DateTime for hours [ch-date].
  - Inference: `CAST(toStartOfHour(x) AS DateTime64(6, 'UTC'))` returns the rendered type under both values of the setting and is right for 1970 to 2106-02-07. The `toDateTime64` section does not list DateTime as an input type [ch-conv], so CAST is preferred; neither was run. From 26.11, `toStartOfInterval` has no such range limit.

### timestamp_add(unit, n, ts)
Retrieved 2026-12-25, for the physical type each typemap renders for `timestamp`, the units second, minute, hour and day, and an integer `n` that can be negative. Written for `hour`; the other units change only the name unless noted. Docs and source only, not run on an engine.

| Platform | Expression | Result type | NULL argument | Overflow |
| --- | --- | --- | --- | --- |
| duckdb | `ts + INTERVAL (n) HOUR`, "parentheses necessary for variable amounts" [duck-interval]; or `ts + to_hours(n)` with `to_seconds`, `to_minutes`, `to_days` [duck-interval-fn] | TIMESTAMP: the overload `(TIMESTAMP, INTERVAL) -> TIMESTAMP` in the source at v1.5.6 [duck-src-arith] | "usually returns `NULL`" [duck-null] | error: "Interval value %s hours out of range" [duck-src-interval], "Date out of range" [duck-src-ivadd] |
| databricks | `ts + make_dt_interval(0, n, 0, 0)`, arguments days, hours, mins, secs, each may be negative [dbx-make_dt], [dbx-plus]; or `timestampadd(HOUR, n, ts)` [dbx-tsadd] | `+`: "Otherwise, the result type matches `expr1`" [dbx-plus]; `timestampadd`: "A TIMESTAMP" [dbx-tsadd]. See below | `make_dt_interval` gives NULL [dbx-make_dt]; not stated for `+` and `timestampadd` | error; `+` wraps when `spark.sql.ansi.enabled` is false [dbx-plus], [dbx-tsadd] |
| fabric | `DATEADD(hour, n, ts)`, applies to Warehouse in Microsoft Fabric [ms-dateadd] | "returns the same data type" as the input; the examples keep the 7 fractional digits of a datetime2 [ms-dateadd] | not documented | error 517 for the date, 8115 for `n` outside bigint [ms-dateadd] |
| snowflake | `DATEADD(hour, n, ts)`, alias `TIMESTAMPADD` with the same arguments [sf-dateadd], [sf-tsadd] | "a timestamp" for a timestamp [sf-dateadd]; inference: TIMESTAMP_NTZ, which the page does not name for this case | not documented | not documented |
| bigquery | `DATETIME_ADD(ts, INTERVAL n HOUR)` [bq-datetime] | DATETIME [bq-datetime] | NULL, by the general rule for functions [bq-fn] | not documented for `DATETIME_ADD` |
| clickhouse | `addHours(ts, n)`, also `addSeconds`, `addMinutes`, `addDays` [ch-date] | the docs say "DateTime or DateTime64(3)" (`addDays`: DateTime64) [ch-date]; the source keeps the scale and zone of the input. See below | NULL, by the general rule for functions [ch-fn-null] | not documented for these functions; `addDate` says "the result is undefined" [ch-date] |

- A day is 24 hours on every one of these types, because none of them follows a clock change:
  - databricks: "Day-time intervals are strictly based on 86400s/day" [dbx-interval], and operations on TIMESTAMP_NTZ take no time zone into account [dbx-ntz].
  - fabric: datetime2 is not daylight saving aware and has no offset [ms-datetime2]. snowflake: operations on TIMESTAMP_NTZ take no time zone into account [sf-dt-types]. bigquery: DATETIME is "independent of time zone" [bq-types].
  - duckdb: an interval stores days apart from microseconds because "days can be 25 hours or 23 hours long" [duck-interval]. Inference: that matters for TIMESTAMPTZ only; on TIMESTAMP a day is 24 hours.
  - clickhouse: `addDays` works on the calendar of the column's zone, and the operators page shows that a day and 86400 seconds differ at a clock change in `Asia/Istanbul` [ch-ops]. Inference: with zone `UTC` (the typemap) they are equal; a DateTime64 in another zone would differ.
- databricks:
  - Neither page names TIMESTAMP_NTZ as an argument. If a function takes only TIMESTAMP, the value is promoted [dbx-type-rules], and the cast back goes through the session zone (see `hour_start`).
  - Apache Spark 4.1.0 keeps the type: `TimestampAdd` takes `(LongType, AnyTimestampType)`, returns the type of its timestamp and uses UTC for TIMESTAMP_NTZ; `TimestampAddInterval` (the `+`) does the same [spark-src-dt]. Its expected test output for `timestampadd(MINUTE, 58, ...)` on a TIMESTAMP_NTZ has the type `timestamp_ntz` [spark-test-ntz]. Inference: Databricks behaves the same; its docs do not say so for `timestampadd`.
  - Inference: the `+` form is the safer one on paper, because its page states the result type. Settle both with `typeof(...)` in a session zone that has clock changes.
  - The unit of `timestampadd` is a bare keyword; a quoted `'SECOND'` is a parse error in Spark 4.1.0 [spark-test-ntz].
  - `make_dt_interval` raises `INTERVAL_ARITHMETIC_OVERFLOW` for 2147483647 days [dbx-make_dt]; a day-time interval holds at most 106,751,991 days [dbx-interval].
- duckdb: at v1.5.6 `to_minutes` and `to_hours` take BIGINT, `to_seconds` takes DOUBLE (exact for integers up to 2^53), and `to_days` is stored as a 32-bit number of days [duck-src-interval]. An infinite timestamp stays infinite [duck-ts].
- fabric: `n` is a bigint on Fabric, and an int on SQL Server 2022 and earlier; a fraction is truncated. The datepart cannot be a variable. A string literal as `ts` returns `datetime`, not datetime2, so cast it first [ms-dateadd].
- snowflake: a negative `value` subtracts [sf-dateadd]. A DATE input returns a DATE for `day` and a TIMESTAMP_NTZ for smaller units [sf-dateadd]. How a non-integer value is handled is not documented. `INTERVAL '...'` constants take integers only, not an expression [sf-dt-types].
- bigquery: the step is an INT64 expression, and `INTERVAL -5 DAY` is an example of a negative one [bq-lex]. `TIMESTAMP_ADD` is the function for TIMESTAMP and is not the one for DATETIME [bq-ts].
- clickhouse:
  - `num` is `(U)Int*` or `Float*` [ch-date]. Inference: a negative Int is fine; no page read says so in words.
  - At v26.8.75.5-lts the result scale is `max(from_scale, target_scale.value_or(from_scale))` with the zone of the argument, and only milli-, micro- and nanosecond functions have a target scale [ch-src-add]. Inference: DateTime64(6, 'UTC') stays DateTime64(6, 'UTC'), so the "DateTime64(3)" of the docs is only an example. The test at the same tag shows it for scale 3 [ch-test-dt64].
  - Prefer these functions to `ts + toIntervalHour(n)`: the interval page calls the stored value "an unsigned integer value" [ch-interval], although `toIntervalHour` accepts Int types [ch-conv].

### week_of_year (ISO)
- duckdb: `week(x)` and `weekofyear(x)`: "ISO Week"; also `isoyear`, `yearweek` [duck-part].
- databricks: `weekofyear(x)` returns INTEGER: "A week is considered to start on a Monday and week 1 is the first week with >3 days" [dbx-weekofyear]. Inference: this is ISO 8601 numbering, although the page does not name it.
- fabric: `DATEPART(iso_week, x)` follows ISO 8601 (week of the Thursday). `DATEPART(week, x)` depends on `SET DATEFIRST`, and January 1 is always week 1 [ms-datepart].
- snowflake: `WEEKISO(x)` always follows ISO. `WEEK`/`WEEKOFYEAR` depend on `WEEK_START` and `WEEK_OF_YEAR_POLICY` (both default 0, "ISO-like") [sf-datetime-fns].
- bigquery: `EXTRACT(ISOWEEK FROM x)`, Monday start, ISO 8601 [bq-date].
- clickhouse: `toISOWeek(x)` = `toWeek(x, 3)`: Monday, 1 to 53, ISO 8601 [ch-date].

### to_local / to_utc
- duckdb [duck-tz]:
  - `timezone(tz, timestamptz)` returns a local TIMESTAMP. `timezone(tz, timestamp)` reads the naive value as local time in `tz` and returns TIMESTAMPTZ. `AT TIME ZONE` is sugar for these, and numeric zones are rejected.
  - Zones come from the built-in ICU extension; the page uses names such as `America/Denver` but never says "IANA".
  - DST gap: "adjusts the result forward to the next valid timestamp" (stated for interval arithmetic). Overlap: not documented.
  - Inference: `to_local(ts, tz)` = `timezone(tz, timezone('UTC', ts))` and `to_utc(ts, tz)` = `timezone('UTC', timezone(tz, ts))`.
- databricks:
  - `from_utc_timestamp(ts, tz)` and `to_utc_timestamp(ts, tz)` return TIMESTAMP. Zones link to the tz database list, and the examples also use `'GMT+1'` [dbx-from_utc], [dbx-to_utc].
  - `convert_timezone([sourceTz,] targetTz, ts)` works on and returns TIMESTAMP_NTZ (Databricks SQL, DBR 13.3 LTS+) [dbx-convert_tz].
  - TIMESTAMP is read in the session time zone; TIMESTAMP_NTZ uses no zone [dbx-types]. DST is not documented.
  - Inference: on TIMESTAMP_NTZ columns, `convert_timezone('UTC', tz, ts)` and `convert_timezone(tz, 'UTC', ts)` match the canonical semantics without depending on the session zone.
- fabric:
  - `x AT TIME ZONE '<name>'` returns datetimeoffset. A value without an offset is taken to be in the target zone [ms-attz].
  - Names are "in Windows standard format" (for example `Central European Standard Time`), listed by `sys.time_zone_info` and stored in the Windows registry. The docs mention no IANA names [ms-attz], [ms-tzinfo].
  - `sys.time_zone_info` applies to "Warehouse in Microsoft Fabric" and the SQL analytics endpoint [ms-tzinfo].
  - A datetimeoffset column cannot be created in Fabric, but the type can be used in expressions: `CAST(CAST(x AS DATETIMEOFFSET) AT TIME ZONE '...' AS DATETIME2)` [ms-dto], [ms-fabric-types].
  - DST gap: converted "with the offset after DST change" (02:01 becomes 03:01 +02:00). Overlap: "presented with the offset before the clock change". `AT TIME ZONE` is classed as nondeterministic [ms-attz].
  - Inference: `to_local` = `CAST((x AT TIME ZONE 'UTC') AT TIME ZONE '<windows>' AS DATETIME2(6))` and `to_utc` = `CAST((x AT TIME ZONE '<windows>') AT TIME ZONE 'UTC' AS DATETIME2(6))`. This needs a fixed IANA-to-Windows map; its source (for example CLDR `windowsZones.xml`) was not verified here.
- snowflake [sf-convert_tz]:
  - `CONVERT_TIMEZONE(src, tgt, ts_ntz)` returns TIMESTAMP_NTZ; `CONVERT_TIMEZONE(tgt, ts)` returns TIMESTAMP_TZ.
  - Zones are IANA names and links, case-sensitive; most abbreviations are rejected. DST is not documented.
  - Plain `TIMESTAMP` means TIMESTAMP_NTZ by default [sf-dt-types].
- bigquery:
  - `DATETIME(ts, tz)` returns a DATETIME (local civil time) [bq-datetime]; `TIMESTAMP(datetime, tz)` returns a TIMESTAMP (absolute instant) [bq-ts].
  - Zones are tz database names or `{+|-}H[H][:M[M]]` offsets [bq-types].
  - DST: a civil time in the skipped hour "is treated the same as if it were written an hour later"; one in the repeated hour "is treated as if it's the earlier instance" [bq-types].
- clickhouse:
  - DateTime64 stores ticks since the UTC epoch. The zone is column metadata, used only to display and parse, and a string inserted into a column is read in the column's zone [ch-dt64].
  - `toTimeZone(x, tz)`: "The internal value (number of unix seconds) of the data doesn't change" [ch-date].
  - None of the pages read describes a timestamp type without a time zone. DST is not documented.
  - Inference: a canonical naive local value must be modelled as a DateTime64 in zone `UTC` that holds the shifted wall-clock time. That needs an override.

### format_year_month ('YYYY-MM')
- duckdb: `strftime(x, format)` [duck-date]; the meaning of `%Y` and `%m` was not checked on that page.
- databricks: `date_format(x, 'yyyy-MM')`. `MM` is zero-padded and the number of `y` letters sets the minimum width [dbx-date_format], [dbx-pattern].
- fabric: `FORMAT(x, 'yyyy-MM')` uses a .NET format string and needs the CLR. It returns nvarchar, is nondeterministic, and returns NULL for an invalid format [ms-format]. A CONVERT style alternative was not verified.
- snowflake: `TO_CHAR(x, 'YYYY-MM')`; `YYYY` is a four-digit year and `MM` a two-digit month [sf-to_char], [sf-conv].
- bigquery: `FORMAT_DATE('%Y-%m', d)`, `FORMAT_DATETIME`, `FORMAT_TIMESTAMP` [bq-date], [bq-datetime]. `%Y` "removes leading zeros"; `%E4Y` keeps four digits; `%m` is 01-12 [bq-format].
- clickhouse: `formatDateTime(x, '%Y-%m')`; `%Y` is the year and `%m` is 01-12 [ch-date].

### date_add(unit, n, x) / date_diff(unit, a, b)
| Platform | date_add | date_diff |
| --- | --- | --- |
| duckdb | `date_add(date, interval)` returns a timestamp (DATE + 2 MONTH gives `1992-11-15 00:00:00`) [duck-date] | `date_diff(part, start, end)` counts **boundaries** ("number of part boundaries"); `date_sub(part, start, end)` counts whole units [duck-date] |
| databricks | `dateadd(unit, value, expr)` returns TIMESTAMP; month end is adjusted (2022-03-31 - 1 month = 2022-02-28) [dbx-dateadd] | `datediff(unit, start, end)` (= `timestampdiff`) counts **whole elapsed units**: `datediff(MONTH, '2021-02-28 12:00:00', '2021-03-28 11:59:59')` = 0 [dbx-datediff] |
| fabric | `DATEADD(datepart, number, date)` returns the input type; a missing day gives the last day of the month [ms-dateadd] | `DATEDIFF(datepart, start, end)` counts **boundaries**; int, overflow raises an error; `week` always starts on Sunday whatever `DATEFIRST` is; the datepart cannot be a variable or a quoted string [ms-datediff] |
| snowflake | `DATEADD(part, value, expr)`: DATE plus a day or larger unit returns DATE, smaller units return TIMESTAMP_NTZ; 2023-01-31 + 1 month = 2023-02-28 [sf-dateadd] | `DATEDIFF(part, start, end)` compares the part only (**boundaries**): month from 2015-12-31 to 2016-01-01 = 1 [sf-datediff] |
| bigquery | `DATE_ADD(d, INTERVAL n part)` clamps to the last day of the month [bq-date] | `DATE_DIFF(end, start, part)` takes the end **first** and counts **boundaries**; WEEK boundaries are Sundays [bq-date]; `DATETIME_DIFF` the same [bq-datetime] |
| clickhouse | `dateAdd(date, INTERVAL n unit)` is documented; a unit-first `date_add(unit, n, date)` form was not found in the passages read [ch-date] | `dateDiff(unit, start, end)` counts **boundaries**; `age(unit, start, end)` counts whole units [ch-date] |

### greatest / least with a NULL argument
- duckdb: the 1.5 docs only say "Selects the largest value" [duck-num]; NULL handling is not documented. An unofficial copy of the DuckDB docs on AWS says "ignoring NULL arguments" (https://docs.amazonaws.cn/athena/latest/ug/duckdb-functions-comparison.html). Settle it with a vector on DuckDB 1.5.6.
- databricks: "skipping null values" [dbx-greatest].
- fabric: "If one or more arguments aren't NULL, then NULL arguments are ignored"; all NULL gives NULL (SQL Server 2022+, Fabric Warehouse) [ms-greatest].
- snowflake: "If any argument is NULL, returns NULL" [sf-greatest]; `GREATEST_IGNORE_NULLS` / `LEAST_IGNORE_NULLS` skip NULLs [sf-greatest-in].
- bigquery: "If any argument is NULL, returns NULL"; any NaN gives NaN [bq-math].
- clickhouse: NULL arguments are ignored since 24.12; the setting `least_greatest_legacy_null_behavior` (default false) brings back NULL propagation [ch-cond].

### Division
- duckdb: integer / integer is floating point ("5 / 2 = 2.5"); `//` is integer division [duck-num]. Division by zero is not documented.
- databricks: DECIMAL / DECIMAL gives DECIMAL; every other case gives DOUBLE (`3 / 2` = 1.5). Division by zero raises `DIVIDE_BY_ZERO`, or returns NULL when `spark.sql.ansi.enabled` is false [dbx-slash]. The precision rule for DECIMAL results is not documented on the pages read; DECIMAL p is 1 to 38 [dbx-decimal].
- fabric: integer / integer "is an integer that has any fractional part of the result truncated" [ms-divide]. For decimal: precision `p1 - s1 + s2 + max(6, s1 + p2 + 1)`, scale `max(6, s1 + p2 + 1)`, capped at 38 with scale reduction [ms-precision]. Division by zero is not documented on these pages.
- snowflake: the result scale is the numerator's scale plus up to 6 digits, capped at 12, and the result is rounded (`2/7` = 0.285714) [sf-arith]; inference: `3/2` = 1.500000. `/` errors on division by zero, and `1/NULL` is NULL [sf-div0null].
- bigquery: INT64 / INT64 gives FLOAT64; NUMERIC / NUMERIC gives NUMERIC; "Divide by zero operations return an error" [bq-ops]; `DIV(x, y)` is integer division [bq-math].
- clickhouse: `/` gives Float64 for integer and float arguments unless `sql_compatible_division_for_integers = 1`. Float division by 0 gives inf or nan; Decimal division gives Decimal with scale `S = S1`, discarding digits without rounding, and throws on 0 [ch-arith], [ch-decimal].

### substring
Retrieved 2026-12-25, for `substring(string, start, length)` with start from 1 and length 0 or more. Every platform takes the arguments in this order. Docs only, not run on an engine.

| Platform | Function | Counts | Start past the end | NULL argument |
| --- | --- | --- | --- | --- |
| duckdb | `substring(s, start[, length])`, alias `substr` [duck-text] | characters [duck-text]; the tests at v1.5.6 count `ñ`, `₡` and `🦆` as one each [duck-test-sub8]. `substring_grapheme` counts grapheme clusters [duck-text] | empty: not in the docs, but in the tests at v1.5.6 [duck-test-sub] | NULL: same tests [duck-test-sub] |
| databricks | `substring(expr, pos[, len])` [dbx-substring] | characters for STRING, bytes for BINARY [dbx-substring] | not documented; Apache Spark 4.1.0 tests expect an empty string [spark-test-str] | not documented; the same Spark tests expect NULL [spark-test-str] |
| fabric | `SUBSTRING(expression, start[, length])`, applies to Warehouse in Microsoft Fabric [ms-substring] | characters for char and varchar [ms-substring]; see below for supplementary characters | "a zero-length expression is returned" [ms-substring] | NULL length gives NULL [ms-substring]; a NULL expression or start is not stated |
| snowflake | `SUBSTR` = `SUBSTRING(base, start[, length])` [sf-substr] | UTF-8 characters for VARCHAR, bytes for BINARY [sf-substr] | not stated for a positive start; inference: empty | "If any of the inputs are NULL, NULL is returned" [sf-substr] |
| bigquery | `SUBSTR(value, position[, length])`, alias `SUBSTRING` [bq-string] | characters for STRING, bytes for BYTES [bq-string] | "produces an empty substring" [bq-string] | NULL, by the general rule for functions [bq-fn] |
| clickhouse | `substringUTF8(s, offset[, length])` [ch-string] | **code points**; plain `substring` (aliases `substr`, `mid`, `byteSlice`) counts **bytes** [ch-string] | not stated; inference: empty | NULL, by the general rule for functions [ch-fn-null] |

- A length past the end gives what is there: stated for fabric [ms-substring], snowflake [sf-substr] and bigquery [bq-string]; "maximum length" on clickhouse [ch-string]; shown by the duckdb tests [duck-test-sub8]; not stated for databricks.
- A start below 1 differs, so the canonical function should reject a literal one. Start 0: counts as 1 on snowflake [sf-substr] and bigquery [bq-string]; gives an empty string on clickhouse [ch-string]; uses up one character of the length on fabric [ms-substring] and duckdb (`substr(s, 0, 5)` gives 4 characters) [duck-test-sub8]. A negative start counts from the end, except on fabric.
- A negative length is an error on fabric [ms-substring] and bigquery [bq-string], and gives an empty string on databricks [dbx-substring] and snowflake [sf-substr].
- fabric, characters above U+FFFF: `SUBSTRING` counts them as one with a supplementary-character-aware collation and "might split any surrogate pairs" without one; the SC flag cannot be applied to BIN2 collations [ms-collation]. A warehouse has `Latin1_General_100_BIN2_UTF8` (default) or `Latin1_General_100_CI_AS_KS_WS_SC_UTF8` [ms-fabric-coll]. The second has the SC flag. For the default one the docs do not settle the count, because the same page says UTF-8 is available only to collations that support supplementary characters. Settle it with an emoji vector on a warehouse; characters up to U+FFFF are not affected.
- clickhouse: `substringUTF8` assumes valid UTF-8; otherwise "the result is undefined" and no exception is thrown [ch-string].
- "Characters" means code points only where the page says so (clickhouse). For the others it is inference, except duckdb, where the tests show it for single code points.

### SHA-256 as hex
- duckdb: `sha256(string)` returns VARCHAR; the example is lowercase [duck-util].
- databricks: `sha2(expr, 256)` returns a STRING "hex string"; the example is lowercase [dbx-sha2].
- fabric: `HASHBYTES('SHA2_256', x)` returns varbinary (32 bytes for SHA2_256) [ms-hashbytes]. Converting to hex is not documented there; inference: `LOWER(CONVERT(VARCHAR(64), HASHBYTES(...), 2))` (not verified). Inference: varchar and nvarchar input give different hashes because the bytes differ.
- snowflake: `SHA2(msg, 256)` returns VARCHAR hex; the example is lowercase [sf-sha2].
- bigquery: `SHA256(x)` returns BYTES [bq-hash]; `TO_HEX` writes characters in "(0..9, a..f)" [bq-string].
- clickhouse: `SHA256(s)` returns FixedString(32); the docs example `HEX(SHA256('abc'))` prints **uppercase** [ch-hash]. Inference: `lower(hex(SHA256(x)))`.

### safe_divide (NULL when the divisor is 0)
- duckdb: no such function documented.
- databricks: `try_divide(a, b)` returns NULL when the divisor is 0; a NULL divisor is not documented on the page [dbx-try_divide].
- fabric: none documented. Inference: `a / NULLIF(b, 0)`, with a cast first because integer / integer truncates.
- snowflake: `DIV0` and `DIV0NULL` return **0**, not NULL [sf-div0null]. Inference: `a / NULLIF(b, 0)`.
- bigquery: `SAFE_DIVIDE(a, b)` returns NULL "if an error occurs, such as a division by zero error" [bq-math].
- clickhouse: `divideOrNull(a, b)` (since v25.5) returns NULL on division by zero [ch-arith].

### Physical types for ODCS logical types (non-reference platforms)
| ODCS | databricks | fabric | snowflake | bigquery | clickhouse |
| --- | --- | --- | --- | --- | --- |
| string | STRING [dbx-types] | `VARCHAR(n)` or `VARCHAR(MAX)` (16 MB); no NCHAR/NVARCHAR, use CHAR/VARCHAR with a UTF-8 collation [ms-fabric-types] | VARCHAR (= STRING, TEXT); default length 16777216, max 128 MB [sf-text] | STRING [bq-types] | String, FixedString [ch-types] |
| integer | BIGINT (also TINYINT, SMALLINT, INT) [dbx-types] | bigint, int, smallint; tinyint is unsupported, use smallint [ms-fabric-types] | NUMBER(38,0) (INT, INTEGER, BIGINT are synonyms) [sf-num] | INT64 [bq-types] | Int64 (Int8 to Int512) [ch-int] |
| number(p,s) | DECIMAL(p,s), p 1 to 38, default (10,0) [dbx-decimal] | decimal(p,s), max 38 [ms-precision] | NUMBER(p,s), max p 38, max s 37 [sf-num] | NUMERIC(P,S) with S ≤ 9 and P ≤ S + 29; BIGNUMERIC: about 76.8 digits, scale 38 [bq-types] | Decimal(P,S), P 1 to 153 (Decimal128 up to 38, Decimal256 up to 76) [ch-decimal] |
| boolean | BOOLEAN [dbx-types] | bit [ms-fabric-types] | BOOLEAN [sf-logical] | BOOL [bq-types] | Bool (stored as UInt8) [ch-bool] |
| date | DATE [dbx-types] | date [ms-fabric-types] | DATE [sf-dt-types] | DATE [bq-types] | Date, Date32 [ch-types] |
| timestamp without zone | TIMESTAMP_NTZ (DBR 13.3 LTS+; Delta feature `timestampNtz`) [dbx-ntz] | datetime2(n), n ≤ 6 [ms-fabric-types] | TIMESTAMP_NTZ (default for plain TIMESTAMP) [sf-dt-types] | DATETIME [bq-types] | none described; see to_local/to_utc [ch-dt64] |
| timestamp with zone | TIMESTAMP (session local zone) [dbx-types] | none for columns: datetimeoffset is not allowed in tables [ms-fabric-types] | TIMESTAMP_LTZ (stores UTC) or TIMESTAMP_TZ (stores only an offset) [sf-dt-types] | TIMESTAMP (absolute instant, microseconds) [bq-types] | DateTime64(p [, tz]): UTC epoch ticks, zone as metadata, p 0 to 9 [ch-dt64] |
| time | TIME(p), p 0 to 6: **Beta**, Databricks SQL and DBR 18 LTS+, Delta feature `timeType` [dbx-time] | time(n), n ≤ 6 [ms-fabric-types] | TIME(0..9) [sf-dt-types] | TIME [bq-types] | Time (seconds, range ±999:59:59; status not stated), Time64 [ch-time], [ch-types] |
| array | ARRAY<T> [dbx-types] | no type; JSON goes in varchar [ms-fabric-types]. Inference: store JSON text | ARRAY (VARIANT elements) or structured ARRAY(T), not for dynamic, hybrid or external tables [sf-semi], [sf-struct] | ARRAY<T>: no nested arrays; a query result with a NULL element is an error [bq-types] | Array(T) [ch-types] |
| object | STRUCT, MAP, VARIANT, OBJECT [dbx-types] | no type; "json: Use varchar" [ms-fabric-types] | OBJECT, VARIANT, structured OBJECT(...) or MAP [sf-semi], [sf-struct] | STRUCT, JSON [bq-types] | JSON (production-ready in 25.3), Tuple, Map [ch-json] |

Not verified here: the limits of parameterized `BIGNUMERIC(P,S)` in BigQuery (needed when a Fabric or Snowflake scale is above 9), the ranges of ClickHouse Date32 and Time64, and whether `dateTrunc('week')` in ClickHouse starts on Monday (see the follow-up below).

### Follow-up checks for overrides (2026-12-18)

#### IANA to Windows zone names (CLDR 49)
Source: `windowsZones.xml` at tag `release-49` (CLDR 49, published 2026-10-21; the file says `typeVersion="2021a"`) [cldr-win]. The map uses the first IANA name of a CLDR zone, so `Asia/Ho_Chi_Minh` and `Asia/Kolkata` do not appear in it. The aliases come from `common/bcp47/timezone.xml` at the same tag [cldr-bcp47]: `alias="Asia/Saigon Asia/Ho_Chi_Minh" iana="Asia/Ho_Chi_Minh"`, `alias="Asia/Calcutta Asia/Kolkata" iana="Asia/Kolkata"`, and the `utc` entry has `alias="Etc/UTC Etc/UCT Etc/Universal Etc/Zulu UCT UTC Universal Zulu"`.

| IANA name (as asked) | Name in windowsZones.xml | Windows name (`other`) | Territory rows |
| --- | --- | --- | --- |
| Asia/Ho_Chi_Minh, Asia/Saigon | Asia/Saigon | SE Asia Standard Time | VN |
| Asia/Bangkok | Asia/Bangkok | SE Asia Standard Time | 001, TH |
| Asia/Jakarta | Asia/Jakarta | SE Asia Standard Time | ID |
| Asia/Singapore | Asia/Singapore | Singapore Standard Time | 001, SG |
| Asia/Kuala_Lumpur | Asia/Kuala_Lumpur | Singapore Standard Time | MY |
| Asia/Manila | Asia/Manila | Singapore Standard Time | PH |
| Asia/Tokyo | Asia/Tokyo | Tokyo Standard Time | 001, JP |
| Asia/Shanghai | Asia/Shanghai | China Standard Time | 001, CN |
| Asia/Kolkata | Asia/Calcutta | India Standard Time | 001, IN |
| Australia/Sydney | Australia/Sydney | AUS Eastern Standard Time | 001, AU |
| Europe/London | Europe/London | GMT Standard Time | 001, GB |
| Europe/Berlin | Europe/Berlin | W. Europe Standard Time | 001, DE |
| Europe/Paris | Europe/Paris | Romance Standard Time | 001, FR |
| America/New_York | America/New_York | Eastern Standard Time | 001, US |
| America/Chicago | America/Chicago | Central Standard Time | 001, US |
| America/Los_Angeles | America/Los_Angeles | Pacific Standard Time | 001, US |
| UTC, Etc/UTC | Etc/UTC (the bare name `UTC` is not a `type` value) | UTC | 001, ZZ |

Inference: a harness map has to resolve aliases first (`Asia/Ho_Chi_Minh` to `Asia/Saigon`, `Asia/Kolkata` to `Asia/Calcutta`, `UTC` to `Etc/UTC`). Whether every Windows name above is listed by `sys.time_zone_info` in Fabric is not documented; query that view to settle it.

#### T-SQL / Fabric: `AT TIME ZONE`, `CONVERT` styles
- The zone argument is `time_zone_value`, typed `nvarchar(128)`. The Fabric syntax line has no quotes (`input_date AT TIME ZONE time_zone_value`), and the docs examples pass a variable (`AT TIME ZONE @CustomerTimeZone`, `AT TIME ZONE @TimeZone`) [ms-attz], [ms-dto]. A CASE or other general expression is not shown. Inference: any `nvarchar` expression is accepted; settle it with a compile test on Fabric.
- An unknown zone name: not documented on the AT TIME ZONE page [ms-attz]. Community reports, which are not official, say it raises an error and does not return NULL. Settle it on a Fabric endpoint.
- `CONVERT(varchar, <binary>, 2)`: "The characters `0x` aren't added to the left of the converted result for style 2". The docs example `CONVERT(CHAR(8), 0x4E616d65, 2)` returns `4E616D65`, in **uppercase** [ms-cast]. Inference: `LOWER(CONVERT(VARCHAR(64), HASHBYTES('SHA2_256', x), 2))` gives the canonical lowercase hex. CAST and CONVERT apply to Warehouse in Microsoft Fabric [ms-cast].
- Style 126 is ISO8601 `yyyy-MM-ddTHH:mm:ss.fff` (no spaces); style 23 is ISO8601 `yyyy-MM-dd`. The docs say "use an appropriate char or varchar data type length to truncate unwanted date parts" (stated for datetime and smalldatetime) [ms-cast]. Inference: `CONVERT(CHAR(7), x, 23)` or `CONVERT(CHAR(7), x, 126)` gives `YYYY-MM` for date and datetime2. Neither style is in the page's list of nondeterministic styles, unlike `FORMAT`, which is nondeterministic. Verify with a vector.

#### BigQuery: FORMAT_DATETIME on a DATE
- `FORMAT_DATETIME(format_string, datetime_expr)`, where `datetime_expr` is "A `DATETIME` value" [bq-datetime]. The section does not mention DATE.
- The coercion table lets DATE be coerced to DATETIME, and "GoogleSQL coerces the result type of an argument expression to another type if needed to match function signatures" [bq-conv]. Inference: `FORMAT_DATETIME('%Y-%m', d)` accepts a DATE. `FORMAT_DATE` takes a DATE directly [bq-date].

#### ClickHouse
- (a) `x AT TIME ZONE 'tz'`: no ClickHouse docs page found that documents it. The documented functions are `toTimeZone`, `toString(x, tz)` and `formatDateTime(x, fmt, tz)`. Not documented; settle it with sqlglot output plus a server test.
- (b) `toDateTime64('2025-01-01 00:00:00', 3, 'Asia/Istanbul')` returns `2025-01-01 00:00:00.000` of type `DateTime64(3, 'Asia/Istanbul')` [ch-conv]. The DateTime64 page says a string "is treated as being in column timezone" [ch-dt64]. Inference: the string is read as wall-clock time in `tz`.
- (c) `toTimeZone`: the example converts `2019-01-01 00:00:00` UTC and displays `2019-01-01 05:00:00` for Asia/Yekaterinburg [ch-date], so text output shows the local time of the new zone. `formatDateTime` takes an optional "Timezone name for the formatted time" [ch-date].
  - The knowledge base says `toTimeZone` and other functions that return DateTime "accept only a constant time zone" (otherwise `ILLEGAL_COLUMN`), while `toString(x, tz)` and `formatDateTime(x, fmt, tz)` accept a time zone that varies per row [ch-kb-tz].
  - It shows the pattern `toDateTime64(toString(x, tz), 0, 'UTC')`, passing `'UTC'` explicitly, to get local hours and dates. It also warns not to enable `allow_nonconst_timezone_arguments` [ch-kb-tz].
  - Inference: canonical `to_local(ts, tz)` = `toDateTime64(toString(ts, tz), 6, 'UTC')`. For `to_utc(ts, tz)`, read `toString(ts)` (which is in UTC) as wall-clock time in `tz` with `toDateTime64(<string>, 6, tz)` and then `toTimeZone(..., 'UTC')`.
- (d) `dateTrunc('week', x)`: the weekday is not stated [ch-date]. On the same page, `dateDiff` "assumes that weeks start on Monday", and `toStartOfInterval` with `WEEK` "assumes that weeks start on Monday" [ch-date]. Not documented for `dateTrunc`; use `toMonday(x)`, which is documented as Monday, or a vector.

#### Snowflake: DATE_TRUNC('WEEK') with the default WEEK_START
- Confirmed: with `WEEK_START` = 0 (the default), DATE_TRUNC "Truncates the input week to start on Monday" [sf-datetime-fns]. The example truncates DATE 2024-05-09 (a Thursday) to 2024-05-06 (a Monday) [sf-date_trunc].

[sg-dialect]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/dialects/dialect.py
[sg-fabric]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/dialects/fabric.py
[sg-fabric-gen]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/generators/fabric.py
[sg-fabric-parse]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/parsers/fabric.py
[sg-parser]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/parser.py
[sg-gen]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/generator.py
[sg-gen-duckdb]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/generators/duckdb.py
[sg-gen-ch]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/generators/clickhouse.py
[sg-gen-spark]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/generators/spark.py
[sg-parse-sf]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/parsers/snowflake.py
[sg-parse-dbx]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/parsers/databricks.py
[sg-builders]: https://github.com/tobymao/sqlglot/blob/v30.40.0/sqlglot/expressions/builders.py
[sg-exp]: https://github.com/tobymao/sqlglot/tree/v30.40.0/sqlglot/expressions
[duck-num]: https://duckdb.org/docs/1.5/sql/functions/numeric.html
[duck-date]: https://duckdb.org/docs/1.5/sql/functions/date.html
[duck-part]: https://duckdb.org/docs/1.5/sql/functions/datepart.html
[duck-tz]: https://duckdb.org/docs/1.5/sql/functions/timestamptz.html
[duck-util]: https://duckdb.org/docs/1.5/sql/functions/utility.html
[dbx-round]: https://docs.databricks.com/aws/en/sql/language-manual/functions/round
[dbx-bround]: https://docs.databricks.com/aws/en/sql/language-manual/functions/bround
[dbx-date_trunc]: https://docs.databricks.com/aws/en/sql/language-manual/functions/date_trunc
[dbx-trunc]: https://docs.databricks.com/aws/en/sql/language-manual/functions/trunc
[dbx-weekofyear]: https://docs.databricks.com/aws/en/sql/language-manual/functions/weekofyear
[dbx-from_utc]: https://docs.databricks.com/aws/en/sql/language-manual/functions/from_utc_timestamp
[dbx-to_utc]: https://docs.databricks.com/aws/en/sql/language-manual/functions/to_utc_timestamp
[dbx-convert_tz]: https://docs.databricks.com/aws/en/sql/language-manual/functions/convert_timezone
[dbx-date_format]: https://docs.databricks.com/aws/en/sql/language-manual/functions/date_format
[dbx-pattern]: https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-datetime-pattern
[dbx-dateadd]: https://docs.databricks.com/aws/en/sql/language-manual/functions/dateadd
[dbx-datediff]: https://docs.databricks.com/aws/en/sql/language-manual/functions/datediff3
[dbx-greatest]: https://docs.databricks.com/aws/en/sql/language-manual/functions/greatest
[dbx-slash]: https://docs.databricks.com/aws/en/sql/language-manual/functions/slashsign
[dbx-try_divide]: https://docs.databricks.com/aws/en/sql/language-manual/functions/try_divide
[dbx-sha2]: https://docs.databricks.com/aws/en/sql/language-manual/functions/sha2
[dbx-types]: https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-datatypes
[dbx-decimal]: https://docs.databricks.com/aws/en/sql/language-manual/data-types/decimal-type
[dbx-time]: https://docs.databricks.com/aws/en/sql/language-manual/data-types/time-type
[dbx-ntz]: https://docs.databricks.com/aws/en/sql/language-manual/data-types/timestamp-ntz-type
[ms-round]: https://learn.microsoft.com/en-us/sql/t-sql/functions/round-transact-sql
[ms-datetrunc]: https://learn.microsoft.com/en-us/sql/t-sql/functions/datetrunc-transact-sql
[ms-attz]: https://learn.microsoft.com/en-us/sql/t-sql/queries/at-time-zone-transact-sql
[ms-tzinfo]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-time-zone-info-transact-sql
[ms-dto]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/datetimeoffset-transact-sql
[ms-fabric-types]: https://learn.microsoft.com/en-us/fabric/data-warehouse/data-types
[ms-datediff]: https://learn.microsoft.com/en-us/sql/t-sql/functions/datediff-transact-sql
[ms-dateadd]: https://learn.microsoft.com/en-us/sql/t-sql/functions/dateadd-transact-sql
[ms-datepart]: https://learn.microsoft.com/en-us/sql/t-sql/functions/datepart-transact-sql
[ms-greatest]: https://learn.microsoft.com/en-us/sql/t-sql/functions/logical-functions-greatest-transact-sql
[ms-divide]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/divide-transact-sql
[ms-precision]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/precision-scale-and-length-transact-sql
[ms-hashbytes]: https://learn.microsoft.com/en-us/sql/t-sql/functions/hashbytes-transact-sql
[ms-format]: https://learn.microsoft.com/en-us/sql/t-sql/functions/format-transact-sql
[sf-round]: https://docs.snowflake.com/en/sql-reference/functions/round
[sf-date_trunc]: https://docs.snowflake.com/en/sql-reference/functions/date_trunc
[sf-datetime-fns]: https://docs.snowflake.com/en/sql-reference/functions-date-time
[sf-convert_tz]: https://docs.snowflake.com/en/sql-reference/functions/convert_timezone
[sf-datediff]: https://docs.snowflake.com/en/sql-reference/functions/datediff
[sf-dateadd]: https://docs.snowflake.com/en/sql-reference/functions/dateadd
[sf-greatest]: https://docs.snowflake.com/en/sql-reference/functions/greatest
[sf-greatest-in]: https://docs.snowflake.com/en/sql-reference/functions/greatest_ignore_nulls
[sf-arith]: https://docs.snowflake.com/en/sql-reference/operators-arithmetic
[sf-div0null]: https://docs.snowflake.com/en/sql-reference/functions/div0null
[sf-sha2]: https://docs.snowflake.com/en/sql-reference/functions/sha2
[sf-to_char]: https://docs.snowflake.com/en/sql-reference/functions/to_char
[sf-conv]: https://docs.snowflake.com/en/sql-reference/functions-conversion
[sf-dt-types]: https://docs.snowflake.com/en/sql-reference/data-types-datetime
[sf-num]: https://docs.snowflake.com/en/sql-reference/data-types-numeric
[sf-semi]: https://docs.snowflake.com/en/sql-reference/data-types-semistructured
[sf-struct]: https://docs.snowflake.com/en/sql-reference/data-types-structured
[sf-text]: https://docs.snowflake.com/en/sql-reference/data-types-text
[sf-logical]: https://docs.snowflake.com/en/sql-reference/data-types-logical
[bq-math]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/mathematical_functions
[bq-date]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/date_functions
[bq-datetime]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/datetime_functions
[bq-ts]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/timestamp_functions
[bq-hash]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/hash_functions
[bq-string]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/string_functions
[bq-ops]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/operators
[bq-types]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/data-types
[bq-format]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/format-elements
[ch-round]: https://clickhouse.com/docs/sql-reference/functions/rounding-functions
[ch-arith]: https://clickhouse.com/docs/sql-reference/functions/arithmetic-functions
[ch-cond]: https://clickhouse.com/docs/sql-reference/functions/conditional-functions
[ch-date]: https://clickhouse.com/docs/sql-reference/functions/date-time-functions
[ch-hash]: https://clickhouse.com/docs/sql-reference/functions/hash-functions
[ch-dt64]: https://clickhouse.com/docs/sql-reference/data-types/datetime64
[ch-decimal]: https://clickhouse.com/docs/sql-reference/data-types/decimal
[ch-time]: https://clickhouse.com/docs/sql-reference/data-types/time
[ch-json]: https://clickhouse.com/docs/sql-reference/data-types/newjson
[ch-bool]: https://clickhouse.com/docs/sql-reference/data-types/boolean
[ch-int]: https://clickhouse.com/docs/sql-reference/data-types/int-uint
[ch-types]: https://clickhouse.com/docs/sql-reference/data-types
[cldr-win]: https://raw.githubusercontent.com/unicode-org/cldr/release-49/common/supplemental/windowsZones.xml
[cldr-bcp47]: https://raw.githubusercontent.com/unicode-org/cldr/release-49/common/bcp47/timezone.xml
[ms-cast]: https://learn.microsoft.com/en-us/sql/t-sql/functions/cast-and-convert-transact-sql
[bq-conv]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/conversion_rules
[ch-conv]: https://clickhouse.com/docs/sql-reference/functions/type-conversion-functions
[ch-kb-tz]: https://clickhouse.com/docs/resources/support-center/knowledge-base/queries-sql/convert-timestamps-with-time-zone-from-column
[duck-ts]: https://duckdb.org/docs/1.5/sql/functions/timestamp.html
[duck-text]: https://duckdb.org/docs/1.5/sql/functions/text.html
[duck-src-trunc]: https://github.com/duckdb/duckdb/blob/v1.5.6/extension/core_functions/scalar/date/date_trunc.cpp
[duck-test-sub]: https://github.com/duckdb/duckdb/blob/v1.5.6/test/sql/function/string/test_substring.test
[duck-test-sub8]: https://github.com/duckdb/duckdb/blob/v1.5.6/test/sql/function/string/test_substring_utf8.test
[dbx-type-rules]: https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-datatype-rules
[dbx-cast]: https://docs.databricks.com/aws/en/sql/language-manual/functions/cast
[dbx-tsadd]: https://docs.databricks.com/aws/en/sql/language-manual/functions/timestampadd
[dbx-tsdiff]: https://docs.databricks.com/aws/en/sql/language-manual/functions/timestampdiff
[dbx-hour]: https://docs.databricks.com/aws/en/sql/language-manual/functions/hour
[dbx-extract]: https://docs.databricks.com/aws/en/sql/language-manual/functions/extract
[dbx-make_ntz]: https://docs.databricks.com/aws/en/sql/language-manual/functions/make_timestamp_ntz
[dbx-substring]: https://docs.databricks.com/aws/en/sql/language-manual/functions/substring
[spark-test-str]: https://github.com/apache/spark/blob/v4.1.0/sql/catalyst/src/test/scala/org/apache/spark/sql/catalyst/expressions/StringExpressionsSuite.scala
[ms-substring]: https://learn.microsoft.com/en-us/sql/t-sql/functions/substring-transact-sql
[ms-collation]: https://learn.microsoft.com/en-us/sql/relational-databases/collations/collation-and-unicode-support
[ms-fabric-coll]: https://learn.microsoft.com/en-us/fabric/data-warehouse/collation
[sf-substr]: https://docs.snowflake.com/en/sql-reference/functions/substr
[bq-fn]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/functions-reference
[ch-string]: https://clickhouse.com/docs/sql-reference/functions/string-functions
[ch-fn-null]: https://clickhouse.com/docs/sql-reference/functions/overview
[ch-dt]: https://clickhouse.com/docs/sql-reference/data-types/datetime
[ch-set-enable]: https://clickhouse.com/docs/reference/settings/session-settings/enable
[duck-interval]: https://duckdb.org/docs/1.5/sql/data_types/interval.html
[duck-interval-fn]: https://duckdb.org/docs/1.5/sql/functions/interval.html
[duck-null]: https://duckdb.org/docs/1.5/sql/data_types/nulls.html
[duck-src-arith]: https://github.com/duckdb/duckdb/blob/v1.5.6/src/function/scalar/operator/arithmetic.cpp
[duck-src-interval]: https://github.com/duckdb/duckdb/blob/v1.5.6/extension/core_functions/scalar/date/to_interval.cpp
[duck-src-ivadd]: https://github.com/duckdb/duckdb/blob/v1.5.6/src/common/types/interval.cpp
[dbx-plus]: https://docs.databricks.com/aws/en/sql/language-manual/functions/plussign
[dbx-make_dt]: https://docs.databricks.com/aws/en/sql/language-manual/functions/make_dt_interval
[dbx-interval]: https://docs.databricks.com/aws/en/sql/language-manual/data-types/interval-type
[spark-src-dt]: https://github.com/apache/spark/blob/v4.1.0/sql/catalyst/src/main/scala/org/apache/spark/sql/catalyst/expressions/datetimeExpressions.scala
[spark-test-ntz]: https://github.com/apache/spark/blob/v4.1.0/sql/core/src/test/resources/sql-tests/results/timestampNTZ/timestamp-ansi.sql.out
[ms-datetime2]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/datetime2-transact-sql
[sf-tsadd]: https://docs.snowflake.com/en/sql-reference/functions/timestampadd
[bq-lex]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/lexical
[ch-ops]: https://clickhouse.com/docs/sql-reference/operators
[ch-interval]: https://clickhouse.com/docs/sql-reference/data-types/special-data-types/interval
[ch-src-add]: https://github.com/ClickHouse/ClickHouse/blob/v26.8.75.5-lts/src/Functions/FunctionDateOrDateTimeAddInterval.h
[ch-test-dt64]: https://github.com/ClickHouse/ClickHouse/blob/v26.8.75.5-lts/tests/queries/0_stateless/00921_datetime64_compatibility_long.reference

## Synthetic legacy estate (verified while solving `legacy-estate`)

All facts retrieved 2026-12-18. Microsoft pages are hosted docs without a version tag. Links in brackets are listed at the end of this section. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say. The facts come from reading. What was run since: the T-SQL on SQL Server 2019 (15.0.4520.7), and all 8 workbooks opened by hand in LibreOffice 26.8 (no automated test). Nothing was opened in Excel yet.

### VBA project streams (MS-OVBA)
Integers are little-endian. Records are `u16 id, u32 size, data` unless noted.
- Storage tree: the root has the `VBA` storage and the `PROJECT` stream (required); `PROJECTwm` is optional [ovba-root]. `VBA` has `_VBA_PROJECT`, `dir` and one stream per module (required) [ovba-vba]. `__SRP_n` streams are optional and ignored on read [ovba-srp].
- `_VBA_PROJECT`: u16 `0x61CC`, u16 version `0xFFFF` on write, u8 `0x00`, 2 undefined bytes. A performance cache must not be written, so the stream is 7 bytes [ovba-vp]. The official example ends in `01 00`: `CC 61 FF FF 00 01 00` [ovba-vp-ex].
- `dir` is one compressed container: PROJECTINFORMATION, PROJECTREFERENCES, PROJECTMODULES, then u16 `0x0010` and u32 0 [ovba-dir].
- PROJECTINFORMATION, in this order [ovba-info]; every id, size and value is in the byte-level example [ovba-info-ex]:

  | Record | Id | Data |
  | --- | --- | --- |
  | SYSKIND | `0x0001` | u32: 0 Win16, 1 Win32, 2 Mac, 3 Win64 |
  | COMPATVERSION (optional) | `0x004A` | u32 [ovba-compat]; absent in the example |
  | LCID, LCIDINVOKE | `0x0002`, `0x0014` | u32 `0x409` each |
  | CODEPAGE | `0x0003` | u16 (size 2), example 1252 |
  | NAME | `0x0004` | MBCS, 1 to 128 bytes |
  | DOCSTRING | `0x0005` | MBCS, then u16 `0x0040`, u32 size, UTF-16 |
  | HELPFILEPATH | `0x0006` | MBCS, then u16 `0x003D`, u32 size, the same bytes |
  | HELPCONTEXT, LIBFLAGS | `0x0007`, `0x0008` | u32 each |
  | VERSION | `0x0009` | u32 **`4`**, u32 major, u16 minor: the size field says 4, but 6 bytes follow |
  | CONSTANTS (optional) | `0x000C` | MBCS, then u16 `0x003C`, u32 size, UTF-16 [ovba-const] |

- PROJECTREFERENCES: an array that ends where u16 `0x000F` starts [ovba-refs]. Whether it may be empty is not documented. A REFERENCE is an optional name record plus one of `0x002F`, `0x0033`, `0x000D`, `0x000E` [ovba-ref]. Name: `0x0016`, size, MBCS, u16 `0x003E`, size, UTF-16 [ovba-refname]. Registered library: `0x000D`, u32 total size, u32 libid size, libid, u32 0, u16 0 [ovba-refreg].
- PROJECTMODULES: `0x000F`, size 2, u16 count; cookie `0x0013`, size 2, `0xFFFF`; then the MODULE records [ovba-mods], [ovba-mods-ex].
- MODULE, in this order [ovba-mod]: name `0x0019`; optional Unicode name `0x0047`; stream name `0x001A` + `0x0032` (MBCS, UTF-16); doc string `0x001C` + `0x0048`; offset `0x0031` (u32); help context `0x001E` (u32); cookie `0x002C` (size 2, `0xFFFF`); type `0x0021` (standard module) or `0x0022` (document, class, designer) with u32 0 [ovba-modtype]; optional read-only and private records (ids not read); terminator u16 `0x002B`, u32 0. Each module needs its line in `PROJECT`.
- Module stream: `TextOffset` bytes of performance cache (ignored on read), then the compressed source in the project code page [ovba-modstream]. Inference: offset 0 means no cache.
- Source headers: `Attribute VB_Name = "ThisWorkbook"` followed by VB_Base, VB_GlobalNameSpace, VB_Creatable, VB_PredeclaredId, VB_Exposed, VB_TemplateDerived and VB_Customizable, with CRLF. VB_Base is `"0{00020819-0000-0000-C000-000000000046}"` for the workbook [ovba-twb-ex] and `"0{00020820-…}"` for a sheet [ovba-sheet-ex].
- `PROJECTwm`: per module a null-terminated MBCS name and a null-terminated UTF-16 name, then u16 0 [ovba-wm].

### VBA compression (MS-OVBA 2.4.1)
- Container: byte `0x01`, then chunks [ovba-container]. The input is cut every 4096 bytes; only the last piece may be shorter [ovba-dbuf].
- Chunk header, u16: bits 0 to 11 = whole chunk size (with header) minus 3, bits 12 to 14 = `0b011`, bit 15 = 1 compressed or 0 raw. A raw chunk must have size field 4095 [ovba-header].
- Compressed data: a flag byte, then up to 8 tokens, lowest bit first; 0 = literal byte, 1 = 2-byte copy token [ovba-tokens].
- Literals only is valid. Official vector for `abcdefghijklmnopqrstuv.` [ovba-nocomp]: `01 19 B0 00 61 62 63 64 65 66 67 68 00 69 6A 6B 6C 6D 6E 6F 70 00 71 72 73 74 75 76 2E`.
- Inference: literals only fits at most 3640 input bytes per chunk (3640 + 455 flag bytes = 4095; the limit is 4096). A full 4096-byte piece has to be raw (`FF 3F` + 4096 bytes) or use copy tokens.
- Copy token: `BitCount = max(ceil(log2(position in chunk)), 4)`, `LengthMask = 0xFFFF >> BitCount`, maximum length `LengthMask + 3` [ovba-cthelp]; token = `((offset - 1) << (16 - BitCount)) | (length - 3)` [ovba-ctpack].
- Not documented on the pages read: how a last piece shorter than 4096 bytes is padded when it has to be raw. Avoid the case with copy tokens.

### PROJECT stream and protection fields
- Text in the project code page. The official example [ovba-proj-ex], with CRLF, contains in order `ID="{GUID}"`, `Document=ThisWorkbook/&H00000000`, `Document=Sheet1/&H00000000`, `Package=`, `BaseClass=`, `HelpFile=`, `Name="VBAProject"`, `HelpContextID=`, `Description=`, `VersionCompatible32="393222000"`, `CMG=`, `DPB=`, `GC=`, an empty line, `[Host Extender Info]`, `&H00000001={3832D640-CF90-11CF-8E43-00A0C911005A};VBE;&H00000000`, an empty line, `[Workspace]`. A standard module is `Module=<name>` [ovba-pmod]. `Name` must equal the PROJECTNAME record [ovba-pname]. The workspace section is optional [ovba-pws].
- Encrypted values for an unprotected project: CMG = 4 bytes `00 00 00 00` [ovba-cmg]; DPB = one byte `00`, no password [ovba-dpb]; GC = one byte `FF`, visible [ovba-gc].
- Encryption [ovba-enc], all modulo 256: `VersionEnc = Seed ^ 2`; `ProjKey` = sum of the bytes of the project ID text; `ProjKeyEnc = Seed ^ ProjKey`. Start with `U1 = ProjKey`, `E1 = ProjKeyEnc`, `E2 = VersionEnc`. For `(Seed & 6) / 2` arbitrary bytes, then the u32 length, then the data: `enc = b ^ (E2 + U1)`, `E2 = E1`, `E1 = enc`, `U1 = b`. Write everything as hex.
- Checked by hand on the official example: the key sum includes the braces of the GUID (`0xDF` for `{917DED54-440B-4FD1-A5C1-74ACF261E600}`), and seed `07` gives the prefix `07 05 D8` of its CMG value.
- Not documented on the pages read: the required order and the optional set of the properties, the ABNF of the line ends.

### Compound file, version 3 (MS-CFB)
- Header, 512 bytes [cfb-header]: `00` signature `D0 CF 11 E0 A1 B1 1A E1`; `08` 16 zero bytes; `18` minor `0x003E`; `1A` major 3; `1C` `0xFFFE`; `1E` sector shift 9; `20` mini sector shift 6; `22` 6 zero bytes; `28` directory sector count 0; `2C` FAT sector count; `30` first directory sector; `34` 0; `38` `0x1000`; `3C` first mini FAT sector; `40` mini FAT sector count; `44` `0xFFFFFFFE`; `48` 0; `4C` DIFAT[109], unused entries `0xFFFFFFFF`. (Offsets in hex.) Worked example: [cfb-header-ex].
- Markers: DIFSECT `0xFFFFFFFC`, FATSECT `0xFFFFFFFD`, ENDOFCHAIN `0xFFFFFFFE`, FREESECT `0xFFFFFFFF` [cfb-markers].
- Sector n is at `(n + 1) * 512`. A FAT sector holds 128 u32 entries and marks itself FATSECT [cfb-fat]. No DIFAT sector is needed below 6.875 MB [cfb-difat].
- Streams below 4096 bytes go to the mini stream (64-byte sectors) [cfb-storage]. The mini stream is the chain of the root entry, the mini FAT is chained in the FAT [cfb-minifat].
- Directory entry, 128 bytes [cfb-dir]: name UTF-16 (64 bytes), u16 name length in bytes with the null, u8 type (0 unused, 1 storage, 2 stream, 5 root), u8 colour (0 red, 1 black), u32 left, right, child (`0xFFFFFFFF` = none), 16-byte CLSID, u32 state, u64 created, u64 modified, u32 start sector, u64 size.
- Siblings: the shorter name sorts first, equal lengths compare as uppercase UTF-16. Marking every node black is allowed, so a plain search tree is valid [cfb-tree].

### Macro-enabled workbook parts
- Workbook part content type `application/vnd.ms-excel.sheet.macroEnabled.main+xml` [offmacro-wb]. VBA part: content type `application/vnd.ms-office.vbaProject`, relationship `http://schemas.microsoft.com/office/2006/relationships/vbaProject` from the workbook part, at most one, with no relationships of its own [offmacro-vba]. The name `xl/vbaProject.bin` is a convention; the pages read do not state it.
- `workbookPr/@codeName` is the name of the workbook object for scripts, at most 31 characters [oi-wbcode]; `sheetPr/@codeName` is below 32 characters [oi-shcode]. No page read says with MUST that it equals the document module name. Inference: keep them equal.

### Power Query (MS-QDEFF)
- Custom XML part [qdeff-part] with root `<DataMashup xmlns="http://schemas.microsoft.com/DataMashup">base64</DataMashup>`, `sqmid` optional [qdeff-root]. The part name and the encoding of the outer XML are not documented on the pages read.
- Binary stream: u32 version 0, then four blocks of u32 length plus bytes: package parts, permissions, metadata, permission bindings [qdeff-stream]. The page does not state the byte order; the official example [qdeff-ex] decodes as little-endian.
- Package parts: an OPC zip with `/Config/Package.xml`, `/Formulas/Section1.m` and `[Content_Types].xml` [qdeff-pkg]. `Package.xml` has `Version`, `MinVersion` and `Culture` [qdeff-pkgxml]. `Section1.m` is `section Section1;` with `shared <name> = …;` members [qdeff-m].
- Permissions: XML with `CanEvaluateFuturePackages` false, `FirewallEnabled` true, `WorkbookGroupType` nil [qdeff-perm].
- Metadata: u32 version 0, u32 length plus XML, u32 length plus an OPC package (0 = absent) [qdeff-meta]. The XML holds one `AllFormulas` item and one `Formula` item per query (`Section1/<name>`) [qdeff-metaex]. Values have a type prefix: `l`, `f`, `s`, `c`, `d`.
- Permission bindings: a DPAPI-protected hash, or length 1 and one `00` byte [qdeff-bind]. Inference: the second form (`01 00 00 00 00`) is the only one that can be written off Windows.
- Conflict inside the spec: the schema declares target namespace `http://schemas.microsoft.com/DataMashup` for the metadata XML [qdeff-metaxsd], but the decoded example has no default namespace there (it has a UTF-8 BOM). Inference: write as the example, read both.

### Connections and query tables
- The only official connection string found is in an `.odc` example: `Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location=DimCustomer`, command `SELECT * FROM [DimCustomer]`, type SQL, name `Query - DimCustomer` [odcff-ex]. The variant that ends in `;Extended Properties=""` was found only in community answers.
- `connection`: `type` 5 is OLE DB; child `dbPr` has `connection`, `command`, `commandType` (default 2) [ox-conn]. Required: `id`, `refreshedVersion`, `dbPr/@connection`; for `queryTable`: `name`, `connectionId` [sml-xsd].
- Connections part: `…spreadsheetml.connections+xml`, relationship `…/relationships/connections` [sdk-conn]. Query table part: `…spreadsheetml.queryTable+xml`, relationship `…/relationships/queryTable` [sdk-qt].

### Pivot tables in SpreadsheetML
Content types start with `application/vnd.openxmlformats-officedocument.spreadsheetml.`, relationship types with `http://schemas.openxmlformats.org/officeDocument/2006/relationships/`.
- `pivotTable+xml` and `pivotTable` [sdk-pt]; `pivotCacheDefinition+xml` and `pivotCacheDefinition` [sdk-pcd]; `pivotCacheRecords+xml` and `pivotCacheRecords` [sdk-pcr]. Workbook to cache definition to records; worksheet to pivot table to cache definition [ox-pivot].
- `workbook/pivotCaches/pivotCache` needs `cacheId` and `r:id` [ox-pivotcache]. `pivotCaches` comes after `calcPr`, `oleSize` and `customWorkbookViews`, and before `extLst` [sml-xsd].
- `pivotTableDefinition` needs `name`, `cacheId`, `dataCaption` and the child `location` (`ref`, `firstHeaderRow`, `firstDataRow`, `firstDataCol`); the cache needs `cacheSource/@type` and `cacheFields`; `cacheField` needs `name`; `pageField` and `dataField` need `fld` [sml-xsd].
- Filters: `pageField/@fld` is the field index and `@item` the index of the one selected item [ox-pagefield]. `pivotField/@multipleItemSelectionAllowed` allows several items in a page field [ox-pivotfield]. `item/@h` = hidden and `item/@x` = index in the shared items [ox-item]. Inference: "exclude one category" is `multipleItemSelectionAllowed="1"` with `h="1"` on that item and no `pageField/@item`.

[sml-xsd] is a copy of the ECMA-376 schema kept by python-docx, read through a summary, not the ECMA download.

### SQL Server 2019 container
- Newest 2019 tag: `mcr.microsoft.com/mssql/server:2019-CU32-GDR14-ubuntu-20.04` [mcr-tags], digest `sha256:e3c2c8911e8f28802fc739927755be889bb28576442a639275f2cf6c4a3dce5e`, amd64, 2026-12-08; `2019-latest` had the same digest [mcr-digest].
- Runs only on x86-64 Linux hosts. Emulation (Rosetta 2, Prism, QEMU) is not "tested or supported". At least 2 GB of disk and 2 GB of RAM [ms-docker].
- Environment: `ACCEPT_EULA` (any value) and `MSSQL_SA_PASSWORD` are required; `SA_PASSWORD` is deprecated; `MSSQL_PID=Developer`; `MSSQL_COLLATION`; `MSSQL_MEMORY_LIMIT_MB` (default 80 % of memory) [ms-env]. Default collation `SQL_Latin1_General_CP1_CI_AS`. Password: at least 8 characters from 3 of 4 sets, otherwise the container stops [ms-docker].
- Developer edition is "licensed for use as a development and test system, not as a production server" [ms-2019-ed]. The EULA link in the environment page leads to a **preview** licence text [ms-eula], so the demo names the Developer edition terms for Linux instead, https://go.microsoft.com/fwlink/?linkid=857698 (`License_Dev_Linux.rtf`, redirect checked 2026-12-18).
- Tools: since 2019 CU 28 the image has `/opt/mssql-tools18/bin/sqlcmd` instead of `/opt/mssql-tools/bin` [ms-docker]. `-C` trusts the server certificate, `-No` makes encryption optional (the default is mandatory), `-b` returns 1 for errors above severity 10, `-Q` runs and exits [ms-sqlcmd].
- Readiness: the log says `SQL Server is now ready for client connections` in `/var/opt/mssql/log/errorlog` [ms-docker]. The pages read show no Docker HEALTHCHECK. An old example in the Microsoft repository polls `SELECT SUM(state) FROM sys.databases` until it is 0 [mssql-docker-cfg].

### BULK INSERT on Linux (SQL Server 2019)
- **`CODEPAGE`: "For SQL Server 2019 (15.x), only the `'RAW'` option is allowed" on Linux**, so `'65001'` cannot be used [ms-bulk]. `DATAFILETYPE = 'widechar'` loads UTF-16 files that start with `FF FE` [ms-widechar]. Whether it works with `FORMAT = 'CSV'` is not documented.
- `FORMAT = 'CSV'`, `FIELDQUOTE` (default `"`), `ROWTERMINATOR = '0x0a'`, `FIRSTROW` (1-based; "isn't intended to skip column headers", although the examples use 2), `MAXERRORS` default 10 [ms-bulk].
- On Linux before 2022 only **sysadmin** can run it [ms-bulk-linux]. The two pages disagree on the first 2022 and 2025 update that changes this; it does not affect 2019.
- An empty field loads the column default, or NULL with `KEEPNULLS` [ms-keepnulls]. A quoted empty string with `FORMAT = 'CSV'` is not documented.

### T-SQL decimal arithmetic
- A constant with a decimal point is numeric "using the minimum precision and scale necessary" [ms-decimal]. Inference: `1.1` is `numeric(2,1)`. An int operand counts as `decimal(10,0)` [ms-precision].
- Multiplication: precision `p1 + p2 + 1`, scale `s1 + s2`. Addition: scale `max(s1, s2)`, precision `max(s1, s2) + max(p1 - s1, p2 - s2) + 1`. Division: see "Division" above. Over 38 digits, `*` and `/` cut the scale: integral part below 32 gives `min(scale, 38 - integral)`; above 32 the scale stays if it is below 6 and becomes 6 if it is above 6 [ms-precision]. Integral part equal to 32 is not covered.
- `SUM(decimal(p,s))` is `decimal(38,s)`; SUM over int is int [ms-sum]. `AVG(decimal(p,s))` is `decimal(38,max(s,6))`; AVG over int is int [ms-avg]. `ROUND(decimal(p,s), n)` keeps `decimal(p,s)` and rounds half away from zero [ms-round]. Converting to a lower scale rounds [ms-decimal].
- Inference from the formulas: `decimal(18,2) / 1.1` is `decimal(23,6)`. `SUM(decimal(18,2)) / 1.1` computes to precision 43 and scale 6, so it is capped at `decimal(38,6)`.
- Not documented: whether the last digit of a decimal division is rounded or truncated. Measured on SQL Server 2019 (15.0.4520.7) on 2026-12-18: **truncated**. `CAST(2.00 AS decimal(18,2)) / 3` gives `.666666`, and `CAST(200 AS decimal(18,2)) / 1.1` gives `181.818181`. Converting to a lower scale rounds (`.67`).

### BIFF8 workbook stream (MS-XLS)
MS-XLS 12.2 (2025-08-19), retrieved 2026-12-18, one page per tag. Integers are little-endian, bit 0 is the lowest bit, `str8` is ShortXLUnicodeString and `str16` is XLUnicodeString. "Derived" marks bytes worked out by hand from the layouts. LibreOffice reads the file written from them. Record ids come from [xls-ids], which lists them in decimal.

**Stream and record order**
- The stream MUST be named `Workbook`: the globals substream, then one substream per sheet [xls-stream]. A record is u16 id, u16 size (0 to 8224, header not counted), data [xls-record]. Longer data continues in `Continue` records, 0x003C [xls-continue].
- Globals, required records in order [xls-globals]: BOF, InterfaceHdr, Mms, InterfaceEnd, WriteAccess, CodePage, DSF, RRTabId, WinProtect, Protect, Password, Prot4Rev, Prot4RevPass, Window1, Backup, HideObj, Date1904, CalcPrecision, RefreshAll, BookBool, Font, Format (8 to 218), XF (16 or more), Style, UsesELFs, BoundSheet8, Country, EOF. Optional ones used here sit between Country and EOF, in this order: SupBook, ExternSheet, RecalcId, SST with its Continue records.
- Worksheet, required records in order [xls-sheet] [xls-common]: BOF, Index, CalcMode, CalcCount, CalcRefMode, CalcIter, CalcDelta, CalcSaveRecalc, PrintRowCol, PrintGrid, GridSet, Guts, DefaultRowHeight, WsBool, Header, Footer, HCenter, VCenter, Setup, DefColWidth, ColInfo (0 to 255), Dimensions, cell table, Window2, EOF. The cell table is blocks of up to 32 rows: the Row records, then the cells, then DBCell. A String record directly follows its Formula.
- The CalcMode group is in each worksheet substream, not in the globals.
- **Not documented**: the smallest set that real Excel or a lenient reader accepts. The grammar above is the only defined minimum.

**Globals records**

| Record | Id | Data | Source |
| --- | --- | --- | --- |
| BOF | 0x0809 | 16 bytes: u16 0x0600; u16 type (0x0005 globals, 0x0010 worksheet); u16 build; u16 year (0x07CC or 0x07CD); u32 flags (bit 0 MUST be 1, bit 3 SHOULD be 1, bits 14-17 highest Excel version); u32 (bits 0-7 = 6, bits 8-11 last Excel version). Derived flags for Excel 2003: `09 C0 00 00 06 03 00 00` | [xls-bof] |
| InterfaceHdr, Mms, InterfaceEnd | 0x00E1, 0x00C1, 0x00E2 | u16 0x04B0; 2 zero bytes; no data | [xls-ifhdr] [xls-mms] [xls-ifend] |
| WriteAccess | 0x005C | 112 bytes: `str16` user name (54 characters or fewer), then filler. Two spaces mean no name | [xls-writeaccess] |
| CodePage | 0x0042 | u16 1200 | [xls-codepage] |
| DSF | 0x0161 | u16 0 | [xls-dsf] |
| RRTabId | 0x013D | one unique u16 per sheet, in BoundSheet8 order | [xls-rrtabid] |
| WinProtect, Protect, Password | 0x0019, 0x0012, 0x0013 | u16 0 each = not protected. All three MUST exist in the globals. In a sheet, Protect exists only if the sheet is protected | [xls-winprotect] [xls-protect] [xls-password] |
| Prot4Rev, Prot4RevPass | 0x01AF, 0x01BC | u16 0 each | [xls-prot4rev] [xls-prot4revpass] |
| Window1 | 0x003D | 18 bytes: i16 x, y, width, height (width and height at least 1); u16 flags (0x0038 = both scroll bars and the tabs); u16 active tab; u16 first tab; u16 selected tabs; u16 tab ratio (1000 or less) | [xls-window1] |
| Backup, HideObj | 0x0040, 0x008D | u16 0; u16 0 (show all) | [xls-backup] [xls-hideobj] |
| Date1904 | 0x0022 | u16 0 = 1900 system, serial 1 is 1900-01-01. Serial 60 is the non-existent 1900-02-29, so 1 March 1900 is 61 | [xls-date1904] |
| CalcPrecision | 0x000E | u16 **1** = full precision. 0 selects "precision as displayed" | [xls-calcprecision] |
| RefreshAll | 0x01B7 | u16 0, MUST be 0 unless the file is a template | [xls-refreshall] |
| BookBool | 0x00DA | u16, 0 is valid | [xls-bookbool] |
| Font | 0x0031 | u16 height in twips; u16 flags (bit 1 italic, bit 3 strike); u16 colour (0x7FFF allowed); u16 weight 400 or 700; u16 script; u8 underline; u8 family; u8 charset (0xA3 Vietnamese); u8 unused; `str8` name, whose flag byte MUST be 1 (UTF-16). The first four MUST exist; index 4 is never used, so the fifth record is index 5 | [xls-font] [xls-fontindex] |
| Format | 0x041E | u16 id (custom ids from 0x00A4); `str16` format code | [xls-format] |
| XF | 0x00E0 | 20 bytes, see below | [xls-xf] |
| Style | 0x0293 | Built-in: u16 (bits 0-11 XF index, bit 15 = 1), u8 style id, u8 level (0xFF). Derived for Normal: `00 80 00 FF`; that id 0 is Normal comes from an ECMA-376 list that was not opened | [xls-style] |
| UsesELFs | 0x0160 | u16 0 | [xls-useselfs] |
| BoundSheet8 | 0x0085 | u32 stream position of the sheet's BOF; u8 state (0 visible, 1 hidden, 2 very hidden); u8 type 0; `str8` name (1 to 31 characters) | [xls-boundsheet] |
| Country | 0x008C | u16 + u16 country codes: 1 United States, 84 Viet Nam | [xls-country] |
| SupBook (this workbook) | 0x01AE | 4 bytes: u16 sheet count, u16 0x0401 | [xls-supbook] |
| ExternSheet | 0x0017 | u16 count, then per entry u16 SupBook index, i16 first sheet, i16 last sheet (0-based BoundSheet8 index) | [xls-externsheet] [xls-xti] |
| RecalcId | 0x01C1 | 8 bytes: u16 449, u16 0, u32 engine id | [xls-recalcid] |
| SST | 0x00FC | i32 total references, i32 unique strings, then the strings: u16 length in characters, u8 flags (bit 0 = UTF-16, bits 2 and 3 = extra data, 0 here), characters | [xls-sst] [xls-richstr] |
| EOF | 0x000A | no data | [xls-eof] |

- XF data: u16 font; u16 format; u16 (bit 0 locked, bit 2 style XF, bits 4-15 parent, 0xFFF for a style XF); u32 alignment and, in bits 26-31 of a cell XF, the "attribute used" flags; u32 left, right, top, bottom borders (4 bits each) and colours; u32 colours and fill pattern (bits 26-31); u16 fill colours (derived default `C0 20`) [xls-cellxf] [xls-stylexf] [xls-icvxf]. Vertical alignment is bits 4-6 of the alignment field, and 0 is **top**, 2 is bottom [xls-valign]. Derived, font 0, format 0, bottom aligned: style XF `00 00 00 00 F5 FF 20 00 00 00 00 00 00 00 00 00 00 00 C0 20`; default cell XF the same with `01 00` in place of `F5 FF`.
- XF order: 0 is the Normal style, 1 to 14 are outline level styles, 15 is the default cell format; other cell formats come last. Cells use 15 or higher [xls-xfindex] [xls-ixfcell].
- `str8` is u8 length, u8 flag (bit 0 = UTF-16), characters [xls-str8]; `str16` has a u16 length [xls-str16]. With flag 0 each character is one byte, the low byte of its code.
- SST split: the fixed fields of one string stay in one record. If the characters are split, the Continue data starts with a new flag byte, and a UTF-16 character is never cut in half [xls-sst]. Below 8224 bytes no Continue is needed.

**Worksheet records**

| Record | Id | Data | Source |
| --- | --- | --- | --- |
| Index | 0x020B | u32 0; u32 first row with data; u32 last row + 1; u32 stream position of DefColWidth; u32 position of each DBCell. Wrong DBCell positions "can cause performance issues" | [xls-index] |
| CalcMode | 0x000D | u16: 0 manual, 1 automatic, 2 automatic except tables | [xls-calcmode] |
| CalcCount, CalcRefMode, CalcIter | 0x000C, 0x000F, 0x0011 | u16 1 to 32767; u16 1 = A1 style; u16 0 = no iteration | [xls-calccount] [xls-calcrefmode] [xls-calciter] |
| CalcDelta, CalcSaveRecalc | 0x0010, 0x005F | f64, 0 or more; u16 1 = recalculate before saving (manual mode only) | [xls-calcdelta] [xls-calcsaverecalc] |
| PrintRowCol, PrintGrid, GridSet | 0x002A, 0x002B, 0x0082 | u16 0; u16 0; u16 **1** (MUST). The PrintRowCol page describes both 0 and 1 as "not printed", which looks like an error | [xls-printrowcol] [xls-printgrid] [xls-gridset] |
| Guts | 0x0080 | 8 bytes, all 0 = no outline | [xls-guts] |
| DefaultRowHeight | 0x0225 | u16 flags 0; i16 height in twips (1 to 8179) | [xls-defrowheight] |
| WsBool | 0x0081 | u16: bit 0 show page breaks; bit 4 (dialog sheet) MUST be 0 here | [xls-wsbool] |
| Header, Footer | 0x0014, 0x0015 | `str16`; record size 0 when there is no text | [xls-header] [xls-footer] |
| HCenter, VCenter | 0x0083, 0x0084 | u16 0 each | [xls-hcenter] [xls-vcenter] |
| Setup | 0x00A1 | 34 bytes: u16 paper, scale, first page, fit width, fit height, flags, dpi, vertical dpi; f64 header margin; f64 footer margin (inches); u16 copies. Flag bit 2 = 1 (derived 0x0004) makes the paper, scale, dpi, copies and orientation fields ignored | [xls-setup] |
| DefColWidth | 0x0055 | u16 characters (255 or less) | [xls-defcolwidth] |
| ColInfo | 0x007D | 12 bytes: u16 first column, last column, width in 1/256 character, XF, flags (bit 0 hidden, bit 1 set by the user), unused | [xls-colinfo] |
| Dimensions | 0x0200 | 14 bytes: u32 first row, u32 last row + 1, u16 first column, u16 last column + 1, u16 0 | [xls-dimensions] |
| Row | 0x0208 | 16 bytes: u16 row, first column, last column + 1, height in twips, 0, unused; u8 flags (bit 5 hidden, bit 6 height set by hand, bit 7 has a format); u8 1; u16 XF | [xls-row] |
| LabelSst | 0x00FD | 10 bytes: u16 row, column, XF; u32 SST index | [xls-labelsst] |
| Number | 0x0203 | 14 bytes: u16 row, column, XF; f64 | [xls-number] |
| Formula | 0x0006 | 22 bytes and the tokens: u16 row, column, XF; 8-byte cached value; u16 flags (bit 0 = calculate at the next recalculation); u32 0; u16 token size; tokens | [xls-formula] [xls-cellformula] |
| String | 0x0207 | `str16` | [xls-string] |
| DBCell | 0x00D7 | u32 distance back to the first Row record; per row a u16: the first counts from the end of the first Row record to its first cell, the others from the previous row's first cell | [xls-dbcell] [xls-lookup] |
| Window2 | 0x023E | 18 bytes: u16 flags, top row, left column, grid colour (64 with the default flag), 0, 0, 0 (zoom, 0 = default), unused, 0. Derived flags: 0x06B6 for the active sheet, 0x00B6 for others | [xls-window2] |

- **Cached value of a formula** [xls-formulavalue]: an f64, or a special value when the last two bytes are `FF FF`. Byte 0 is then 0 text (a String record follows), 1 Boolean, 2 error, or **3 blank string**. So a cached `""` is `03 00 00 00 00 00 FF FF` and has no String record.
- **Recalculation**: Excel recalculates all formulas right after loading if the RecalcId engine id is lower than its own [xls-recalcid]. Not documented: what happens without RecalcId, and the id of each Excel version. `Uncalced` (0x005E) says that formulas were still waiting for a recalculation at saving, so leave it out when the cached values are right [xls-uncalced]. `ForceFullCalculation` (0x08A3) makes every calculation a full one [xls-forcefull].

**Formula tokens**
- The class is in bits 5-6 of the first byte: 0x2x reference, 0x4x value, 0x6x array [xls-ptgclass] [xls-ptg] [xls-rgce].
- `PtgRef` 0x24/44/64: u16 row, u16 column [xls-ptgref]. Column word: bits 0-13 column, bit 14 column relative, bit 15 row relative [xls-colrelu].
- `PtgArea3d` 0x3B/5B/7B: u16 ExternSheet entry, u16 first row, u16 last row, u16 first column, u16 last column [xls-ptgarea3d].
- `PtgStr` 0x17 `str8` [xls-ptgstr]; `PtgBool` 0x1D u8 [xls-ptgbool]; `PtgInt` 0x1E u16 [xls-ptgint]; `PtgNum` 0x1F f64 [xls-ptgnum]; `PtgMul` 0x05, `PtgDiv` 0x06, `PtgEq` 0x0B [xls-ptg].
- `PtgFuncVar` 0x22/42/62: u8 argument count, u16 function: IF is 1, VLOOKUP is 0x66 [xls-ptgfuncvar] [xls-ftab].
- `PtgAttrIf` `19 02` u16: size of the tokens after it up to and including the first `PtgAttrGoto` [xls-attrif]. `PtgAttrGoto` `19 08` u16: size of all tokens after it, minus 1 [xls-attrgoto].
- **IF**: the grammar has a form with `PtgAttrIf` and `PtgAttrGoto`, and also allows IF as a plain `PtgFuncVar` [xls-rgce] [xls-ftab]. So the jump tokens are not required. Which form Excel itself writes is not stated.
- Derived, row 2, ExternSheet entry 0. For another row change the row words.
  - `=E2*VLOOKUP(A2,'Ty gia'!$A$2:$B$7,2,FALSE)`, 31 bytes: `44 01 00 04 C0 | 44 01 00 00 C0 | 3B 00 00 01 00 06 00 00 00 01 00 | 1E 02 00 | 1D 00 | 42 04 66 00 | 05`
  - `=IF(G2=0,"",F2/G2)`, 39 bytes: `44 01 00 06 C0 | 1E 00 00 | 0B | 19 02 07 00 | 17 00 00 | 19 08 12 00 | 44 01 00 05 C0 | 44 01 00 06 C0 | 06 | 19 08 03 00 | 42 03 01 00`
  - The same IF without jump tokens, 27 bytes: `44 01 00 06 C0 | 1E 00 00 | 0B | 17 00 00 | 44 01 00 05 C0 | 44 01 00 06 C0 | 06 | 42 03 01 00`
- Official example with the same encoding: `SQRT(B5*2)` is `44 04 00 01 C0 1E 02 00 05 41 14 00` [xls-formula-ex].

[ovba-root]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/637d884f-1593-4456-9d2f-7378ba969c96
[ovba-vba]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/b693e0ba-489f-4ac8-ac9d-6387fb5779bb
[ovba-srp]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/170f52a0-4cd6-4729-b51a-d08155cbd213
[ovba-vp]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/ef7087ac-3974-4452-aab2-7dba2214d239
[ovba-vp-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/43531f35-2801-4cac-b6da-88dc975056da
[ovba-dir]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/3d07f2c3-dee0-4ae3-b91f-3e32b789c534
[ovba-info]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/5abef063-3661-46dd-ba80-8cb507afdb1d
[ovba-info-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/c9a212b9-ceb8-4805-8a7a-212556985b12
[ovba-compat]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/ed5d7ede-5d7d-4645-bba3-ddfd9bdc76ed
[ovba-const]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/042a3b56-56bc-4897-bcb1-4138e05b996e
[ovba-refs]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/1cf3c0b7-71ca-41cb-83f8-6360181512e2
[ovba-ref]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/2e06f06a-90ca-465f-b3fc-3e17c64dc491
[ovba-refname]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/135dd749-c217-4d73-8549-b54e52e89945
[ovba-refreg]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/6c39388e-96f5-4b93-b90a-ae625a063fcf
[ovba-mods]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/93ec5c79-b87f-4f5b-95d8-c6ac12e09ec5
[ovba-mods-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/b024408e-b5f1-4923-b411-a38ee5b4b2af
[ovba-mod]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/f6475ef5-0436-47c6-b31f-ea8f23810dc6
[ovba-modtype]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/23c0f42e-2c9b-4688-8fab-bbeaec2b7203
[ovba-modstream]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/c66b58a6-f8ba-4141-9382-0612abce9926
[ovba-twb-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/1075ecf1-679a-4a19-b68d-1fb97e859e9b
[ovba-sheet-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/ca44af28-96d5-4c6f-9ec6-61e2cfe81d64
[ovba-wm]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/c458f2e6-f2cc-4c2d-96c7-91a3e63f2fe1
[ovba-container]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/546208ab-f2c1-42af-962c-e4c920890c8b
[ovba-dbuf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/ec9b2c7b-c68e-4246-8d68-7eef2458180b
[ovba-header]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/ec1bc788-27de-47d9-8db4-6be2b5cff52b
[ovba-tokens]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/de5c80af-ac75-42ab-a0d2-a21173f49c9a
[ovba-nocomp]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/515cce92-0cbb-4588-b273-1d93ec583ba6
[ovba-cthelp]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/220bde4c-02b5-41ef-9f9a-8608718ce913
[ovba-ctpack]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/dfda3c57-8415-47ac-abb9-918cb63af6b4
[ovba-proj-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/dfd72140-85a6-4f25-8a17-70a89c00db8c
[ovba-pmod]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/570bc7e4-4a30-434c-b1e1-20ccde0024ac
[ovba-pname]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/d8912a96-7735-4083-8b00-d9eb7112f195
[ovba-pws]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/8be329b1-7b79-4485-a3c8-8ad37e70df1e
[ovba-cmg]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/55e770e2-e1a4-4d1c-a8a4-dcfca27d6663
[ovba-dpb]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/79685426-30fe-43cd-9cbf-7f161c3de7d8
[ovba-gc]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/690c96e8-e862-497f-bb7d-5eacf4dc742a
[ovba-enc]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/1ad481e0-7df4-4cac-a9a4-9c29a1340123
[cfb-header]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/05060311-bfce-4b12-874d-71fd4ce63aea
[cfb-header-ex]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/68530324-9d3d-4441-9ea9-66a2c8f79567
[cfb-markers]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/9d33df18-7aee-4065-9121-4eabe41c29d4
[cfb-fat]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/30e1013a-a0ff-4404-9ccf-d75d835ff404
[cfb-difat]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/0afa4e43-b18f-432a-9917-4f276eca7a73
[cfb-minifat]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/c5d235f7-b73c-4ec5-bf8d-5c08306cd023
[cfb-storage]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/b37413bb-f3ef-4adc-b18e-29bddd62c26e
[cfb-dir]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/60fe8611-66c3-496b-b70d-a504c94c9ace
[cfb-tree]: https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/d30e462c-5f8a-435b-9c4c-cc0b9ea89956
[offmacro-wb]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-offmacro2/fa1f6007-088f-4f54-ba65-83b5a9d635a6
[offmacro-vba]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-offmacro2/1527aa6b-c091-435f-86b3-1413abe8f8f4
[oi-wbcode]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/a251e7c6-7b8a-4e2f-b284-025f9f09ba3e
[oi-shcode]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/e2b7325c-9129-47e1-abc7-3cc75ca1e2d8
[qdeff-part]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/24d92eb5-86e8-4a67-b924-107266f6c6c9
[qdeff-root]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/41c5ab1e-6fcc-4355-9543-3125b01bed19
[qdeff-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/53987872-d68d-4d8b-8790-d3f78ebc3392
[qdeff-stream]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/22557f6d-7c29-4554-8fe4-7b7a54ac7a2b
[qdeff-pkg]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/a4c2d0b9-9a9d-452d-8802-d68339374d57
[qdeff-pkgxml]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/972646b1-4132-485e-8758-b8cd6a5eea7f
[qdeff-m]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/31e4aedb-e1ae-4ade-948c-1d377184fd52
[qdeff-perm]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/6b44b8dd-3f8b-4a50-b428-ba4f91581592
[qdeff-meta]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/778afc2c-02b2-4d91-aa30-52a6067b8cb9
[qdeff-metaxsd]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/aef664f7-e00b-4683-9724-0dec509dc658
[qdeff-metaex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/9b66d6df-c786-4469-973a-2dbfd76fffd4
[qdeff-bind]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-qdeff/d0959ba8-ac8d-4bee-bb58-9a869d7b226a
[odcff-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-odcff/051e93e5-88e2-4574-9792-e3f8c3a41064
[ox-conn]: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.connection?view=openxml-3.0.1
[ox-pivot]: https://learn.microsoft.com/en-us/office/open-xml/spreadsheet/working-with-pivottables
[ox-pivotcache]: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.pivotcache?view=openxml-3.0.1
[ox-pagefield]: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.pagefield?view=openxml-3.0.1
[ox-pivotfield]: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.pivotfield?view=openxml-3.0.1
[ox-item]: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.item?view=openxml-3.0.1
[sml-xsd]: https://raw.githubusercontent.com/python-openxml/python-docx/master/ref/xsd/sml.xsd
[sdk-conn]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/ConnectionsPart.json
[sdk-qt]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/QueryTablePart.json
[sdk-pt]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/PivotTablePart.json
[sdk-pcd]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/PivotTableCacheDefinitionPart.json
[sdk-pcr]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/PivotTableCacheRecordsPart.json
[mcr-tags]: https://mcr.microsoft.com/v2/mssql/server/tags/list
[mcr-digest]: https://mcr.microsoft.com/api/v1/catalog/mssql/server/tags?reg=mar
[ms-docker]: https://learn.microsoft.com/en-us/sql/linux/install-upgrade/quickstart-install-docker?view=sql-server-ver17
[ms-env]: https://learn.microsoft.com/en-us/sql/linux/configure/environment-variables?view=sql-server-ver17
[ms-2019-ed]: https://learn.microsoft.com/en-us/sql/sql-server/editions-and-components-of-sql-server-2019
[ms-eula]: https://go.microsoft.com/fwlink/?LinkId=746388
[ms-sqlcmd]: https://learn.microsoft.com/en-us/sql/tools/sqlcmd/sqlcmd-utility
[mssql-docker-cfg]: https://raw.githubusercontent.com/microsoft/mssql-docker/master/linux/preview/examples/mssql-customize/configure-db.sh
[ms-bulk]: https://learn.microsoft.com/en-us/sql/t-sql/statements/bulk-insert-transact-sql?view=sql-server-ver17
[ms-bulk-linux]: https://learn.microsoft.com/en-us/sql/linux/security/bulk-operations?view=sql-server-ver17
[ms-widechar]: https://learn.microsoft.com/en-us/sql/relational-databases/import-export/use-unicode-character-format-to-import-or-export-data-sql-server
[ms-keepnulls]: https://learn.microsoft.com/en-us/sql/relational-databases/import-export/keep-nulls-or-use-default-values-during-bulk-import-sql-server?view=sql-server-ver17
[ms-decimal]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/decimal-and-numeric-transact-sql
[ms-sum]: https://learn.microsoft.com/en-us/sql/t-sql/functions/sum-transact-sql
[ms-avg]: https://learn.microsoft.com/en-us/sql/t-sql/functions/avg-transact-sql
[xls-ids]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/7d9326d6-691a-4fa1-8dce-42082f38e943
[xls-stream]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/f682f4b0-8c6b-444e-83f8-52d156f1e8ba
[xls-record]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/170e90ce-87d7-4758-9331-dcf14cd72388
[xls-continue]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/999fae21-d3d9-42e8-8290-639782460c67
[xls-globals]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/ca4c1748-8729-4a93-abb9-4602b3a01fb1
[xls-sheet]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/f41c06f2-9057-49a1-8c3f-a4a4d211fc56
[xls-common]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/a1b3d8b4-7442-41fd-9c57-bbd2a6394082
[xls-bof]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/4d6a3d1e-d7c5-405f-bbae-d01e9cb79366
[xls-ifhdr]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/38ca272e-f4b9-44a5-9469-29f7a18ab3e2
[xls-mms]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/1ab827b8-bfc3-4404-bd0d-b933c34802e2
[xls-ifend]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/d0142973-c4e5-4e6e-8b92-998cb2bd3013
[xls-writeaccess]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/231de348-d93c-4be3-a12b-a19173a45d69
[xls-codepage]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/03651cf7-1926-4356-b42b-a378938975e5
[xls-dsf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/638f5c45-2742-4681-9304-c9e2e46a52a9
[xls-rrtabid]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/e1b235b2-c955-4d38-b7ad-fab84d93d4bc
[xls-winprotect]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/e2fe0d8d-6b97-4223-b267-df0eddd8ee7d
[xls-protect]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/b32708d5-35d2-4005-9488-abbfc319ae1f
[xls-password]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/1d0e4db7-cc6a-4143-b72c-27d972f72f05
[xls-prot4rev]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/0e300242-0575-45f3-b3e0-df888710697a
[xls-prot4revpass]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/7ea7d419-fec1-4f92-95bb-ad6e3b3582c6
[xls-window1]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/5e7b0663-0af0-4ff5-83fb-b3c42a7ed54f
[xls-backup]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/8ab3b52b-ae5f-473f-834b-0e65c36b0462
[xls-hideobj]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/8107b973-334c-41a7-86db-fe32fd929fce
[xls-date1904]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/4a5e900a-0eb0-4355-8fc1-81aab8f46e8b
[xls-calcprecision]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/102f9376-fbe8-471f-8ede-844d6078e857
[xls-refreshall]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/d3c2f340-c49d-427c-8b46-0a7e2c044aeb
[xls-bookbool]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/088a5950-1c45-44a3-9c47-939e1c6af485
[xls-font]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/291a910c-cb69-4799-875e-a201845d4fd1
[xls-fontindex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/b3413c2b-ca5b-4988-86be-ab44bfe9e4d3
[xls-format]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/300280fd-e4fe-4675-a924-4d383af48d3b
[xls-xf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/993d15c4-ec04-43e9-ba36-594dfb336c6d
[xls-cellxf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/671c8577-901f-4215-9ebf-6f5890e5896d
[xls-stylexf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/38cad019-5977-49bf-a55a-6e2e9feaca74
[xls-icvxf]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/6502ad1b-0918-4ee7-9034-10a968f39dad
[xls-valign]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/1e9eb7d3-0cd8-42a3-af1e-f523105a5e93
[xls-xfindex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/0b683865-eeee-4621-a3d8-b18d20a2afd9
[xls-ixfcell]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/f9bc4767-4570-4f60-9a8e-6fd3f32ddf3b
[xls-style]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/13bec5eb-e6ec-4dc1-9235-0e7f9e5426a1
[xls-useselfs]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/53f1e0af-a1c8-431d-ae85-96a279417432
[xls-boundsheet]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/b9ec509a-235d-424e-871d-f8e721106501
[xls-country]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/440b4cc6-215f-439a-af5b-f1b666c1af78
[xls-supbook]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/31ed3738-e4ff-4b60-804c-ac49ac1ee6c0
[xls-externsheet]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/475df8d4-a3be-47a5-9a01-4ec828059f43
[xls-xti]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/5adbad90-093d-4bc6-acc1-b662270bc0d7
[xls-recalcid]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/95ba561a-69a6-4661-a8dd-e03305bbff3f
[xls-sst]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/b6231b92-d32e-4626-badd-c3310a672bab
[xls-richstr]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/173d9f51-e5d3-43da-8de2-be7f22e119b9
[xls-str8]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/05162858-0ca9-44cb-bb07-a720928f63f8
[xls-str16]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/36ca6de7-be16-48bc-aa5e-3eaf4942f671
[xls-eof]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/012176fe-5802-423b-9135-78e22642456b
[xls-index]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/67c20922-0427-4c2d-96cc-2267d3f09e8c
[xls-calcmode]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/792088e4-c3b4-4020-8ff8-37ed95e82a34
[xls-calccount]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/e141e17f-650d-4a1d-a846-cbafe9d2d891
[xls-calcrefmode]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/ba6ce09d-4996-4a87-a540-5ab0740c1428
[xls-calciter]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/c2e725ae-7d9d-40e9-b9fd-7af1b3cc3ed9
[xls-calcdelta]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/2ce1588b-2670-4a20-a81e-100fe2473254
[xls-calcsaverecalc]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/04568ab3-9e16-4df0-9082-1dea52f2149c
[xls-printrowcol]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/6fd25fc4-1487-42b0-a208-2be11ea3b0e5
[xls-printgrid]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/9b085462-c1fd-4a64-8afa-0a81b31039d9
[xls-gridset]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/6026846d-f9f3-4a1a-92a1-9930808ea6d7
[xls-guts]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/13b8e6ce-7463-4501-9bd3-287b04d1b54a
[xls-defrowheight]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/407c7fd6-d378-4901-8c79-432bfe38cef9
[xls-wsbool]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/ccbd73f9-ff1d-4069-be31-13d16c074ec4
[xls-header]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/b64cf6b8-9472-4f97-9a69-d839f0fa1089
[xls-footer]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/10606f3c-5e9b-4e7d-8bd9-7a28489fea4d
[xls-hcenter]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/fd61eeaf-f759-4245-8020-5232dc61e69e
[xls-vcenter]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/320e7b0b-8c6f-46ac-8e7e-35947f0d16f7
[xls-setup]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/23642d03-de0e-4a7f-94da-c2e594020bf2
[xls-defcolwidth]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/30dc2bcb-4f99-43a3-a745-fbc54b5b8161
[xls-colinfo]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/2c339a18-0819-4221-9c5d-3e9cf304224b
[xls-dimensions]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/5fd3837c-9f3d-4952-8a85-ad93ddb37ced
[xls-row]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/4aab09eb-49ed-4d01-a3b1-1d726247d3c2
[xls-labelsst]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/3f52609d-816f-44a7-aad1-e0fe2abccebd
[xls-number]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/a40c74c6-3df4-4e81-9a43-85521cc92c0a
[xls-formula]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/8e3c6978-6c9f-4915-a826-07613204b244
[xls-cellformula]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/7dd67f0a-671d-4905-b87b-4cc07295e442
[xls-formulavalue]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/39a0757a-c7bb-4e85-b144-3e7837b059d7
[xls-string]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/504b6cfc-d57b-4296-92f4-ceefc0a2ca9b
[xls-dbcell]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/e08dc762-bf8a-457c-b3ba-39055bff423a
[xls-lookup]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/24bbaffd-ab88-489e-983f-3c400c8a8559
[xls-window2]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/80576ec8-e7f0-4c99-90a7-d850587bc97b
[xls-uncalced]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/2bcabcfa-1054-4ae2-ab3c-63a021ae0a14
[xls-forcefull]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/4c925b9a-6860-4b4d-8acf-ba02e1146302
[xls-ptg]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/9310c3bb-d73f-4db0-8342-28e1e0fcb68f
[xls-rgce]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/6cdf7d38-d08c-4e56-bd2f-6c82b8da752e
[xls-ptgclass]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/80d504ba-eb5d-4a0f-a5da-3dcc792dd78e
[xls-ptgref]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/fc7c380b-d793-4219-a897-e47e13c4e055
[xls-colrelu]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/6e5eed10-5b77-43d6-8dd0-37345f8654ad
[xls-ptgarea3d]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/869033ad-6304-4b9a-b2ba-1e7794ae345a
[xls-ptgstr]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/87c2a057-705c-4473-a168-6d5fac4a9eba
[xls-ptgbool]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/d59e28db-4d6f-4c86-bcc9-c8a783e352ec
[xls-ptgint]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/508ecf18-3b81-4628-95b3-7a9d2a295bca
[xls-ptgnum]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/40e69183-2cd3-4051-87ba-2f3ccb82bcfa
[xls-ptgfuncvar]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/5d105171-6b73-4f40-a7cd-6bf2aae15e83
[xls-ftab]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/00b5dd7d-51ca-4938-b7b7-483fe0e5933b
[xls-attrif]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/d81e5fb4-3004-409a-9a31-1a60662d9e59
[xls-attrgoto]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/081e17b9-02a6-4e78-ad28-09538f35a312
[xls-formula-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/bccb00ac-67a1-490a-9f0b-5ce59978eb9a

## SQL Server catalog, usage and typing (2026-12-20)

All facts retrieved 2026-12-20 for `legacy-sql-extraction`, from documentation, except the part "Measured on SQL Server 2019". Scope is SQL Server 2017 and 2019; "2019+" marks a difference. The Microsoft Learn pages are the current ones (default view SQL Server 2025), which state version limits in the text. Links in brackets are listed at the end of this section or in an earlier one. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say.

### Catalog views

| View | Columns the extractor can use |
|---|---|
| `sys.objects` [sq-objects] | `name` sysname, `object_id` int, `schema_id` int, `parent_object_id` int, `type` char(2), `type_desc` nvarchar(60), `create_date` datetime, `modify_date` datetime, `is_ms_shipped` bit |
| `sys.schemas` [sq-schemas] | `name` sysname, `schema_id` int, `principal_id` int |
| `sys.sql_modules` [sq-modules] | `object_id` int, `definition` nvarchar(max), `uses_ansi_nulls`, `uses_quoted_identifier`, `is_schema_bound`, `uses_database_collation`, `is_recompiled`, `null_on_null_input` bit, `execute_as_principal_id` int, `uses_native_compilation` bit. 2019+ only: `is_inlineable`, `inline_type` bit |
| `sys.parameters` [sq-parameters] | `object_id` int, `name` sysname, `parameter_id` int, `system_type_id` tinyint, `user_type_id` int, `max_length` smallint, `precision` tinyint, `scale` tinyint, `is_output` bit, `is_cursor_ref` bit, `has_default_value` bit, `default_value` sql_variant, `is_readonly` bit, `is_nullable` bit |
| `sys.columns` [sq-columns] | `object_id` int, `name` sysname, `column_id` int, `system_type_id` tinyint, `user_type_id` int, `max_length` smallint, `precision` tinyint, `scale` tinyint, `collation_name` sysname, `is_nullable`, `is_identity`, `is_computed` bit |
| `sys.types` [sq-types] | `name` sysname, `system_type_id` tinyint, `user_type_id` int, `schema_id` int, `max_length` smallint, `precision` tinyint, `scale` tinyint, `is_nullable`, `is_user_defined`, `is_assembly_type`, `is_table_type` bit |
| `sys.sql_expression_dependencies` [sq-deps] | `referencing_id` int, `referencing_minor_id` int, `referencing_class` tinyint, `is_schema_bound_reference` bit, `referenced_class` tinyint, `referenced_server_name`, `referenced_database_name`, `referenced_schema_name`, `referenced_entity_name` sysname, `referenced_id` int, `referenced_minor_id` int, `is_caller_dependent`, `is_ambiguous` bit |

- `sys.objects.type`: `V` view, `P` SQL procedure, `FN` SQL scalar function, `IF` inline table function, `TF` multi-statement table function, `FS` CLR scalar, `FT` CLR table function, `PC` CLR procedure, `U` user table, `SN` synonym, `TR` trigger, `X` extended procedure. `modify_date` also changes when an index on the table or view is created or altered [sq-objects].
- `sys.sql_modules` has no row for CLR objects (`FS`, `FT`, `PC`). `definition` is NULL for an encrypted module. `sp_rename` does not change the name inside `definition` [sq-modules].
- `max_length` is in **bytes** (nvarchar(50) is 100); -1 means a max type or xml [sq-parameters] [sq-columns].
- `parameter_id = 0` is the return value of a scalar function, with an empty name. `has_default_value` is **always 0 for T-SQL objects**: read the default from `definition` [sq-parameters]. CREATE PROCEDURE confirms it: the default is recorded only for CLR procedures [sq-createproc].
- Join on `user_type_id`, which is unique in the database [sq-types].
- `referenced_id` is NULL for cross-database and cross-server references, for missing objects and for caller-dependent references. `referenced_server_name` is filled for four-part names, `referenced_database_name` for three- and four-part names, `referenced_schema_name` only when written [sq-deps].
- Not tracked: temporary tables and procedures, system objects, CLR procedures and functions as the referencing side, numbered procedures above 1. Only names in persisted SQL expressions are tracked [sq-deps]. Inference: objects used only in dynamic SQL are missing.
- **Permission on `sys.sql_expression_dependencies`: VIEW DEFINITION on the database and SELECT on the view; SELECT is granted by default only to `db_owner`** [sq-deps].

### Usage: DMVs and Query Store

| Object | Columns | Permission on 2017 and 2019 |
|---|---|---|
| `sys.dm_exec_procedure_stats` [sq-procstats] | `database_id`, `object_id` int, `type` char(2) (`P`, `PC`, `X`), `sql_handle`, `plan_handle`, `cached_time`, `last_execution_time` datetime, `execution_count` bigint | VIEW SERVER STATE |
| `sys.dm_exec_query_stats` [sq-querystats] | `sql_handle`, `statement_start_offset`, `statement_end_offset` int (bytes), `plan_handle`, `creation_time`, `last_execution_time` datetime, `execution_count` bigint, `query_hash` | VIEW SERVER STATE |
| `sys.dm_exec_function_stats` [sq-funcstats] | same shape as procedure stats, type `FN` | VIEW SERVER STATE |
| `sys.dm_exec_sql_text(handle)` [sq-sqltext] | `dbid` smallint, `objectid` int, `number` smallint, `encrypted` bit, `text` nvarchar(max) | VIEW SERVER STATE |
| `sys.dm_os_sys_info` [sq-sysinfo] | `sqlserver_start_time` datetime, local time of the last start | VIEW SERVER STATE |
| `sys.database_query_store_options` [sq-qsopt] | `actual_state` smallint, `actual_state_desc` (`OFF`, `READ_ONLY`, `READ_WRITE`, `ERROR`), `readonly_reason` int, `stale_query_threshold_days` bigint, `query_capture_mode_desc` | VIEW DATABASE STATE |
| `sys.query_store_query` [sq-qsquery] | `query_id`, `query_text_id`, `object_id` bigint (0 = ad hoc), `is_internal_query` bit, `last_execution_time` datetimeoffset | VIEW DATABASE STATE |
| `sys.query_store_query_text` [sq-qstext] | `query_text_id` bigint, `query_sql_text` nvarchar(max), `is_part_of_encrypted_module` bit | **VIEW SERVER STATE, according to its page** |
| `sys.query_store_plan` [sq-qsplan] | `plan_id`, `query_id` bigint, `last_execution_time` datetimeoffset | VIEW DATABASE STATE |
| `sys.query_store_runtime_stats` [sq-qsstats] | `plan_id`, `runtime_stats_interval_id` bigint, `execution_type` tinyint, `first_execution_time`, `last_execution_time` datetimeoffset, `count_executions` bigint | VIEW DATABASE STATE |

- The counts live only as long as the plan is cached: the row disappears when the plan is evicted, and `execution_count` counts since the last compile. One object can have several rows, so aggregate. A restart is the outer limit, not the only one [sq-procstats] [sq-querystats]. Inference: a DMV count is a lower bound.
- `sys.dm_exec_function_stats` has no table functions and no scalar functions that were inlined (Scalar UDF Inlining, 2019+) [sq-funcstats].
- `objectid` from `sys.dm_exec_sql_text` is NULL for ad hoc and prepared SQL; `text` is NULL when encrypted [sq-sqltext].
- `count_executions` is per interval; sum over intervals and plans. `execution_type`: 0 regular, 3 aborted, 4 exception [sq-qsstats].
- Query Store is **off by default on 2016, 2017 and 2019** (on for new databases from 2022) and cannot be used for `master` or `tempdb`. Turn on: `ALTER DATABASE <db> SET QUERY_STORE = ON (OPERATION_MODE = READ_WRITE);` [sq-qs]. Retention defaults to 30 days (`STALE_QUERY_THRESHOLD_DAYS`), maximum size to 100 MB up to 2017 and 1 GB from 2019; when full it becomes READ_ONLY with `readonly_reason` 65536 [sq-qsopt].
- **Executions of a view**: no statistics view for views was found. Query Store says that the optimizer expands non-indexed views, so "only the underlying tables remain" [sq-qsquery]. Inference: the only evidence is the view name in the statement text (`sys.dm_exec_sql_text`, `sys.query_store_query_text`).

### SQL Agent (`msdb`)

| Table | Columns |
|---|---|
| `dbo.sysjobs` [sq-jobs] | `job_id` uniqueidentifier, `name` sysname, `enabled` tinyint, `description` nvarchar(512), `start_step_id` int, `owner_sid` varbinary(85), `date_created`, `date_modified` datetime |
| `dbo.sysjobsteps` [sq-jobsteps] | `job_id`, `step_id` int, `step_name` sysname, `subsystem` nvarchar(40), `command` nvarchar(max), `database_name` sysname, `last_run_outcome`, `last_run_date`, `last_run_time` int |
| `dbo.sysjobschedules` [sq-jobsched] | `schedule_id` int, `job_id`, `next_run_date`, `next_run_time` int; refreshed every 20 minutes |
| `dbo.sysschedules` [sq-sched] | `schedule_id` int, `name` sysname, `enabled` int, `freq_type`, `freq_interval`, `freq_subday_type`, `freq_subday_interval`, `freq_relative_interval`, `freq_recurrence_factor`, `active_start_date`, `active_end_date`, `active_start_time`, `active_end_time` int |
| `dbo.sysjobhistory` [sq-jobhist] | `instance_id` int, `job_id`, `step_id` int, `run_status` int, `run_date`, `run_time`, `run_duration` int, `message` nvarchar(4000) |

- Dates are int `yyyymmdd`, times and durations int `hhmmss`. `run_status`: 0 failed, 1 succeeded, 2 retry, 3 canceled, 4 in progress [sq-jobhist]. `last_run_outcome`: 0, 1, 2, 3 the same, 5 unknown [sq-jobsteps].
- `freq_type`: 1 once, 4 daily, 8 weekly, 16 monthly, 32 monthly relative, 64 at Agent start, 128 idle. For weekly, `freq_interval` is a bit mask: 1 Sunday, 2 Monday, 4 Tuesday, 8 Wednesday, 16 Thursday, 32 Friday, 64 Saturday. `freq_subday_type`: 1 at the time, 2 seconds, 4 minutes, 8 hours [sq-sched].
- `SQLAgentReaderRole` sees the list, properties and history of all jobs. It includes `SQLAgentUserRole`, so it **can also create, change, run and delete its own jobs and use proxies granted to that role: it is not read-only** [sq-agentroles]. SELECT on the `msdb` tables or on `sysjobs_view` through the role is **not documented**. The documented read path is `sp_help_job` [sq-helpjob] and `sp_help_jobstep` (needs `@job_id` or `@job_name`) [sq-helpjobstep].
- Create a job, in `msdb`: `dbo.sp_add_job @job_name`, `dbo.sp_add_jobstep @job_name, @step_name, @subsystem = N'TSQL', @command, @database_name`, `dbo.sp_add_schedule @schedule_name, @freq_type, @freq_interval, @active_start_time`, `dbo.sp_attach_schedule @job_name, @schedule_name`, `dbo.sp_add_jobserver @job_name` (`@server_name` defaults to the local server) [sq-linuxjob] [sq-addjob] [sq-addjobserver].
- Defaults of `sp_add_jobstep`: `@subsystem` `TSQL`; `@database_name` NULL, which means `master`; `@on_success_action` 1 (quit with success, so a job of several steps needs 3 = next step); `@on_fail_action` 2. Brackets are not allowed in `@database_name` [sq-addjobstep].
- On Linux the Agent ships with `mssql-server` (since 2017 CU4) and is disabled by default [sq-linuxagent]; in a container `MSSQL_AGENT_ENABLED=true` enables it [ms-env]. With `Agent XPs` 0 the Agent extended procedures are not available [sq-agentxps].
- **Not documented, tested on 2026-12-20** (2019 container, Agent disabled): `sp_add_job`, `sp_add_jobstep`, `sp_add_schedule`, `sp_attach_schedule`, `sp_add_jobserver` and `sp_delete_job` work while the Agent is stopped. `GRANT SELECT` on `sysjobs`, `sysjobsteps`, `sysjobschedules` and `sysschedules` is enough to read the jobs.
- Tested on the same day: with the default capture mode the Query Store did not record a query that ran once or twice; with `QUERY_CAPTURE_MODE = ALL` it did. `CONNECT ANY DATABASE`, `VIEW ANY DEFINITION` and `VIEW SERVER STATE` are enough for definitions, the execution DMVs and the Query Store views.

### Without permission

Texts from the error list [sq-errors]. The table for 2017 was read in full; the later tables on the page show the same values.

| Error | Severity | Text |
|---|---|---|
| 102 | 15 | `Incorrect syntax near '%.*ls'.` |
| 208 | 16 | `Invalid object name '%.*ls'.` |
| 229 | 14 | `The %ls permission was denied on the object '%.*ls', database '%.*ls', schema '%.*ls'.` (230 is the column version) |
| 262 | 16 | `%ls permission denied in database '%.*ls'.` |
| 297 | 16 | `The user does not have permission to perform this action.` |
| 300 | 14 | `%ls permission was denied on object '%.*ls', database '%.*ls'.` |
| 916 | 14 | `The server principal "%.*ls" is not able to access the database "%.*ls" under the current security context.` [sq-916] |

- Not documented, tested on 2026-12-20 on 2019: a login without rights gets 300 from the execution DMVs, 262 from the Query Store views (no VIEW DATABASE STATE) and 229 from the `msdb` tables.
- **Catalog views do not raise an error: they return fewer rows or none, and a definition is NULL** without VIEW DEFINITION [sq-metavis]. So an empty result is not proof that nothing exists, and a NULL `definition` means either encrypted or no permission.
- Metadata visibility does not apply to the SQL Agent tables and their `sp_help` procedures [sq-metavis]. Inference: a missing SELECT there raises 229.

### First result set

- `sp_describe_first_result_set @tsql, @params, @browse_information_mode` (0, 1 or 2) returns, among others: `is_hidden` bit, `column_ordinal` int, `name` sysname, `is_nullable` bit, `system_type_id` int, `system_type_name` nvarchar(256) (with length, precision and scale), `max_length` smallint, `precision`, `scale` tinyint, `collation_name`, `is_identity_column`, `is_computed_column`. It has no error columns: it raises the error [sq-describe].
- `sys.dm_exec_describe_first_result_set(@tsql, @params, @include_browse_information)` returns the same columns plus `error_number`, `error_severity`, `error_state` int, `error_message` nvarchar(4096), `error_type` int, `error_type_desc` nvarchar(60): 1 MISC, 2 SYNTAX, 3 CONFLICTING_RESULTS, 4 DYNAMIC_SQL, 5 CLR_PROCEDURE, 6 CLR_TRIGGER, 7 EXTENDED_PROCEDURE, 8 UNDECLARED_PARAMETER, 9 RECURSION, 10 TEMPORARY_TABLE, 11 UNSUPPORTED_STATEMENT, 12 OBJECT_TYPE_NOT_SUPPORTED, 13 OBJECT_DOES_NOT_EXIST [sq-describedmf].
- `sys.dm_exec_describe_first_result_set_for_object(@object_id, @include_browse_information)` accepts only T-SQL procedures and triggers [sq-describeobj].
- Static analysis: the statement is not run. Only the **first** result set is described. It fails for temporary tables, non-literal dynamic SQL, and branches whose first result sets differ in column count or type. `EXECUTE (@sql) WITH RESULT SETS (...)` works. No rows means no result set [sq-describe].
- `is_nullable = 1` also means "could not be determined"; `name` is NULL when it cannot be determined [sq-describe].
- Permission: permission to execute the `@tsql` argument [sq-describe]. Tested on 2026-12-20: without it the function returns a row with error 229, and 11529 after it, and VIEW DEFINITION does not help.

### Types and nullability of expressions

Adds to "T-SQL decimal arithmetic" above.

- Precedence, high to low (2017 and 2019): sql_variant, xml, user-defined, datetimeoffset, datetime2, datetime, smalldatetime, date, time, float, real, decimal, money, smallmoney, bigint, int, smallint, tinyint, bit, ntext, text, image, timestamp, uniqueidentifier, nvarchar, nchar, varchar, char, varbinary, binary [sq-precedence].
- Decimal result types [ms-precision]:

| Operation | Precision | Scale |
|---|---|---|
| `+`, `-` | max(s1,s2) + max(p1-s1,p2-s2) + 1 | max(s1,s2) |
| `*` | p1 + p2 + 1 | s1 + s2 |
| `/` | p1 - s1 + s2 + max(6, s1+p2+1) | max(6, s1+p2+1) |
| UNION, EXCEPT, INTERSECT | max(s1,s2) + max(p1-s1,p2-s2) | max(s1,s2) |
| `%` | min(p1-s1,p2-s2) + max(s1,s2) | max(s1,s2) |

- Above precision 38 [ms-precision]: precision becomes 38. `+` and `-`: scale is min(precision, 38) - max(p1-s1,p2-s2) when there is not enough room. `*` and `/`, with integral part i = precision - scale: i < 32 gives scale min(scale, 38-i); i > 32 keeps a scale below 6 and reduces a larger one to 6. i = 32 exactly is not documented.
- **Integer constants**: int, smallint, tinyint and bigint keep their type among themselves, but with a decimal or float operand a constant that is not autoparameterized becomes the smallest decimal that holds it (`1` is decimal(1,0), `250` is decimal(3,0)); when autoparameterized it is decimal(10,0) [sq-int]. This qualifies the earlier note "an int operand counts as decimal(10,0)", which holds for int columns and variables. Integer literals above 2,147,483,647 are decimal, not bigint [sq-int].
- Literals: `12.345` is numeric(5,3) [ms-decimal]; `1E3` is float, `$1` is money, `'x'` is varchar, `N'x'` is nvarchar, `0x` is binary [sq-constants]. The length given to a short string literal is not documented.
- Aggregates: SUM of tinyint, smallint, int is int; of bigint bigint; of decimal(p,s) decimal(38,s); of money money; of float float [ms-sum]. MIN keeps the input type [sq-min]. COUNT is int, COUNT_BIG bigint [sq-count]. ROW_NUMBER is bigint [sq-rownumber].
- **COUNT is NOT NULL as a value, but "SQL Server always treats COUNT expressions as int NULL in metadata, unless wrapped in ISNULL"** [sq-count].
- ISNULL has the type of its first argument; the second is converted to it and may be truncated [sq-isnull]. COALESCE [sq-coalesce], CASE [sq-case] and IIF [sq-iif] take the type with the highest precedence among the results; NULLIF takes the type of the first expression [sq-nullif]. Whether CASE over two decimals uses the UNION rule for precision and scale is not documented.
- Strings: `+` gives the sum of the lengths, up to 8000 bytes or 4000 byte pairs unless one side is a max type; UNION takes the longer length [ms-precision] [sq-concatop]. CONCAT treats NULL as an empty string; result nvarchar(up to 4000) if any argument is nvarchar, else varchar(up to 8000), with a max argument a max type [sq-concat]. LEFT, SUBSTRING and UPPER return varchar or nvarchar [sq-left] [sq-substring] [sq-upper]; REPLACE returns nvarchar if any input is nvarchar [sq-replace]. The result **length** of LEFT, SUBSTRING, LTRIM, UPPER and REPLACE is not documented.
- CAST and CONVERT: length defaults to 30 (1 in a declaration [sq-varchar]); decimal to decimal rounds, decimal or float to int truncates, decimal to money and money to int round [ms-cast]. Default decimal is (18,0) [ms-decimal].
- EOMONTH [sq-eomonth] and DATEFROMPARTS [sq-datefromparts] return date, GETDATE [sq-getdate] datetime, YEAR [sq-year] int.
- **Nullability of computed expressions has no complete documented rule.** For computed columns: "The result of most expressions is considered nullable even if only nonnullable columns are present, because possible underflows or overflows also produce NULL results"; ISNULL with a non-null constant makes the result NOT NULL [sq-createtable]. The COALESCE page says both that COALESCE of non-nullable expressions is non-nullable and that, unlike ISNULL, it "is considered to be NULL" [sq-coalesce]. All columns of a recursive CTE are nullable [sq-cte]. CAST, CASE, SUM, MIN, MAX and the inner side of an outer join: not documented. Settle these with `sys.dm_exec_describe_first_result_set` on the 2019 container.

### Grammar

- `;` is optional for most statements, but "will be required in a future version" [sq-conventions]. Required today: before `WITH` of a CTE that is not first in the batch [sq-cte] (error 319 [sq-errors]), before `THROW` [sq-throw], and at the end of `MERGE` (error 10713) [sq-merge].
- `GO [count]` is a command of sqlcmd, osql and Management Studio, not T-SQL: a driver that sends it gets a syntax error. No statement may share its line, a comment may, and `GO;` is an error. `count` runs the batch that many times [sq-go].
- Block comments nest: every `/*` inside a comment needs its own `*/`, also when it is inside a quoted string in the comment [sq-comment].
- `SET QUOTED_IDENTIFIER ON` (default): `"x"` is an identifier. `OFF`: `"x"` is a string. `[x]` is always an identifier. The setting at creation time is stored with a procedure or view and used to parse it [sq-quotedid] [sq-createview]; read it from `sys.sql_modules.uses_quoted_identifier`. A doubled `""` escapes the quote [sq-quotedid].
- `CREATE OR ALTER` for views, procedures and functions since 2016 SP1 [sq-createview] [sq-createproc] [sq-createfunc]. CREATE VIEW must be the first statement in its batch [sq-createview]; CREATE PROCEDURE cannot share a batch with other statements [sq-createproc].
- Procedure parameters: `@p type [ VARYING ] [ NULL ] [ = default ] [ OUT | OUTPUT | READONLY ]`; the parentheses are optional in the examples; the default is a constant or NULL; `; number` after the name is a deprecated group number [sq-createproc].
- Functions: inline is `RETURNS TABLE ... RETURN [(] select [)]`; multi-statement is `RETURNS @t TABLE (...) ... BEGIN ... RETURN END`; `AS` is optional in both; the parentheses after the name are required [sq-createfunc].
- Names have up to four parts, `server.database.schema.object`; middle parts may be empty (`db..object`, `server...object`) [sq-conventions].
- Dynamic SQL: `EXEC ( { @var | [N]'text' } [ + ...n ] )`; `EXEC @proc_var` runs a procedure whose name is in a variable; `sp_executesql @stmt, @params, ...` takes a Unicode constant or variable, not an expression [sq-execute] [sq-executesql]. `EXEC` may be omitted only for the first statement of a batch [sq-execute].
- Remote: `EXEC ('...') AT linked_server` (`AT DATA_SOURCE name` 2019+) [sq-execute]; `OPENQUERY(linked_server, 'query')` takes no variables, at most 8 KB, returns only the first result set [sq-openquery]; `OPENROWSET('provider', { 'datasource';'user';'password' | 'provider_string' }, { object | 'query' })` takes no variables, returns only the first result set and needs the `Ad Hoc Distributed Queries` option [sq-openrowset]. The `'user';'password'` form puts a password in the module text.

### Reading with a driver

- SQLAlchemy 2.1 URL forms [sq-sqlalchemy]:
  - In both forms below `<login>` is the user name, a colon and the password.
  - DSN: `mssql+pyodbc://<login>@some_dsn`
  - Host: `mssql+pyodbc://<login>@host:1433/database?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes`. The `driver` key is required for this form and must be lower case; other keys are passed through to the ODBC string.
  - Exact string: `URL.create("mssql+pyodbc", query={"odbc_connect": "<odbc string>"})`
  - Without user and password the dialect adds `Trusted_Connection=yes`.
- Linux: `msodbcsql18` from packages.microsoft.com with `ACCEPT_EULA=Y`; the registered name is `ODBC Driver 18 for SQL Server`. On Debian also `libgssapi-krb5-2`, which the package does not declare. `unixodbc-dev` is optional (headers) [sq-odbclinux]. The current Linux instructions do not list unixODBC as a separate step; that the package depends on it is an inference from the use of `odbcinst` there.
- **Licence of `msodbcsql18`: proprietary Microsoft Software License Terms, not open source.** The text is installed as `/usr/share/doc/msodbcsql18/LICENSE.txt` [sq-odbclinux]. A copy published by a third party allows any number of copies "to develop and test your applications", and redistribution only of the listed distributable code inside an application that adds significant functionality, under terms at least as protective [sq-odbcterms]. No Microsoft page with the full text was found: check `LICENSE.txt` of the installed version before shipping the driver in an image.
- Encryption: driver 18 defaults to `Encrypt=yes`, driver 17 to `no`. With `Encrypt=yes` and `TrustServerCertificate=no` the certificate is checked; `TrustServerCertificate=yes` encrypts without checking it [sq-odbckeys]. The examples on the page use `TrustServerCertificate=no`; that this is the default when the key is missing is not stated on the page. Inference: a container with a self-signed certificate needs `TrustServerCertificate=yes` or `Encrypt=no`.
- **`ApplicationIntent=ReadOnly` does not make a connection read-only.** It requests read-only routing through an availability group listener; without a read target the connection goes to the primary [sq-odbcha]. "This setting isn't a substitute for read-only database permissions"; the default is `ReadWrite` [sq-odbcconfig]. Only the permissions of the login protect the server.
- pyodbc 5.5.0 raises a DB-API exception with `args = (sqlstate, message)`. The SQL Server error number is only in the message, in parentheses: `[42000] <driver text> (229) (SQLExecDirectW)`; further records are appended as `; [state] text (number)`. There is no separate attribute for it in this code [sq-pyodbcerr]. The class comes from the SQLSTATE: `42xxx` ProgrammingError, `28000` and `IM002` InterfaceError, `08001` and `HYT00` OperationalError [sq-pyodbcerr]. Inference: match `\((\d+)\)` after a `[SQL Server]` text, not the whole message, because the text is localized.

### Measured on SQL Server 2019

Asked on 2026-12-20 with `sys.dm_exec_describe_first_result_set` on a local container of
`mcr.microsoft.com/mssql/server:2019-latest`, synthetic tables only. About 300 expressions and 25 queries with their
answers are in `tests/extraction/server_answers.json`. The rules in `src/harness/core/sql/tsql/` follow them. What the
documentation leaves open, or says differently:

- Nullable whatever the operands are: `CAST`, `CONVERT`, every aggregate with `COUNT`, window functions, `LEFT`,
  `RIGHT`, `SUBSTRING`, `LTRIM`, `RTRIM`, `UPPER`, `LOWER`, `REPLACE`, `DATEADD`, `DATEDIFF`, `YEAR`, and arithmetic on
  integers and decimals.
- Not nullable: `ISNULL` when either side is not nullable, `CONCAT`, `GETDATE` and the other clocks, `@@ROWCOUNT`.
- `CASE` and `COALESCE` follow their branches. A branch whose silent conversion can fail or lose digits makes the result
  nullable: `bigint` or `decimal` to `float`, `date` to `datetime`, `datetime` to `datetime2`, text to a number.
- An integer literal beside a decimal counts with its own digits: `d / 2` uses `decimal(1,0)`, not `decimal(10,0)`.
- `char + char` is `char`. `RTRIM(char(3))` is `varchar(3)`. `REPLACE` is always `varchar(8000)` or `nvarchar(4000)`.
- `CONCAT` gives a value that is no text a fixed room: `int` 12, `bigint` 24, `decimal` 41, `money` 40, `float` 23.
- `ROLLUP`, `CUBE` and `GROUPING SETS` make every column nullable.
- `PRINT x THROW` is a syntax error: the statement before `THROW` needs a semicolon.

[sq-objects]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-objects-transact-sql
[sq-schemas]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/schemas-catalog-views-sys-schemas
[sq-modules]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-sql-modules-transact-sql
[sq-parameters]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-parameters-transact-sql
[sq-columns]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-columns-transact-sql
[sq-types]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-types-transact-sql
[sq-deps]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-sql-expression-dependencies-transact-sql
[sq-procstats]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-procedure-stats-transact-sql
[sq-querystats]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-query-stats-transact-sql
[sq-funcstats]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-function-stats-transact-sql
[sq-sqltext]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-sql-text-transact-sql
[sq-sysinfo]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-os-sys-info-transact-sql
[sq-qs]: https://learn.microsoft.com/en-us/sql/relational-databases/performance/monitoring-performance-by-using-the-query-store
[sq-qsopt]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-database-query-store-options-transact-sql
[sq-qsquery]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-query-store-query-transact-sql
[sq-qstext]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-query-store-query-text-transact-sql
[sq-qsplan]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-query-store-plan-transact-sql
[sq-qsstats]: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-query-store-runtime-stats-transact-sql
[sq-jobs]: https://learn.microsoft.com/en-us/sql/relational-databases/system-tables/dbo-sysjobs-transact-sql
[sq-jobsteps]: https://learn.microsoft.com/en-us/sql/relational-databases/system-tables/dbo-sysjobsteps-transact-sql
[sq-jobsched]: https://learn.microsoft.com/en-us/sql/relational-databases/system-tables/dbo-sysjobschedules-transact-sql
[sq-sched]: https://learn.microsoft.com/en-us/sql/relational-databases/system-tables/dbo-sysschedules-transact-sql
[sq-jobhist]: https://learn.microsoft.com/en-us/sql/relational-databases/system-tables/dbo-sysjobhistory-transact-sql
[sq-agentroles]: https://learn.microsoft.com/en-us/ssms/agent/sql-server-agent-fixed-database-roles
[sq-helpjob]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-help-job-transact-sql
[sq-helpjobstep]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-help-jobstep-transact-sql
[sq-linuxjob]: https://learn.microsoft.com/en-us/sql/linux/sql-server-linux-run-sql-server-agent-job
[sq-addjob]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-add-job-transact-sql
[sq-addjobstep]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-add-jobstep-transact-sql
[sq-addjobserver]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-add-jobserver-transact-sql
[sq-linuxagent]: https://learn.microsoft.com/en-us/sql/linux/install-upgrade/setup-sql-agent?view=sql-server-ver17
[sq-agentxps]: https://learn.microsoft.com/en-us/sql/database-engine/configure-windows/agent-xps-server-configuration-option
[sq-errors]: https://learn.microsoft.com/en-us/sql/relational-databases/errors-events/database-engine-events-and-errors-0-to-999
[sq-916]: https://learn.microsoft.com/en-us/sql/relational-databases/errors-events/mssqlserver-916-database-engine-error
[sq-metavis]: https://learn.microsoft.com/en-us/sql/relational-databases/security/metadata-visibility-configuration
[sq-describe]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-describe-first-result-set-transact-sql
[sq-describedmf]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-describe-first-result-set-transact-sql
[sq-describeobj]: https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-objects/sys-dm-exec-describe-first-result-set-for-object-transact-sql
[sq-precedence]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/data-type-precedence-transact-sql
[sq-int]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/int-bigint-smallint-and-tinyint-transact-sql
[sq-constants]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/constants-transact-sql
[sq-varchar]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/char-and-varchar-transact-sql
[sq-min]: https://learn.microsoft.com/en-us/sql/t-sql/functions/min-transact-sql
[sq-count]: https://learn.microsoft.com/en-us/sql/t-sql/functions/count-transact-sql
[sq-rownumber]: https://learn.microsoft.com/en-us/sql/t-sql/functions/row-number-transact-sql
[sq-isnull]: https://learn.microsoft.com/en-us/sql/t-sql/functions/isnull-transact-sql
[sq-coalesce]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/coalesce-transact-sql
[sq-case]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/case-transact-sql
[sq-iif]: https://learn.microsoft.com/en-us/sql/t-sql/functions/logical-functions-iif-transact-sql
[sq-nullif]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/nullif-transact-sql
[sq-concatop]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/string-concatenation-transact-sql
[sq-concat]: https://learn.microsoft.com/en-us/sql/t-sql/functions/concat-transact-sql
[sq-left]: https://learn.microsoft.com/en-us/sql/t-sql/functions/left-transact-sql
[sq-substring]: https://learn.microsoft.com/en-us/sql/t-sql/functions/substring-transact-sql
[sq-upper]: https://learn.microsoft.com/en-us/sql/t-sql/functions/upper-transact-sql
[sq-replace]: https://learn.microsoft.com/en-us/sql/t-sql/functions/replace-transact-sql
[sq-eomonth]: https://learn.microsoft.com/en-us/sql/t-sql/functions/eomonth-transact-sql
[sq-datefromparts]: https://learn.microsoft.com/en-us/sql/t-sql/functions/datefromparts-transact-sql
[sq-getdate]: https://learn.microsoft.com/en-us/sql/t-sql/functions/getdate-transact-sql
[sq-year]: https://learn.microsoft.com/en-us/sql/t-sql/functions/year-transact-sql
[sq-createtable]: https://learn.microsoft.com/en-us/sql/t-sql/statements/create-table-transact-sql
[sq-conventions]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/transact-sql-syntax-conventions-transact-sql
[sq-cte]: https://learn.microsoft.com/en-us/sql/t-sql/queries/with-common-table-expression-transact-sql
[sq-throw]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/throw-transact-sql
[sq-merge]: https://learn.microsoft.com/en-us/sql/t-sql/statements/merge-transact-sql
[sq-go]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/sql-server-utilities-statements-go
[sq-comment]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/slash-star-comment-transact-sql
[sq-quotedid]: https://learn.microsoft.com/en-us/sql/t-sql/statements/set-quoted-identifier-transact-sql
[sq-createview]: https://learn.microsoft.com/en-us/sql/t-sql/statements/create-view-transact-sql
[sq-createproc]: https://learn.microsoft.com/en-us/sql/t-sql/statements/create-procedure-transact-sql
[sq-createfunc]: https://learn.microsoft.com/en-us/sql/t-sql/statements/create-function-transact-sql
[sq-execute]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/execute-transact-sql
[sq-executesql]: https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-executesql-transact-sql
[sq-openquery]: https://learn.microsoft.com/en-us/sql/t-sql/functions/openquery-transact-sql
[sq-openrowset]: https://learn.microsoft.com/en-us/sql/t-sql/functions/openrowset-transact-sql
[sq-sqlalchemy]: https://docs.sqlalchemy.org/en/21/dialects/mssql.html
[sq-odbclinux]: https://learn.microsoft.com/en-us/sql/connect/odbc/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server
[sq-odbcterms]: https://www.chainguard.dev/legal/software-license-agreement-msodbc
[sq-odbckeys]: https://learn.microsoft.com/en-us/sql/connect/odbc/dsn-connection-string-attribute
[sq-odbcha]: https://learn.microsoft.com/en-us/sql/connect/odbc/odbc-driver-support-for-high-availability-disaster-recovery
[sq-odbcconfig]: https://learn.microsoft.com/en-us/sql/connect/odbc/configure-connections
[sq-pyodbcerr]: https://raw.githubusercontent.com/mkleehammer/pyodbc/5.5.0/src/errors.cpp

## Ingestion (verified while solving `ingestion`, 2026-12-20)

All facts retrieved 2026-12-20. The dlt facts come from **reading** the installed package `dlt` 1.33.0 (`.venv/lib/python3.12/site-packages/dlt/`, paths below are relative to it); nothing was run, so behaviour that matters needs a test. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say. "Search summary" marks a fact seen only in a search result over the vendor's docs, with the page not opened.

### dlt 1.33.0: SQL source
- `sql_table(credentials, table, schema, metadata, incremental, chunk_size=50000, backend="sqlalchemy", reflection_level="full", defer_table_reflect, table_adapter_callback, type_adapter_callback, query_adapter_callback, backend_kwargs, engine_kwargs, included_columns, excluded_columns, write_disposition="append", primary_key, merge_key, ...)`: `sources/sql_database/__init__.py` L188-212. `sql_database(...)` (L39-58) adds `table_names` and `include_views`; it has no `included_columns`. `credentials` may be an `Engine`, which dlt returns as is and never disposes (`helpers.py` L641-658).
- Backends: `sqlalchemy` (default, lists of dicts), `pyarrow`, `pandas`, `connectorx`.
- `reflection_level`: `minimal` (names, nullability, primary key), `full` (types; `Numeric` already carries precision and scale), `full_with_precision` (also lengths of text and binary, integer width). The reflected primary key becomes the `primary_key` hint (`schema_types.py` L282).
- Types (`schema_types.py` L98-205): `Numeric` to `decimal` (or `double` when `asdecimal=False`); `DateTime` to `timestamp` with `timezone` true or false taken from the SQL type; `Boolean` to `bool`; `Date` to `date`; `Time` to `time`; `Uuid` to `text`; unknown types only log a warning. MSSQL `MONEY` becomes `Numeric(19,4)` and `SMALLMONEY` `Numeric(10,4)` (`helpers.py` L825-832).
- `pyarrow` backend: decimal128 up to precision 38, decimal256 up to 76; bool; timestamps aware or naive as the column says, unless the destination supports only one of the two (`common/libs/pyarrow.py` L237-299). `safe_arrow_conversion=True` by default, so a lossy cast raises.
- **`_dlt_load_id` and `_dlt_id` are added to dict data by default, but not to Arrow or Parquet data** (`normalize/configuration.py` L30-36). Switch on with `[normalize.parquet_normalizer] add_dlt_load_id=true`, `add_dlt_id=true` (section used in `extract/extractors.py` L406-411).

### dlt 1.33.0: incremental cursor
- `Incremental(cursor_path, initial_value, last_value_func=max, primary_key, end_value, row_order, allow_external_schedulers, on_cursor_value_missing="raise", lag, range_start="closed", range_end="open")`: `extract/incremental/__init__.py` L174-187. `on_cursor_value_missing`: `raise`, `include`, `exclude`.
- SQL filter (`sources/sql_database/helpers.py` L171-225): `cursor >= last` when `range_start="closed"`, `cursor > last` when `"open"`. `ORDER BY` only when `row_order` is set.
- Boundary de-duplication (`extract/incremental/transform.py` L92-107, L291-336, Arrow L500-516; also [dlt-cursor]): for rows whose cursor equals the last value, the state keeps hashes of the **primary key** when the incremental or the resource has one, otherwise of the **whole row**.
  - With a key (including one reflected by `sql_table`), a boundary row whose content changed but whose cursor did not is **dropped silently**. Without a key its hash differs, so it is loaded again.
  - A new row with the same cursor value and another key is loaded.
  - De-duplication is off with `range_start="open"`, with `end_value`, with `lag`, or with `primary_key=()` on the incremental (`compute_deduplication_disabled`, `__init__.py` L149-164).
  - Inference: `primary_key=()` on the incremental with `merge` by key re-reads all boundary rows and stays idempotent. `range_start="open"` misses rows that arrive later with the same cursor value.
- `lag`: seconds for datetime cursors, days for date cursors, a number otherwise; ignored with `end_value`.
- A run with `end_value` is stateless. The cursor state is stored at the destination in `_dlt_pipeline_state`.

### dlt 1.33.0: schema, types and contracts
- Column hints include `data_type`, `precision`, `scale`, `timezone` (default true), `nullable` (default true), `primary_key`, `merge_key`, `hard_delete`, `dedup_sort`, `partition`, `cluster`, `sort` (`common/schema/typing.py` L66-87). Data types: text, double, bool, timestamp, bigint, binary, json, decimal, wei, date, time.
- duckdb (`destinations/impl/duckdb/factory.py` L23-118): `timestamp` becomes `TIMESTAMP WITH TIME ZONE`; with `timezone: false` it becomes `TIMESTAMP` (precision 6, the default), `TIMESTAMP_S`, `TIMESTAMP_MS` or `TIMESTAMP_NS`. Text length is ignored.
- `timezone: false` elsewhere: Databricks `TIMESTAMP_NTZ` (Parquet only, not jsonl), Snowflake `TIMESTAMP_NTZ`, ClickHouse `DateTime64` without zone. **BigQuery always uses `TIMESTAMP`, Fabric always `datetime2`** whatever the hint says.
- System tables (`common/schema/utils.py` L1349-1525): `_dlt_loads` (`load_id`, `schema_name`, `status`, `inserted_at`, `schema_version_hash`), `_dlt_version`, `_dlt_pipeline_state`.
- Naming conventions: `snake_case` (default), `direct` (case sensitive, keeps almost everything), `sql_cs_v1` (case sensitive, other characters become `_`), `sql_ci_v1`, `duck_case`, `s3_tables`. Config key `schema.naming` (`common/schema/configuration.py` L10-14), env `SCHEMA__NAMING`.
- `schema_contract` (`common/schema/schema.py` L177-318): entities `tables`, `columns`, `data_type`; modes `evolve` (default), `freeze` (raises `DataValidationError`), `discard_row`, `discard_value`. A new table always accepts its columns. `data_type` also covers changes of precision, scale, nullability and timezone. `_dlt_*` columns are always accepted.

### dlt 1.33.0: write dispositions
Dispositions: `skip`, `append`, `replace`, `merge`. An unsupported merge strategy raises `DestinationCapabilitiesException`; the default is the first in the list (`common/destination/utils.py` L488-536).

| Destination | Merge strategies (`destinations/impl/<name>/factory.py`) | Replace strategies |
| --- | --- | --- |
| duckdb | delete-insert, scd2; upsert, insert-only, cdc with DuckDB >= 1.4.0 (L131-150, L178) | truncate-and-insert, insert-from-staging |
| databricks | all five (L180) | all three |
| fabric | all five (L128) | truncate-and-insert, insert-from-staging (inherited, `synapse/factory.py` L111) |
| snowflake | all five (L199) | all three |
| bigquery | all five (L162) | all three |
| clickhouse | **only** delete-insert, scd2 (L231) | all three |

- `merge` with delete-insert and no key falls back to append (`destinations/sql_jobs.py` L840-842). Duplicate keys in one load keep one row, by `dedup_sort`, otherwise an arbitrary one (L287-357).
- `hard_delete` hint: a bool column deletes on true, any other type deletes on not null (L659-688). Under `upsert` a flagged row that is missing at the destination **is inserted** (L1125-1138). For soft deletes use an ordinary column (inference).

### dlt 1.33.0: files and REST
- `filesystem(bucket_url, credentials, file_glob="*", files_per_page=100, extract_content=False, incremental, ...)`, usual cursor `modification_date`. Readers: `read_csv` needs pandas, `read_parquet` needs pyarrow, `read_csv_duckdb` needs duckdb, `read_jsonl` needs nothing extra. Extras: `filesystem`/`s3`, `az`, `gs`, `sftp` (paramiko), `parquet`. fsspec and requests are core dependencies.
- `rest_api` paginators: `json_link`, `header_link`, `header_cursor`, `cursor`, `offset`, `page_number`, `single_page`, `auto` (`sources/rest_api/config_setup.py` L75-87). Auth: `bearer`, `api_key`, `http_basic`, `oauth2_client_credentials` (L89-94). `offset` and `page_number` look for a JSON field `total` by default and raise if it is missing and not set to `None` (`paginators.py` L333-345, L489-502; the raise was read, not run). A missing paginator is guessed, so set it explicitly. Incremental values work as placeholders such as `{incremental.start_value}` in `params`.
- Retries (`sources/helpers/requests/retry.py`): 429, 500 to 599, connection errors and timeouts; 5 attempts, exponential backoff, `Retry-After` respected, at most 300 s. Settings in section `runtime`: `request_max_attempts`, `request_backoff_factor`, `request_max_retry_delay`, `request_timeout` (env `RUNTIME__REQUEST_MAX_ATTEMPTS` and so on). No client-side rate limiter was found in the files read.

### dlt 1.33.0: configuration, secrets and telemetry
- Telemetry is on by default. Off: `[runtime] dlthub_telemetry=false` ([dlt-telemetry]) or env `RUNTIME__DLTHUB_TELEMETRY=false` (from the config field, `common/configuration/specs/runtime_configuration.py` L42; the page documents only the file and the CLI).
- `DLT_DATA_DIR` replaces `~/.dlt`; `DLT_PROJECT_DIR` replaces the working directory where `.dlt/config.toml` and `.dlt/secrets.toml` are read. `pipelines_dir` of `dlt.pipeline(...)` overrides the place of the pipeline working folder (`pipeline/__init__.py` L115-147).
- Order of providers: environment, `secrets.toml`, `config.toml`.
- Where credentials could end up: the trace (`trace.pickle` in the pipeline folder) replaces values typed as secret by `None` (`pipeline/trace.py` L286-297), but stores other config values and exception texts, so a connection string inside an error message can be kept (inference). The REST client logs request headers unmasked at DEBUG (`rest_client/client.py` L157-166). Load packages in the pipeline folder contain source rows.

### dlt 1.33.0: atomicity and pending packages
- duckdb: each data file is one `INSERT` statement; merge and staging-replace SQL of one table chain runs in one transaction (`destinations/job_client_impl.py` L99-120). **There is no transaction over several files or tables.** `replace` with `truncate-and-insert` (the default) empties the table first, so a failure leaves it empty or partial; `insert-from-staging` swaps in a transaction.
- The row in `_dlt_loads` (status 0) is written only after all jobs finished (`load/load.py` L688-701). Rows whose `_dlt_load_id` is not there belong to an incomplete load.
- A failed package stays pending. The next `pipeline.run(data)` loads the pending package and returns **without extracting the new data** (`pipeline/pipeline.py` L819-831).
- `pipeline.abort_packages()` (L1384-1425) removes pending packages and restores the local state including cursors; it does not remove rows already committed. `drop_pending_packages` is deprecated. `pipeline.drop()` resets the working folder.

### SQLAlchemy dialects for DuckDB
| | duckdb-engine | duckdb-sqlalchemy (fork) |
| --- | --- | --- |
| Latest | 0.17.0, 2025-03-29 ([de-pypi]) | 2.0.1.6, 18 December (year not shown on the page) ([ds-rel]); 1.5.6.11 on 2026-11-17 ([ds-pypi]) |
| Licence | MIT | MIT |
| Declared ranges | `duckdb>=0.5.0`, `sqlalchemy>=1.3.22`, no upper bounds | `duckdb<3,>=1.3.0`, `sqlalchemy>=1.4.54`, Python >=3.10 |
| Maintenance | no release for about 21 months; not archived, no deprecation notice seen | several releases in December, one maintainer |

- SQLAlchemy 2.1 reflection uses `pg_collation.collnamespace`, which DuckDB lacks, so column reflection through duckdb-engine fails; SQLAlchemy 2.0.52 works. Reported 2026-12-04 with DuckDB 2.0.1 and SQLAlchemy 2.1.9; fixed on DuckDB main, not in a release on the date read ([ddb-29833]). Whether 1.5.6 is hit too is not stated.
- duckdb-engine 0.17.0 sends `Numeric` values through float and loses digits beyond about 15 ([de-1411], open). Workaround in the issue: `engine.dialect.supports_native_decimal = True`.
- duckdb-sqlalchemy tests against SQLAlchemy 2.0.59 and 2.1.10 according to its release notes ([ds-rel]); reflection and decimals with DuckDB 1.5.6 were not checked here. Both packages register `duckdb://`, so only one may be installed.

### Native ingestion per platform
Depth: enough to choose a binding. Artifact formats stay with Q-006.

| Service | Databases | Incremental by cursor | CDC | Row deletes | Files, API, streams |
| --- | --- | --- | --- | --- | --- |
| Databricks Lakeflow Connect, CDC connectors ([lfc-cdc]) | SQL Server (connector GA 2025-08-26, page read; it does not name CDC [db-2025-08]), PostgreSQL (**Public Preview**, [lfc-pg]), MySQL and Oracle (status not stated on the pages read) | no | yes, needs an ingestion gateway on classic compute running continuously, one per pipeline | SCD type 1 overwrites "as they're updated and deleted in the source" ([lfc-scd]) | no |
| Databricks Lakeflow Connect, query-based ([lfc-qb], [lfc-qbref]) | Oracle, Teradata, SQL Server, MySQL, MariaDB, PostgreSQL, and any Lakehouse Federation source (GA 2026-05-29, page read [db-2026-05]) | yes, exactly one cursor column; rows with a null cursor are skipped; no gateway | no | soft through `deletion_condition`; hard by key snapshot (**Beta**, not with SCD type 2) | no |
| Databricks Auto Loader ([db-autoloader]) | no | by file | no | not documented | S3, ADLS, GCS, volumes; JSON, CSV, XML, Parquet, Avro, ORC, text, binary. SFTP on DBR 17.3 or above ([db-sftp]; **Public Preview** in the November 2025 notes, search summary) |
| Fabric Copy job ([fab-conn], [fab-cdc]) | SQL Server, Azure SQL, PostgreSQL, MySQL, Oracle and others | yes, watermark on ROWVERSION, datetime, date, integer or datetime string | SQL Server, Azure SQL DB and MI, Oracle, Snowflake, BigQuery, Lakehouse tables; **not PostgreSQL or MySQL** | CDC with merge removes rows; SCD type 2 (**Preview**) marks them; watermark copies miss deletes | files on S3, ADLS, GCS, SFTP, FTP (full and watermark); HTTP and REST as **full load only**; no Kafka in the connector table |
| Snowflake Openflow ([of-list]) | SQL Server change tracking (GA, [of-ct]), SQL Server CDC (GA 2026-08-05, search summary of [of-cdcga]), PostgreSQL (GA, [of-pg]), MySQL (gen 1 GA, gen 2 preview, search summary), Oracle (GA 2026-02-27, search summary of [of-oraga]) | no | yes; a primary key is needed (PostgreSQL also accepts a unique index or a logical key); one-node runtime | **soft**: `_SNOWFLAKE_DELETED = TRUE`; `TRUNCATE` is ignored | Kafka, Kinesis. Files: COPY INTO and Snowpipe ([sf-pipe]) |
| BigQuery Datastream ([ds-src], [ds-bq]) | MySQL, Oracle, PostgreSQL, SQL Server, MongoDB, Spanner | no | yes | append-only mode records them as `CHANGE_TYPE`; BigQuery CDC removes the row on `DELETE` ([bq-cdc]); for merge mode with a key the Datastream page does not say it | no |
| BigQuery Data Transfer Service ([bq-dts]) | Oracle, PostgreSQL, MySQL; SQL Server **Preview** ([bq-dtsms]) | yes, `TIMESTAMP` watermark; **Preview** for SQL Server and Oracle ([bq-dtsora]); PostgreSQL GA 2026-10-12 (search summary) | no | not synced | Cloud Storage, S3, Azure Blob |
| ClickHouse ClickPipes ([cp-list]) | PostgreSQL, MySQL, MongoDB (GA). **No SQL Server or Oracle** | no | yes, logical replication for PostgreSQL ([cp-pg]) | a new row version with `_peerdb_is_deleted`; read with `FINAL` and filter | Kafka, Kinesis, S3, GCS, Azure Blob (GA); files above 10 GB are not ingested, and by default new files must sort after the last one by name ([cp-s3]) |

- Lakeflow Connect SQL Server: at most 250 tables per pipeline is a **recommendation**, not a hard limit; several destinations per pipeline are possible through the API only ([lfc-mslimits]). Change tracking needs SQL Server 2012 or later; CDC needs 2012 SP1 CU3 or later, and Enterprise before 2016. Only primary instances. Values over about 10 MB arrive **empty without an error**. The connector takes a unique key or index as key, otherwise all columns together, so duplicate source rows become one ([lfc-msfaq]).
- Datastream for SQL Server ([ds-ms]): change tables or transaction logs; Express and Web are not supported, Standard needs 2016 SP1 or later.
- Snowpipe remembers files for 14 days, COPY INTO for 64 days. A corrected file with the same path and name is skipped within that time ([sf-pipe]).

### Physical table design per platform
| Platform | Table formats | Partitioning | Clustering |
| --- | --- | --- | --- |
| Databricks | Delta, managed Iceberg (DBR 16.4 LTS or above) ([db-ice]) | top-level columns, no complex types; advised only above 100 TB with at least 1 GB per partition; on Iceberg the partition columns are treated as clustering keys ([db-part]) | liquid clustering, at most **4** keys (date, timestamp, string, integer, float, decimal); cannot be combined with partitioning or Z-order ([db-clust]) |
| Fabric Lakehouse | Delta | `PARTITIONED BY`; cannot be changed without a rewrite; at least 1 GB per partition ([fab-part]) | liquid clustering, 1 to 4 columns advised, not binary or boolean; not together with partitioning or Z-order; full rewrites on Runtime 1.3, incremental from Runtime 2.0 ([fab-liquid]) |
| Fabric Warehouse | no choice of format | **not supported** ([fab-wh]) | `WITH (CLUSTER BY (...))`, 1 to **4** columns, **Preview**, only at table creation; no bit, varbinary, uniqueidentifier or `(max)` types; decimal above precision 18 is not pushed down ([fab-whclust]) |
| Snowflake | native, Iceberg ([sf-ice]) | native: micro-partitions managed by Snowflake, no user clause seen; Iceberg: `PARTITION BY` with identity, bucket, truncate, year, month, day, hour ([sf-icect]) | clustering key, 3 or 4 columns **advised**; no GEOGRAPHY, VARIANT, OBJECT or ARRAY directly ([sf-clust]); not on Iceberg tables with an external catalog ([sf-ice]) |
| BigQuery | native (Iceberg not checked) | **one** column: DATE, TIMESTAMP, DATETIME or INTEGER range, or ingestion time; hourly, daily, monthly, yearly; 10,000 partitions ([bq-part]) | at most **4** top-level columns, order matters; can be combined with partitioning ([bq-clust]) |
| ClickHouse | native MergeTree family (others not checked) | optional expression; advised monthly at most, as a data management tool ([ch-mt]) | `ORDER BY` is the layout; `PRIMARY KEY` must be a prefix of it; no fixed limit on columns; nullable keys need `allow_nullable_key` and are discouraged ([ch-mt]) |
| DuckDB 1.5 | native | no partition clause on the `CREATE TABLE` page ([ddb-ct]); only files written with `COPY ... PARTITION_BY` ([ddb-part]) | none documented on that page |

[dlt-cursor]: https://dlthub.com/docs/general-usage/incremental/cursor
[dlt-telemetry]: https://dlthub.com/docs/reference/telemetry
[de-pypi]: https://pypi.org/pypi/duckdb-engine/json
[ds-pypi]: https://pypi.org/pypi/duckdb-sqlalchemy/json
[ds-rel]: https://github.com/leonardovida/duckdb-sqlalchemy/releases
[ddb-29833]: https://github.com/duckdb/duckdb/issues/29833
[de-1411]: https://github.com/Mause/duckdb_engine/issues/1411
[lfc-cdc]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/cdc-overview
[lfc-pg]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/postgresql-limits
[lfc-scd]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/scd
[lfc-qb]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/query-based-overview
[lfc-qbref]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/query-based-reference
[lfc-mslimits]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/sql-server-limits
[lfc-msfaq]: https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/sql-server-faq
[db-2025-08]: https://docs.databricks.com/aws/en/release-notes/product/2025/august
[db-2026-05]: https://docs.databricks.com/aws/en/release-notes/product/2026/may
[db-autoloader]: https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/
[db-sftp]: https://docs.databricks.com/aws/en/ingestion/sftp
[db-ice]: https://docs.databricks.com/aws/en/iceberg/
[db-part]: https://docs.databricks.com/aws/en/tables/partitions
[db-clust]: https://docs.databricks.com/aws/en/delta/clustering
[fab-conn]: https://learn.microsoft.com/en-us/fabric/data-factory/copy-job-connectors
[fab-cdc]: https://learn.microsoft.com/en-us/fabric/data-factory/cdc-copy-job
[fab-part]: https://learn.microsoft.com/en-us/fabric/data-engineering/delta-lake-partitioning
[fab-liquid]: https://learn.microsoft.com/en-us/fabric/data-engineering/liquid-clustering
[fab-wh]: https://learn.microsoft.com/en-us/fabric/data-warehouse/tables
[fab-whclust]: https://learn.microsoft.com/en-us/fabric/data-warehouse/data-clustering
[of-list]: https://docs.snowflake.com/en/user-guide/data-integration/openflow/connectors/about-openflow-connectors
[of-ct]: https://docs.snowflake.com/en/user-guide/data-integration/openflow/connectors/sql-server/about
[of-pg]: https://docs.snowflake.com/en/user-guide/data-integration/openflow/connectors/postgres/about
[of-cdcga]: https://docs.snowflake.com/en/release-notes/2026/other/2026-08-05-openflow-sql-server-cdc-ga
[of-oraga]: https://docs.snowflake.com/en/release-notes/2026/other/2026-02-27-openflow-oracle-ga
[sf-pipe]: https://docs.snowflake.com/en/user-guide/data-load-snowpipe-intro
[sf-clust]: https://docs.snowflake.com/en/user-guide/tables-clustering-keys
[sf-ice]: https://docs.snowflake.com/en/user-guide/tables-iceberg
[sf-icect]: https://docs.snowflake.com/en/sql-reference/sql/create-iceberg-table-snowflake
[ds-src]: https://docs.cloud.google.com/datastream/docs/sources
[ds-bq]: https://docs.cloud.google.com/datastream/docs/destination-bigquery
[ds-ms]: https://docs.cloud.google.com/datastream/docs/sources-sqlserver
[bq-cdc]: https://docs.cloud.google.com/bigquery/docs/change-data-capture
[bq-dts]: https://docs.cloud.google.com/bigquery/docs/dts-introduction
[bq-dtsms]: https://docs.cloud.google.com/bigquery/docs/sqlserver-transfer
[bq-dtsora]: https://docs.cloud.google.com/bigquery/docs/oracle-transfer
[bq-part]: https://docs.cloud.google.com/bigquery/docs/partitioned-tables
[bq-clust]: https://docs.cloud.google.com/bigquery/docs/clustered-tables
[cp-list]: https://clickhouse.com/docs/integrations/clickpipes
[cp-pg]: https://clickhouse.com/docs/integrations/clickpipes/postgres
[cp-s3]: https://clickhouse.com/docs/integrations/clickpipes/object-storage/s3/overview
[ch-mt]: https://clickhouse.com/docs/engines/table-engines/mergetree-family/mergetree
[ddb-ct]: https://duckdb.org/docs/1.5/sql/statements/create_table
[ddb-part]: https://duckdb.org/docs/1.5/data/partitioning/partitioned_writes

## Transforms: dbt 1.12 and DuckDB 1.5 (retrieved 2026-12-21)

All facts retrieved 2026-12-21 for the `transforms` problem. Installed: dbt-core 1.12.8, dbt-adapters 1.25.0 (ships the global macros in `dbt/include/global_project/`, per its `RECORD`), dbt-duckdb 1.12.0, duckdb 1.5.6, python-dotenv 1.2.4. Paths below are relative to `.venv/lib/python3.12/site-packages/`; the source was **read, not run**, so behaviour that matters needs a test. "Inference" marks a conclusion no source states. "Not documented" means the pages read do not say.

### Model contracts
- YAML: `models[].config.contract.enforced: true`; every column needs `name` and `data_type`; `constraints` per column (`type: not_null | unique | primary_key | foreign_key | check | custom`, with `expression`, `to`, `to_columns`) or per model (with `columns`) ([tf-contract], [tf-mc]). `contract.alias_types` (default true) maps generic names such as `string` (to `TEXT`, `dbt/adapters/base/column.py` L14-25).
- Materializations ([tf-contract]): `table`; `view` (names and types, no constraints); `incremental` "with `on_schema_change: append_new_columns` or `on_schema_change: fail`". Not `ephemeral`, `materialized view`, Python models, snapshots, seeds, sources. In source, constraints are only rendered for `table` and `incremental` (`dbt/contracts/graph/nodes.py` L587-588).
- **Corrected 2026-12-23:** a contracted incremental model with another `on_schema_change` is refused with a `ValidationError` (`dbt/artifacts/resources/v1/config.py` L150-159). dbt-duckdb defaults it to `ignore` (`dbt/include/duckdb/macros/materializations/incremental.sql` L14). Inference: the renderer must write `on_schema_change: fail` (or `append_new_columns`) itself.
- Preflight check (`dbt/include/global_project/macros/relations/column/columns_spec_ddl.sql` L35-74): both sides are described and compared on `lower(name) + " " + dtype` (L85-89); a different count, a missing name or a different type raises a contract error. Column order does not matter.
  - dbt-duckdb gets both sides with `DESCRIBE (<query>)` (`dbt/adapters/duckdb/impl.py` L667-682); the YAML side is `select cast(null as <data_type>) as <name>, ...` (`.../macros/adapters/columns.sql` L67-87).
  - **On DuckDB, decimal precision and scale are compared** (inference: `DESCRIBE` returns `DECIMAL(18,2)` and the full string is compared). This differs from the docs, which say dbt "will not compare granular details such as size, precision, or scale" ([tf-contract]). Needs a test.
  - **VARCHAR length is not compared**: DuckDB ignores `n` in `VARCHAR(n)` ("has no effect and is only provided for compatibility", [tf-ddb-text]), so `varchar(50)` describes as `VARCHAR`.
  - Inference: integer widths are compared (`INTEGER` vs `BIGINT`), and aggregate result types must match the contract exactly, so the final `SELECT` needs explicit casts. DuckDB's aggregates page does not document result types ([tf-ddb-agg]).
  - A bare `numeric`/`decimal` without precision gives a warning (`columns.sql` L76-85).
- **No silent cast on a type mismatch**: the preflight runs before the build and fails. When it passes, the table is created as `create table <rel> (<col> <data_type> <constraints>, ...)` and then `insert into <rel> (<contract columns>) (select <contract columns> from (<sql>) as model_subq)` (`.../duckdb/macros/adapters.sql` L225-236; `global_project/macros/relations/table/create.sql` L55-60). Columns are ordered per the contract.
- The preflight also runs for the temporary table of every incremental run (`adapters.sql` L211-214 run before the `temporary` check), and temporary tables get no constraints (L226). The constraints live on the target table from the first build.
- dbt-duckdb declares check, not_null, unique, primary_key and foreign_key all as `ENFORCED` (`impl.py` L132-138). Behaviour flag `duckdb_float_as_double` (default false): `float` is 4-byte in DuckDB (`impl.py` L140-159), so use `double` in contracts.

### Incremental models in dbt-duckdb 1.12.0
- Strategies: `append`, `delete+insert` always; `merge` and `microbatch` only when DuckDB >= `1.4.0-dev0` (`dbt/adapters/duckdb/constants.py` L3-5; `impl.py` L575-599). **No `insert_overwrite`.** The default strategy is `delete+insert` (`adapters.sql` L451-453). The strategy macro is looked up before the first build, so an invalid strategy fails the first run too (`incremental.sql` L15-18).
- Run flow (`incremental.sql`): no relation yet: `create table` from the model (L58-59). Full refresh: build `<name>__dbt_tmp`, then rename the old table to a backup and the new one into place (L71-73, L114-123), or drop and rebuild under the final name when foreign keys are involved (L60-70). Incremental run: build a temporary table from the model (L89-91), apply `on_schema_change` (L97), run the strategy SQL (L105), `COMMIT` (L139).
- `delete+insert` (`.../incremental_strategy/delete_insert.sql`):
  - List key: `delete from target where exists (select 1 from source where s.k1 = t.k1 and ...)`.
  - String key: `delete from target where (key) in (select (key) from source)`.
  - Then `insert into target (cols) select cols from source`. No key: insert only (L5-40).
  - Inference: rows whose key is null are never deleted, and duplicate keys in the batch are all inserted.
- `merge` (`.../incremental_strategy/merge.sql`):
  - Emits `MERGE INTO target AS DBT_INTERNAL_DEST USING temp AS DBT_INTERNAL_SOURCE ON (s.k = d.k) AND ...` (L104-106), one equality per key in a list (L13-20). `merge_on_using_columns` switches to `USING (...)` (L26-30).
  - Defaults: `WHEN MATCHED THEN UPDATE BY NAME`, `WHEN NOT MATCHED THEN INSERT BY NAME` (`merge_defaults.sql` L9-30; `merge.sql` L68-76). With `on_schema_change: ignore` and extra source columns it names the shared columns instead (L78-100).
  - **Without `unique_key` it joins `ON (FALSE)` and inserts every row** (L21-22), although the README calls `unique_key` required for merge ([tf-dd-readme]).
  - Config keys: `merge_update_condition`, `merge_insert_condition`, `merge_on_using_columns`, `merge_update_columns`, `merge_exclude_columns`, `merge_update_set_expressions`, `merge_returning_columns`, `merge_clauses` (`merge_config_validation.sql` L4-12). `merge_clauses` actions: `update` (modes `by_name`, `by_position`, `star`, `explicit`), `delete`, `do_nothing`, `error`; also `when_not_matched` with `by: source|target`.
- `microbatch` (`microbatch.sql`): needs `event_time`, rejects `unique_key` (L3-12), and runs `delete from target where event_time >= start and < end` then an insert of the same window (L46-54).
- `is_incremental()` is true only when the relation exists as a `table`, the model is `incremental`, and there is no full refresh (`global_project/.../incremental/is_incremental.sql` L2-13). `{{ this }}` is the target relation. `should_full_refresh()`: the model's `full_refresh` config wins over the `--full-refresh` flag (`global_project/macros/materializations/configs.sql` L6-12).
- `on_schema_change` values: `sync_all_columns`, `append_new_columns`, `fail`, `ignore`; an invalid value falls back to the default with only a log line (`global_project/.../incremental/on_schema_change.sql` L1-16). `ignore` skips the comparison (L119-121).
- `view` materialization: create `<name>__dbt_tmp`, then rename the old view to a backup and the new one into place, in one transaction (`.../materializations/view.sql` L38-62).

### Running dbt isolated
- Profile fields of dbt-duckdb (`dbt/adapters/duckdb/credentials.py` L448-539): `type: duckdb`, `path` (default `:memory:`), `schema` (default `main`), `database`, `extensions`, `settings`, `attach`, `plugins`, `disable_transactions` (false), `keep_open` (true), `retries`, `external_root` ("."); `threads` is the usual dbt output field.
  - `database` is derived from the file name: the first dot-separated part, so `warehouse.duckdb` gives `warehouse` (L665-682). Another value raises an error unless it names an attached database (L830-843).
- Minimal profile (inference from the fields above): `harness: {target: local, outputs: {local: {type: duckdb, path: <abs>/warehouse.duckdb, schema: main, threads: 1}}}`.
- Extensions are installed (and downloaded) only when listed in `extensions` (`dbt/adapters/duckdb/environments/__init__.py` L179-189).
- Flags (`dbt/cli/params.py`):
  - `--profiles-dir` / `DBT_PROFILES_DIR` (L542-548). The path must exist. Default: the working directory if it has `profiles.yml`, otherwise `~/.dbt` (`dbt/cli/resolvers.py` L14-19).
  - `--project-dir` / `DBT_PROJECT_DIR` (L561-567). Default: the working directory or the first parent with `dbt_project.yml` (`resolvers.py` L8-11).
  - `--target-path` / `DBT_TARGET_PATH` (L765-770); `--target`/`-t` / `DBT_TARGET` (L758-763).
  - `--log-path` / `DBT_LOG_PATH` (L424-430). Default: `<project>/<log-path or "logs">` (`resolvers.py` L22-37).
  - `--partial-parse/--no-partial-parse` / `DBT_PARTIAL_PARSE` (default true; the parse cache is written to the target directory, L482-487).
  - `--send-anonymous-usage-stats/--no-send-anonymous-usage-stats` / `DBT_SEND_ANONYMOUS_USAGE_STATS` (default **true**, L635-640).
  - `--quiet/-q` / `DBT_QUIET` ("Suppress all non-error logging to stdout", L569-574).
  - `--log-format text|debug|json|default` / `DBT_LOG_FORMAT` (L383-389); the log file defaults to format `debug` (L391-397).
  - `--log-level-file` accepts `none` (L407-413; whether that suppresses `dbt.log` was not checked).
  - `DO_NOT_TRACK` set to 1/t/true/y/yes turns usage stats off (`dbt/cli/flags.py` L336-338).
- **Files outside the project:**
  - With tracking on, dbt writes `.user.yml` (a random UUID) into the **profiles directory**, if that directory contains `profiles.yml` (`dbt/tracking.py` L141-143, L161-179, L518-528). With tracking off, no `User` is initialised.
  - **dbt 1.12 reads `~/.dbt/user_settings.yml`** (`flags:` mapping) as the lowest-precedence source for any flag left at its default (`dbt/cli/flags.py` L306-316; `dbt/config/user_settings.py` L16-17, L46-52). The home directory comes from `Path.home()` (`resolvers.py` L14-15), so a subprocess with `HOME` set to a sandbox, or every flag passed explicitly, keeps the user's file out.
  - **Importing `dbt.cli.main` loads a `.env` file** found by walking up from the working directory (`dbt/cli/main.py` L23-27, again in `dbtRunner.invoke` L62). It uses `override=False`, so values already in the environment win. Run from anywhere inside this repository, dbt would load the repository's `.env` (`dotenv/main.py` L319-335, L361-380). **Off: `PYTHON_DOTENV_DISABLED=1`** (`dotenv/main.py` L22-29, L415-422).
- `dbtRunner` (`dbt/cli/main.py` L30-106; [tf-prog]): `dbtRunner().invoke(["run", ...])` returns `dbtRunnerResult(success, exception, result)`. The docs say parallel invocations in one process are unsafe because commands use global Python variables, and recommend separate processes.
- Exit codes ([tf-exit]; the same mapping is in [tf-prog]): 0 success; 1 completed with handled errors (for example a model or test failure); 2 unhandled error.

### Sources, schemas, aliases, databases
- `sources[]`: `name` (required), `database`, `schema`, `loader`, `config`, `quoting`, `tables[]` with `name` (required), `identifier`, `columns`, `data_tests` ([tf-src]). In source: schema defaults to the **source name**, identifier to the table `name`, database to the profile's database (`dbt/parser/sources.py` L155-163).
- `generate_schema_name` default: no custom schema gives `target.schema`; otherwise `<target.schema>_<custom schema>` (`global_project/macros/get_custom_name/get_custom_schema.sql` L21-34; [tf-schema]). A project macro `macros/generate_schema_name.sql` replaces it; macros from installed packages are ignored ([tf-schema]).
  - Inference: an override that returns `custom_schema_name | trim` when set lands the model in the exact schema. The docs show this form only as "incorrect" for shared development targets, which is not our case.
  - dbt-duckdb does not override this macro (no such macro in its `macros/`).
- `alias` sets the relation name; without one it is the model name, or `<name>_v<version>` (`get_custom_alias.sql` L20-36). `database` config is used as is, otherwise `target.database` (`get_custom_database.sql` L20-38). On DuckDB the database is the catalog: the file stem or an `attach` alias (see above).

### Data tests
- `data_tests:` is the key; `tests:` is still accepted and renamed to `data_tests` at parse time; both on the same resource is an error (`dbt/parser/schemas.py` L673-674, L718-727; [tf-tests]).
- Built-in generic tests: `unique`, `not_null`, `accepted_values`, `relationships` ([tf-tests]). Test arguments go under `arguments:` (v1.10.5+), and test configs under `config:` ([tf-testprops]). dbt 1.12 has deprecations named `missing-arguments-property-in-generic-test-deprecation` and `arguments-property-in-generic-test-deprecation` (`dbt/deprecations.py` L219-226).
- `unique` SQL: `select col as unique_field, count(*) ... where col is not null group by col having count(*) > 1` (`global_project/macros/generic_test_sql/unique.sql` L1-12). `column_name` is pasted in as is.
- **No built-in multi-column uniqueness test.** The docs offer a key column built in the model, `unique` with `arguments: {column_name: "(a || '-' || b)"}`, or `dbt_utils.unique_combination_of_columns` (needs a package) ([tf-tests]).
  - Inference: the expression form skips rows where any part is null (the concatenation is null) and can collide (`'a-b','c'` vs `'a','b-c'`). A singular test (`tests/*.sql`, which fails when it returns rows; [tf-tests]) with `group by k1, k2 having count(*) > 1` avoids both.

### Snapshots (for `modeling-patterns`)
- YAML-defined: `snapshots[]` with `name`, `relation: source(...)|ref(...)` and `config` (`schema`, `database`, `unique_key` (string or list), `strategy: timestamp|check`, `updated_at`, `check_cols` (`all` or a list), `dbt_valid_to_current`, `snapshot_meta_column_names`, `hard_deletes: ignore|invalidate|new_record`) ([tf-snap]). `dbt_valid_to_current` and `hard_deletes` exist since v1.9 ([tf-snap]).
- Validation (`dbt/artifacts/resources/v1/snapshot.py` L44-72): `strategy` and `unique_key` are required; `check` needs `check_cols`; `timestamp` needs `updated_at` and rejects `check_cols`.
- Meta columns `dbt_valid_from`, `dbt_valid_to`, `dbt_scd_id`, `dbt_updated_at`, `dbt_is_deleted`, each renamable through `snapshot_meta_column_names` (L10-16, L35-42). `dbt_is_deleted` is a string `'True'`/`'False'` and is added only with `hard_deletes: new_record` ([tf-snap]).
- dbt-duckdb snapshot merge: an `update ... set dbt_valid_to` for changed and deleted rows, then an `insert` of new versions; it does not use `MERGE` (`dbt/include/duckdb/macros/snapshot_helper.sql` L1-22).

### DuckDB 1.5 statements
- `MERGE INTO` exists since **1.4.0** (announcement 2025-09-16, [tf-ddb-140]) and needs no primary key.
  - The 1.5 page ([tf-ddb-merge]) shows: `USING <source> AS a ON (cond)` or `USING (col)`; `WHEN MATCHED [AND cond] THEN UPDATE` (bare, or `SET c = ...`) or `DELETE`; `WHEN NOT MATCHED THEN INSERT` (bare) or `INSERT BY NAME`; `WHEN NOT MATCHED BY SOURCE THEN DELETE`; `RETURNING merge_action, *`.
  - `UPDATE BY NAME`, `UPDATE SET *`, `INSERT *`, `DO NOTHING` and `ERROR` are **not documented** on that page, but dbt-duckdb emits them (`merge.sql` L122-158, L186-206).
  - Behaviour when several source rows match one target row: not documented.
- `INSERT OR REPLACE` / `INSERT OR IGNORE` are shorthands for `ON CONFLICT DO UPDATE` (all columns) / `DO NOTHING`. They need a `PRIMARY KEY` or `UNIQUE` constraint, and a conflict target when the table has several. `BY NAME` / `BY POSITION` (default). Values of another type are converted automatically ([tf-ddb-insert]).
- `CREATE OR REPLACE TABLE ... AS` is "shorthand for dropping the existing table and then creating the new one". CTAS cannot declare constraints and copies only names and types ([tf-ddb-ct]). `CREATE OR REPLACE VIEW` was not looked up.
- Transactions: `BEGIN TRANSACTION`, `COMMIT`, `ROLLBACK` = `ABORT`; snapshot isolation; statements sent together run in one implicit transaction ([tf-ddb-tx]). **DDL is not covered on the docs page.**
  - DuckDB's own test at tag v1.5.0 creates a table in a transaction, rolls back, and expects "Table ... does not exist" on both connections ([tf-ddb-txtest]).
  - dbt-duckdb relies on rolling back drops and renames on native DuckDB catalogs (`adapters.sql` L668-683).
  - Inference: DDL on native DuckDB tables is transactional; a test should confirm `DROP` and `CREATE OR REPLACE VIEW`.
- Concurrency: one read-write process per database file (file lock); optimistic concurrency control; appends never conflict; two writers updating the same row conflict ([tf-ddb-conc]).

[tf-contract]: https://docs.getdbt.com/reference/resource-configs/contract
[tf-mc]: https://docs.getdbt.com/docs/mesh/govern/model-contracts
[tf-dd-readme]: https://github.com/duckdb/dbt-duckdb/blob/master/README.md
[tf-prog]: https://docs.getdbt.com/reference/programmatic-invocations
[tf-exit]: https://docs.getdbt.com/reference/exit-codes
[tf-src]: https://docs.getdbt.com/reference/source-properties
[tf-schema]: https://docs.getdbt.com/docs/build/custom-schemas
[tf-tests]: https://docs.getdbt.com/docs/build/data-tests
[tf-testprops]: https://docs.getdbt.com/reference/resource-properties/data-tests
[tf-snap]: https://docs.getdbt.com/docs/build/snapshots
[tf-ddb-merge]: https://duckdb.org/docs/1.5/sql/statements/merge_into
[tf-ddb-140]: https://duckdb.org/2025/09/16/announcing-duckdb-140.html
[tf-ddb-insert]: https://duckdb.org/docs/1.5/sql/statements/insert
[tf-ddb-ct]: https://duckdb.org/docs/1.5/sql/statements/create_table
[tf-ddb-tx]: https://duckdb.org/docs/1.5/sql/statements/transactions
[tf-ddb-txtest]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.0/test/sql/transactions/test_basic_transactions.test
[tf-ddb-conc]: https://duckdb.org/docs/1.5/connect/concurrency
[tf-ddb-text]: https://duckdb.org/docs/1.5/sql/data_types/text
[tf-ddb-agg]: https://duckdb.org/docs/1.5/sql/functions/aggregates

## Sign-off: Git signatures, GitHub REST API, CODEOWNERS (retrieved 2026-12-21)

All facts retrieved 2026-12-21 for the `signoff` problem. Local Git is 2.53, so Git behaviour is taken from the source and tests at tag **v2.53.0** (paths relative to the repository root of that tag). OpenSSH behaviour comes from the OpenBSD-current man pages (dated 2026-12-18/19) and the `ssh-keygen.c` source at tag `V_10_0_P2`. All source was **read, not run**, so behaviour that matters needs a test. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say.

### Git: `%G?` and the other signature placeholders
- The docs list these values ([so-pretty], last changed in 2.54.0): `G` good (valid); `B` bad; `U` good with unknown validity; `X` good but expired; `Y` good, made by an expired key; `R` good, made by a revoked key; `E` cannot be checked (for example a missing key); `N` no signature.
- **For SSH, only `G`, `U`, `B` and `N` can occur.** `parse_ssh_output` (`gpg-interface.c`) sets only `G` or `B` ([so-gpgc]):
  - `Good "git" signature for <principal> ...` (key found in the allowed signers file): result `G`, trust `fully`, signer = principal.
  - `Good "git" signature with <type> key <fp>` (key **not** in the allowed signers file; output of `check-novalidate`): result `G`, trust `undefined`, no signer.
  - Any other output: `B`.
  - `X`, `Y`, `R` and `E` come only from GPG status lines (`EXPSIG`, `EXPKEYSIG`, `REVKEYSIG`, `ERRSIG`) ([so-gpgc]).
- `pretty.c` prints `U` for a `G` result whose trust is `undefined` or `never`, otherwise `G` ([so-prettyc]). So **an SSH signature from a key that is not in the allowed signers file shows `U`, not `E`**. Git's own tests confirm this ([so-t7528]):
  - good: `%G?` = `G`, `%GK` = `%GF` = fingerprint, `%GS` = `principal with number 1`, `%GP` empty, `%GT` = `fully`
  - untrusted key: `U`, `%GS` empty, `%GK` = `%GF` = fingerprint, `%GT` = `undefined`
  - forged: `B` and every other field empty; unsigned: `N`
- `%GS` for SSH is the **principal from the allowed signers line** that verified. `%GK` and `%GF` are the same string, the key fingerprint (`SHA256:...`) taken from the ssh-keygen output. `%GP` is never set for SSH. `%GT` prints one of `undefined`, `never`, `marginal`, `fully`, `ultimate` ([so-gpgc]).
- Inference, not covered by Git's tests:
  - A key outside its `valid-after`/`valid-before` window gives `U`, not `Y`: `find-principals` finds no match, so Git falls back to `check-novalidate`.
  - A key in `gpg.ssh.revocationFile` gives `B` ([so-gpgcfg]: "treated as trust level never", signatures "invalid").
  - **When `gpg.ssh.allowedSignersFile` is not set, Git prints the error "gpg.ssh.allowedSignersFile needs to be configured and exist for ssh signature verification". `check_signature` then returns before parsing, with the result still `N`, so a signed commit shows `N`.**
- **Verification time is the commit's own committer timestamp** (the `tagger` timestamp for tags), passed as `-Overify-time=%Y%m%d%H%M%S` in local time to `find-principals`, `verify` and `check-novalidate` ([so-gpgc]). So `valid-after` and `valid-before` are judged against a date the signer writes into the commit. Inference: to stop trusting a key, remove its line or use `gpg.ssh.revocationFile`; an expiry date is not enough.
- Git always signs and verifies SSH signatures with namespace `-n git` ([so-gpgc]).

### Git: `verify-commit`
- Synopsis `git verify-commit [-v | --verbose] [--raw] <commit>...` ([so-verify]).
  - `--raw` prints "the raw gpg status output to standard error". For SSH, `gpg_status` is a copy of the ssh-keygen output, so `--raw` prints the same text as the normal output, on **stderr** ([so-gpgc]).
  - `-v` prints the commit object to **stdout** first.
- Exit status (not documented on the page; from `builtin/verify-commit.c` [so-verifyc]): **0** when every commit verifies, **1** when any fails, including an unknown commit.
- `check_signature` succeeds only when the result is `G` and the trust is at least `gpg.minTrustLevel` (default `undefined`; `marginal` for merges) ([so-gpgc], [so-gpgcfg]). For SSH, a key missing from the allowed signers file makes the verifier return -1 ("Fail on unknown keys"), so `verify-commit` exits 1 whatever the minimum trust ([so-t7528]: "verify-commit exits failure on untrusted signature").
- Inference: `git log --format=%G?` never fails, so a check has to require `%G?` = `G` **and** `%GS` = the expected principal.

### Git: configuration for SSH signatures
- **Verification does not need `gpg.format`.** Git picks the format from the signature header (`-----BEGIN SSH SIGNATURE-----` means ssh). `gpg.format` is used only for signing ([so-gpgc]), and Git's verification tests set only `gpg.ssh.allowedSignersFile` ([so-t7528]).
- `gpg.ssh.allowedSignersFile` ([so-gpgcfg]):
  - The file lists trusted public keys with their principals. A match gets trust `fully`.
  - It supports key lifetimes (OpenSSH 8.8 or later) and CA keys. `find-principals` needs OpenSSH 8.2p1 or later ([so-gpgc]).
  - It must be configured **and exist**.
- **Relative path:** the value goes through `git_config_pathname` and `interpolate_path` ([so-configc], [so-pathc]):
  - Only `~/`, `~user/` and `%(prefix)/` are expanded; `:(optional)` is allowed ([so-gitconfig]).
  - Any other relative path is handed **unchanged** to `ssh-keygen -f`, which runs in Git's working directory.
  - Git changes into the top of the work tree when it discovers the repository from a subdirectory (`setup.c`, case `GIT_DIR_DISCOVERED` [so-setupc]). It does not change directory when `GIT_DIR` is set explicitly.
  - Inference: `git -c gpg.ssh.allowedSignersFile=governance/allowed_signers log ...` resolves the path from the work-tree root under normal discovery, but from the caller's directory when `GIT_DIR` is set. **Pass an absolute path.**
- The file is read from the working tree **at verification time**. Git has no notion of the version of the file at the time of the commit (inference from the code path above).
- Signing ([so-usercfg], [so-gpgc]):
  - `gpg.format=ssh` is required for signing.
  - `user.signingKey` can be:
    - a path to the private key;
    - a path to the public key, when its private half is in ssh-agent;
    - `key::<public key>` (the private key must be in ssh-agent; Git then adds `-U`).
    - The deprecated bare `ssh-...` form also works.
  - `~` is expanded. Git runs `ssh-keygen -Y sign -n git -f <path>` on a temporary file. `-S` on `git commit` or `commit.gpgSign=true` turns signing on.
  - Inference for tests: `git -c gpg.format=ssh -c user.signingKey=<abs path to private key> commit -S -m ...` signs with that file.
- `ssh-keygen -Y sign` and the agent (`sig_sign` in `ssh-keygen.c` [so-keygenc]):
  - It loads the public key for `-f`. If an agent socket exists and the agent **holds that key**, it signs through the agent, **even when `-f` names a private key file**.
  - Otherwise it loads the private key file, first with an empty passphrase, then with a prompt.
  - **No agent is needed for a key file without a passphrase.** Inference: unset `SSH_AUTH_SOCK` in tests to keep the user's agent out.
  - The man page states that `-f` "may refer to either a private key, or a public key with the private half available via ssh-agent" ([so-keygen]).
- Throwaway key: `ssh-keygen -t ed25519 -N "" -f <path> -C <comment>`. `-t` is the key type, `-N` the new passphrase (empty string = none), `-f` the file name, `-C` the comment ([so-keygen]). Inference: it writes `<path>` and `<path>.pub`; the man page only calls `-f` "the filename of the key file".

### OpenSSH: allowed signers file (ssh-keygen(1), section ALLOWED SIGNERS [so-keygen])
- One key per line with these space-separated fields: `principals`, `options` (optional), `keytype`, base64 key. Empty lines and lines starting with `#` are ignored. Modelled on the `authorized_keys` format.
- `principals` is a comma-separated pattern-list of `USER@DOMAIN`-style identities.
- Options (keywords are case-insensitive):
  - `cert-authority`: the key is a CA.
  - `namespaces="<pattern-list>"`: the namespaces accepted. Git uses `git`.
  - `valid-after="<ts>"` and `valid-before="<ts>"`: the key is valid from or until that time. Timestamps are `YYYYMMDD[Z]` or `YYYYMMDDHHMM[SS][Z]`, read in the system time zone unless they end in `Z` (UTC).
  - `touch-required` / `no-touch-required` and `verify-required` / `no-verify-required`: FIDO keys only.
- Example from the man page:
  ```
  user1@example.com,user2@example.com ssh-rsa AAAAX1...
  *@example.com cert-authority ssh-ed25519 AAAB4...
  user2@example.com namespaces="file" ssh-ed25519 AAA41...
  user3@example.com touch-required sk-ssh-ed25519@openssh.com AAAAG...
  ```
  Inference: the line `<principal> namespaces="git" ssh-ed25519 <key>` limits a sign-off key to Git signatures.
- `-Y verify` returns zero only for "successful verification by an authorized signer". `-Y check-novalidate` checks the structure of the signature only. `-Y find-principals` prints the matching principals on stdout; its exit status is not documented.

### OpenSSH: what a signature guarantees
- **FIDO (`ed25519-sk`):** "FIDO authenticators generally require the user to explicitly authorise operations by touching or tapping them". A key generated with `-O no-touch-required` does not. `-O verify-required` asks for user verification (PIN) on each signature. In the allowed signers file, `touch-required` and `verify-required` make the verifier demand these flags ([so-keygen]).
- **Passphrase-protected key file:** the passphrase protects the file. Once the key is loaded into ssh-agent, `ssh-keygen -Y sign` signs through the agent **without prompting**, even when `user.signingKey` names the private key file ([so-keygenc]). `ssh-add -c` asks for confirmation through ssh-askpass; the man page says "before being used for authentication" and does not mention signing ([so-add]). `ssh-agent(1)` does not document prompting ([so-agent]).
- Inference: a signature from a file key proves possession of the key, not that a human acted. Only a FIDO key with touch (or PIN) required by the allowed signers line proves presence for each signature.

### GitHub: merge methods and commit signatures
- **Rebase and merge:** "the commits in the head branch are added to the base branch without commit signature verification"; GitHub "doesn't have access to the committer's private signing keys". It "always updates the committer information and creates new commit SHAs" ([so-ghmerge], [so-ghsig]).
- **Squash and merge:** the commits are squashed into one, and the original SHAs are lost ([so-ghmerge]). "unsigned commits on the head branch can block a squash merge, even though GitHub would sign the final squash commit" ([so-ghprot]). GitHub signs commits made in the web interface with GPG, using the key published at `https://github.com/web-flow.gpg` ([so-ghsig]).
- **Merge commit:** "all commits from the feature branch are added to the base branch in a merge commit" ([so-ghmerge]). Inference: the original commits, with their signatures, stay in the history; the docs say nothing about signatures for this method.
- Consequence (inference): after a squash or a rebase merge, the commit that carries a sign-off record on the base branch is signed by GitHub (`web-flow`) or not signed at all. Edits through the PR web UI are signed by `web-flow` too. See Q-045.
- Other facts: GitHub verifies SSH signatures against signing keys added to the user's account, which needs Git 2.34 or later. A verified status persists and is not re-verified later. Vigilant mode is off by default ([so-ghsig]).

### GitHub REST API
- **Versions** ([so-apiver]): `2026-03-10` (latest) and `2022-11-28`.
  - **A request without `X-GitHub-Api-Version` uses `2022-11-28`.**
  - An unsupported version returns `410 Gone`.
  - A previous version stays supported for at least 24 months after a new one ([so-apibreak]).
  - `2026-03-10` removes, among others, `merge_commit_sha` and the singular `assignee` from pull request responses ([so-apibreak]).
- Headers: `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2026-03-10`, `Authorization: Bearer <token>` ([so-pulls]).
- **Get a pull request:** `GET /repos/{owner}/{repo}/pulls/{pull_number}` ([so-pulls]).
  - Fields: `number`, `state` (`open` | `closed`), `merged` (boolean), `merged_at`, `draft`, `user.login`, `head.sha`, `head.ref`, `base.ref`, `html_url`.
  - `mergeable` is a boolean, or null while GitHub is still computing it.
  - Status codes: 200, 304, 404, 406, 422, 500, 503.
  - Fine-grained token permission: "Pull requests" read ([so-fgperm]).
  - Schema: `state` is a required string, enum `open` | `closed`; `merged` is a required boolean; `merged_at` is a required string or null (date-time). The schema is the same for `2022-11-28` and `2026-03-10`; the breaking changes page does not touch these fields ([so-pulls], [so-apibreak]).
  - **Merged against closed:** the docs do not say in words how to tell a closed, unmerged PR from a merged one. `state` is `closed` for both. Inference from the schema: `merged` (`true` | `false`) is the direct field on this endpoint; `merged_at` is null when not merged. The documented check is `GET /repos/{owner}/{repo}/pulls/{pull_number}/merge`: 204 "if pull request has been merged", 404 "if pull request has not been merged" ([so-pulls]).
  - **List pull requests** (`GET /repos/{owner}/{repo}/pulls`) has no `merged` field, only `merged_at` ([so-pulls]). Code that reads list items must use `merged_at`.
- **List pull requests files:** `GET /repos/{owner}/{repo}/pulls/{pull_number}/files` ([so-pulls]).
  - "Responses include a maximum of 3000 files. The paginated response returns 30 files per page by default."
  - `per_page` defaults to 30, maximum 100; `page` defaults to 1. The endpoint page does not mention the `link` header; the general pagination rules apply ([so-paging]): next pages come from `link`, which is omitted when everything fits on one page. A `per_page` above the maximum is cut to the maximum without an error.
  - Item fields (diff entry): required `sha` (string or null), `filename`, `status`, `additions`, `deletions`, `changes`, `blob_url`, `raw_url`, `contents_url`; optional `patch` and `previous_filename` (string).
  - `status` enum: `added`, `removed`, `modified`, `renamed`, `copied`, `changed`, `unchanged`.
  - The docs do not say when `previous_filename` is present. Inference: it is set for `renamed` (and possibly `copied`) entries; treat it as optional.
  - Inference: a PR touching more than 3000 files gives an incomplete list without an error, so a check that relies on this list must refuse PRs at or over 3000 files.
  - Fine-grained permission: "Pull requests" read ([so-fgperm]).
- **List reviews:** `GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews` ([so-reviews]).
  - "The list of reviews returns in chronological order." Only status 200 is listed.
  - `per_page` defaults to 30, maximum 100; `page` defaults to 1.
  - Fields: `id`, `node_id`, `user` (`login`), `body`, `state`, `html_url`, `pull_request_url`, `submitted_at`, `commit_id`, `author_association`.
  - **The REST schema gives `state` as a plain string, with no enum and no example.** The GraphQL enum `PullRequestReviewState` lists `APPROVED`, `CHANGES_REQUESTED`, `COMMENTED`, `DISMISSED`, `PENDING` ([so-gqlpulls]). Inference: REST uses the same values. See Q-047.
  - Creating a review takes `event`: `APPROVE` | `REQUEST_CHANGES` | `COMMENT`. Left blank, the review is `PENDING`, which is "not submitted". Dismissing takes `event: DISMISS`.
  - Fine-grained permission: "Pull requests" read ([so-fgperm]).
- **Pagination** ([so-paging]):
  - The `link` header holds entries of the form `<url>; rel="next"`, separated by commas; `rel` is `prev`, `next`, `last` or `first`.
  - The header is omitted when everything fits on one page.
  - `per_page` maximum is 100 for most endpoints.
- **List team members:** `GET /orgs/{org}/teams/{team_slug}/members` ([so-teams]).
  - "Team members will include the members of child teams." The team must be visible to the caller.
  - `role` takes `member`, `maintainer` or `all` (default `all`). `per_page` defaults to 30, maximum 100; `page` defaults to 1. Only status 200 is listed.
  - Item fields: `login`, `id`, `node_id`, `type`, `site_admin`, the `*_url` fields; optionally `name` and `email`.
  - Permissions: OAuth scope `read:org`; fine-grained "Members" (organization) read ([so-fgperm]).
  - `GET /orgs/{org}/teams/{team_slug}/memberships/{username}` returns `role` (`member` | `maintainer`; organization owners show as `maintainer`) and `state` (`active` | `pending`), or 404 when the user is not a member.
- **Create a pull request:** `POST /repos/{owner}/{repo}/pulls` ([so-pulls]).
  - Body: `head` and `base` are required. `title` is required unless `issue` is given. Optional: `body`, `draft`, `maintainer_can_modify`, `head_repo`, `issue`.
  - Returns 201 with `number` and `html_url`; errors 403 and 422.
  - Fine-grained permission: "Pull requests" write ([so-fgperm]).
- **Self-approval:** "Pull request authors cannot approve their own pull requests." The reviewers sidebar shows "approvals from people with write or admin permissions that count toward merge requirements" ([so-approve]). The REST reviews page does not mention the rule or an error for it ([so-reviews]). Inference: a mocked forge should refuse or ignore an `APPROVED` review by `user.login` = PR author, and count only reviewers with write access.

### CODEOWNERS ([so-codeowners])
- **Location:** `.github/`, the root or `docs/`. "GitHub will search for them in that order and use the first one it finds." The file must be on the **base branch** of the pull request.
- **Size:** "CODEOWNERS files must be under 3 MB in size". A larger file is not loaded.
- **Owners:**
  - `@username`, `@org/team-name`, or an email address added to a user's account.
  - "Users and teams must have explicit write access to the repository, even if the team's members already have access." A team must also be visible.
  - An owner that does not exist or lacks access is not assigned.
- **Patterns:** "follows most of the same rules used in gitignore files". **Not supported:** escaping a leading `#` with `\`, negation with `!`, and character ranges with `[ ]`.
  - "the last matching pattern takes the most precedence".
  - Paths are case sensitive.
  - Examples from the docs: `docs/*` matches `docs/getting-started.md` but not deeper files; `apps/` matches an `apps` directory anywhere; `/docs/` matches the root `docs` directory and all subdirectories; `**/logs` matches any `logs` directory.
- **Lines:** `#` starts a comment, and an inline comment after the owners is allowed. A pattern with no owners leaves the path without code owners. **A line with invalid syntax is skipped**, without failing the file.
- "Require review from Code Owners" (branch protection): approval from any one of the owners is enough.
- Syntax errors can be read with `GET /repos/{owner}/{repo}/codeowners/errors?ref=<branch>`. The response has `errors[]` with `line`, `column`, `kind`, `message`, `path`, `source`, `suggestion` ([so-coerrors]).
- Inference for GOV-004: if a second CODEOWNERS file exists in the root or `docs/`, it is ignored while `.github/CODEOWNERS` exists. Combined with the self-approval rule, in profile `solo` a required code-owner review can never come from the only human, who is also the author.

[so-pretty]: https://git-scm.com/docs/pretty-formats
[so-verify]: https://git-scm.com/docs/git-verify-commit
[so-gitconfig]: https://git-scm.com/docs/git-config
[so-gpgcfg]: https://raw.githubusercontent.com/git/git/v2.53.0/Documentation/config/gpg.adoc
[so-usercfg]: https://raw.githubusercontent.com/git/git/v2.53.0/Documentation/config/user.adoc
[so-gpgc]: https://raw.githubusercontent.com/git/git/v2.53.0/gpg-interface.c
[so-prettyc]: https://raw.githubusercontent.com/git/git/v2.53.0/pretty.c
[so-verifyc]: https://raw.githubusercontent.com/git/git/v2.53.0/builtin/verify-commit.c
[so-t7528]: https://raw.githubusercontent.com/git/git/v2.53.0/t/t7528-signed-commit-ssh.sh
[so-configc]: https://raw.githubusercontent.com/git/git/v2.53.0/config.c
[so-pathc]: https://raw.githubusercontent.com/git/git/v2.53.0/path.c
[so-setupc]: https://raw.githubusercontent.com/git/git/v2.53.0/setup.c
[so-keygen]: https://man.openbsd.org/ssh-keygen.1
[so-keygenc]: https://raw.githubusercontent.com/openssh/openssh-portable/V_10_0_P2/ssh-keygen.c
[so-add]: https://man.openbsd.org/ssh-add.1
[so-agent]: https://man.openbsd.org/ssh-agent.1
[so-ghsig]: https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification
[so-ghmerge]: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/about-merge-methods-on-github
[so-ghprot]: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches
[so-apiver]: https://docs.github.com/en/rest/about-the-rest-api/api-versions
[so-apibreak]: https://docs.github.com/en/rest/about-the-rest-api/breaking-changes
[so-pulls]: https://docs.github.com/en/rest/pulls/pulls
[so-reviews]: https://docs.github.com/en/rest/pulls/reviews
[so-gqlpulls]: https://docs.github.com/en/graphql/reference/pulls
[so-paging]: https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
[so-teams]: https://docs.github.com/en/rest/teams/members
[so-fgperm]: https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens
[so-approve]: https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/approving-a-pull-request-with-required-reviews
[so-codeowners]: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners
[so-coerrors]: https://docs.github.com/en/rest/repos/repos#list-codeowners-errors

## Pack version pins: SemVer, npm and Cargo ranges (retrieved 2026-12-22)

All facts retrieved 2026-12-22 for the `pack-framework` problem. SemVer is the 2.0.0 spec page. npm is the node-semver README and `classes/range.js` at tag **v7.8.6** (published 2026-11-02, the newest 7.x release; v6.3.2 and v5.7.3 were published the same day as backports). The Cargo page is hosted docs without a version tag; the Rust `semver` crate docs are for **1.0.28**. Source code was read, not run. "Derived" marks an expansion that the docs do not list literally but that follows from the stated rule and, for npm, from `replaceCaret`/`replaceTilde` in `range.js`. "Not documented" means the pages read do not say.

### Semantic Versioning 2.0.0 [pv-semver]
- Grammar (BNF): `<valid semver> ::= <version core> | <version core> "-" <pre-release> | <version core> "+" <build> | <version core> "-" <pre-release> "+" <build>`; `<version core> ::= <major> "." <minor> "." <patch>`.
- Core: X.Y.Z, non-negative integers, no leading zeros (item 2). Pre-release: hyphen plus dot-separated identifiers of `[0-9A-Za-z-]`, not empty, numeric identifiers without leading zeros (item 9). Build metadata: plus sign plus dot-separated identifiers of `[0-9A-Za-z-]` (item 10).
- Precedence (item 11): compare major, minor, patch numerically; a pre-release has lower precedence than its normal version (`1.0.0-alpha < 1.0.0`). Pre-release identifiers are compared left to right: digits-only numerically, others in ASCII order, numeric lower than non-numeric, and a longer set wins when all earlier identifiers are equal. Official chain: `1.0.0-alpha < 1.0.0-alpha.1 < 1.0.0-alpha.beta < 1.0.0-beta < 1.0.0-beta.2 < 1.0.0-beta.11 < 1.0.0-rc.1 < 1.0.0`.
- **Build metadata MUST be ignored when determining precedence** (item 10).
- 0.y.z: "Major version zero (0.y.z) is for initial development. Anything MAY change at any time." (item 4). "Version 1.0.0 defines the public API." (item 5). The FAQ suggests starting at 0.1.0 and incrementing the minor for each release. SemVer itself defines no range syntax (`^`, `~`, comma); those come from the tools below.

### Caret, tilde and comparison ranges
| Requirement | npm node-semver v7.8.6 [pv-npm] | Cargo [pv-cargo] |
| --- | --- | --- |
| `^1.2.3` | `>=1.2.3 <2.0.0-0` | `>=1.2.3, <2.0.0` |
| `^1.2` | `>=1.2.0 <2.0.0-0` (derived; listed as `^1.2.x`) | `>=1.2.0, <2.0.0` |
| `^1` | `>=1.0.0 <2.0.0-0` (derived; listed as `^1.x`) | `>=1.0.0, <2.0.0` |
| `^0.2.3` | `>=0.2.3 <0.3.0-0` | `>=0.2.3, <0.3.0` |
| `^0.2` | `>=0.2.0 <0.3.0-0` (derived from `replaceCaret`: patch is x and major is 0) | `>=0.2.0, <0.3.0` |
| `^0.0.3` | `>=0.0.3 <0.0.4-0` | `>=0.0.3, <0.0.4` |
| `^0.0` | `>=0.0.0 <0.1.0-0` | `>=0.0.0, <0.1.0` |
| `^0` | `>=0.0.0 <1.0.0-0` (listed as `^0.x`) | `>=0.0.0, <1.0.0` |
| `~1.2.3` | `>=1.2.3 <1.3.0-0` | `>=1.2.3, <1.3.0` |
| `~1.2` | `>=1.2.0 <1.3.0-0` | `>=1.2.0, <1.3.0` |
| `~1` | `>=1.0.0 <2.0.0-0` | `>=1.0.0, <2.0.0` |
| `~0.2` | `>=0.2.0 <0.3.0-0` | `>=0.2.0, <0.3.0` (derived: "major and minor version, only patch-level changes") |
| bare `1.2.3` | **exact**: "If no operator is specified, then equality is assumed" | **caret**: `1.2.3` := `>=1.2.3, <2.0.0`; `log = "^1.2.3"` is "exactly equivalent" to `log = "1.2.3"` |
| exact | `=1.2.3` (or bare) | `=1.2.3` |
| AND of comparators | whitespace: `>=0.1.0 <0.2.0`; `\|\|` is OR | **comma**: `>= 1.2, < 1.5`; "All requirements must be satisfied" |

- Both define caret the same way: changes that do not modify the left-most non-zero component (npm README; Cargo "left-most non-zero major/minor/patch component is the same"). Cargo notes this differs from SemVer, which treats every pre-1.0.0 version as incompatible.
- The comma belongs to Cargo. The Rust `semver` crate defines `VersionReq` as `*` or "one or more comma-separated comparators", their intersection, for example `>=1.0.0, <1.8` [pv-rs-semver]. The npm README never uses a comma as a separator; whether node-semver accepts `>=0.1,<0.2` is not documented.
- npm writes upper bounds as `<X.Y.Z-0` (the lowest pre-release of the bound). Cargo writes `<X.Y.Z`. Under the default pre-release rule below the effect on matching is the same: neither range admits a pre-release of the upper bound.
- Missing components: npm treats a missing minor or patch as `x` (`1.2` := `1.2.x`). As a plain comparator npm `1.2` therefore means `>=1.2.0 <1.3.0-0`, not caret. In Cargo `1.2` is a caret requirement (`>=1.2.0, <2.0.0`).

### Pre-release matching
- npm: a version with a pre-release tag satisfies a comparator set only if at least one comparator in that set has a pre-release tag on the **same `[major, minor, patch]`**. `>1.2.3-alpha.3` matches `1.2.3-alpha.7`, not `3.4.5-alpha.9`; `3.4.5` matches. The option `includePrerelease` (default false) turns the rule off; `testSet` in `range.js` implements it [pv-npm], [pv-npm-range].
- Cargo: "Version requirements exclude pre-release versions, such as `1.0.0-alpha`, unless specifically asked for". `foo = "1.0"` does **not** match `1.0.0-alpha`. `1.0.0-alpha` may update to `1.0.0-beta` (same release version only, not `1.0.1-alpha`) and to released `1.0.0` or `1.2.0` [pv-cargo]. The `semver` crate states the same-tuple rule: a `VersionReq` matches a pre-release only if one comparator has the same major, minor and patch and a non-empty pre-release; `*` matches no pre-release [pv-rs-semver].
- So **`^1.0` does not match `1.1.0-beta.1` in either tool**, and `^1.0` does not match `1.0.0-alpha` either. `^1.2.3-beta.2` matches `1.2.3-beta.4` and `1.2.5`, but not `1.2.4-beta.1` (npm example; the same follows from the Cargo rule).

### Interpretation shared by both (for the harness resolver)
- Caret and tilde, full or partial (`^1.2.3`, `^1.2`, `^1`, `^0.2.3`, `^0.2`, `^0.0.3`, `^0.0`, `^0`, `~1.2.3`, `~1.2`, `~1`, `~0.2`): the expansions in the table agree in both tools; take them as written, with an exclusive upper bound.
- Pre-releases: excluded unless a comparator in the requirement names a pre-release with the same major, minor and patch. Build metadata is ignored when comparing (SemVer item 10).
- Exact: `=1.2.3` means exact in both tools. **Bare `1.2.3` has opposite meanings** (npm exact, Cargo caret); no shared interpretation exists, so the harness has to choose one or reject the bare form.
- AND: the comma form `>=0.1,<0.2` is Cargo's syntax (whitespace around the comma allowed, as in `>= 1.2, < 1.5`). npm uses whitespace for AND and has no comma form.

[pv-semver]: https://semver.org/spec/v2.0.0.html
[pv-npm]: https://github.com/npm/node-semver/blob/v7.8.6/README.md
[pv-npm-range]: https://github.com/npm/node-semver/blob/v7.8.6/classes/range.js
[pv-cargo]: https://doc.rust-lang.org/cargo/reference/specifying-dependencies.html
[pv-rs-semver]: https://docs.rs/semver/1.0.28/semver/struct.VersionReq.html

## Industry data models: Databricks and Microsoft CDM (retrieved 2026-12-22)

All facts retrieved 2026-12-22 to plan the domain coverage of industry packs. Sources are license files, READMEs and GitHub API metadata read from the default branch (neither the Databricks nor the CDM repo has a release tag for its models), plus vendor docs pages. Quotes are verbatim fragments. This records what the texts say; it is not legal advice. "Not verified" means the pages read do not say.

### Databricks industry data models [idm-db-repo]
- What exists: the GitHub repo `databricks-industry-solutions/lakehouse-industry-data-models`. The README says "These example models are auto-generated and provided as-is for reference." and calls them "a complete, Databricks-native data-modeling system". Stated counts: 40 industries, 80 models (an MVM "Minimum Viable Model" and an ECM "Expanded Coverage Model" per industry), 23,092 tables, 885,842 attributes. The industry index lists 42 industries (P&C Insurance and Asset Management are added to the original 40). The blog announcing them is dated 2026-06-10 and names the repo `databricks-industry-solutions/databricks-industry-data-models` (older name) [idm-db-blog]. Each model ships as `model.json` plus SQL DDL, DBML and RDF/Turtle and installs into Unity Catalog [idm-db-blog].
- Hierarchy: division, then domain, then sub-domain, then product (table), then attribute. The README counts 722 domains in the ECM set and 524 in the MVM set; it does not list domain names. The financial services page names three divisions, "Operations", "Business" and "Corporate", and gives counts only (Banking ECM/MVM 19/17 domains, 501/227 products; Payments & Fintech 18/15; Health Insurance 19/15; Life Insurance 19/15) [idm-db-fsi]. Domain names are inside the repo files, which are Licensed Materials (below).
- Industries (README, verbatim names, grouped as in the README):
  - Financial Services & Insurance: Banking; Payments & Fintech; Health Insurance; Life Insurance; Property & Casualty Insurance; Asset Management
  - Healthcare & Life Sciences: Healthcare; Pharmaceuticals; Genomics & Biotech; Clinical Trials
  - Travel & Logistics: Airlines; Travel & Hospitality; Transport & Shipping; Shipping Ports
  - Energy & Resources: Oil & Gas; Energy & Utilities; Mining; Water Utilities
  - Public Sector & Services: Education; NGO; Legal; Waste Management; Staffing & HR; Real Estate
  - Communications, Media & Entertainment: Telecommunication; Media & Broadcasting; Sports & Entertainment; Gaming; Advertising
  - Retail & Consumer: Retail; Grocery; Ecommerce; Consumer Goods; Apparel & Fashion; Food & Beverage; Restaurants
  - Manufacturing & Industrial: Manufacturing; Chemical Manufacturing; Semiconductors; Automotive; Construction; Agriculture
- License of the repo: `LICENSE.md` is the **"DB license"** [idm-db-lic], the same text as the page at databricks.com/legal/db-license [idm-db-lic-web]:
  - "Licensed Materials": "The source code, object code, data, and/or other works to which this license applies."
  - "Agreement": "The agreement between Databricks, Inc., and you governing the use of the Databricks Services"; "Databricks Services" is defined by reference to the Master Cloud Services Agreement (MCSA).
  - **Platform restriction**: "You may not use the Licensed Materials except in connection with your use of the Databricks Services pursuant to the Agreement."
  - Redistribution: "You may redistribute and sublicense the Licensed Materials so long as all use is in compliance with these terms." Modified files must carry "prominent notices stating that you changed the files".
  - Termination (summary): ends automatically on breach or when the Agreement terminates; Databricks may also end it on notice; you must then delete the Licensed Materials.
- `NOTICE.md` [idm-db-notice]: copyright Databricks, Inc. 2025; using the repo and notebooks means consenting to Databricks collecting usage and tracking information. Its clinical crosswalks "contain only attribute and element name mappings" derived from CDISC COSMoS (MIT), CDISC DDF-RA/USDM (MIT; docs CC-BY-4.0), OHDSI OMOP CDM v5.4 (Apache 2.0) and HL7 FHIR R4 element paths (CC0 1.0).
- Solution Accelerators: the org `databricks-industry-solutions` describes them as "fully functional notebooks". Two license texts are in use:
  - Current repos (example `many-model-forecasting`) carry the same "DB license" with the same Databricks Services restriction [idm-db-mmf].
  - Older repos (example `diy-llm-qa-bot`, archived, "Copyright (2022) Databricks, Inc.") carry the older "Databricks License": "This library (the "Software") may not be used except in connection with the Licensee's use of the Databricks Platform Services pursuant to an Agreement (defined below) between Licensee (defined below) and Databricks, Inc."; "you may not make derivative works of Software"; "the Software constitutes Databricks Confidential Information under the Agreement." [idm-db-old]
  - Some repos use an open license (the org page shows `production-line-copilot` as Apache-2.0); check each repo.
- Databricks website pages (architecture pages that show division names and counts) fall under the Terms of Use, "Last Updated May 25, 2018" as the page states: a license "solely for informational purposes and solely for personal or internal business use"; "you may not copy, collect, modify, create derivative works or uses of, translate, distribute, transmit, publish"; and no "database of any type by systematically downloading and storing any Content" [idm-db-tou].
- Brickbuilder Solutions are partner-built offerings (program launched March 2022), not Databricks-published models; no Databricks-published Marketplace listing of industry data models was found. Their licenses are not verified [idm-db-brick].
- Deriving names: none of the texts read has a clause about domain or subject-area names, either allowing or forbidding them. The DB license restricts any "use" of the Licensed Materials, and the website terms forbid copying or collecting content.

### Microsoft Common Data Model [idm-cdm-repo]
- Licenses (README "Legal Notices"): "Microsoft and any contributors grant you a license to the Microsoft documentation and other content in this repository under the Creative Commons Attribution 4.0 International Public License, see the LICENSE file, and grant you a license to any code in the repository under the MIT License, see the LICENSE-CODE file." Also: "The licenses for this project do not grant you rights to use any Microsoft names, logos, or trademarks."
  - `LICENSE` = CC BY 4.0 legal code [idm-cdm-lic]. Attribution (3(a)(1)): "If You Share the Licensed Material (including in modified form), You must:" keep, if supplied, the creator identification, "a copyright notice;", "a notice that refers to this Public License;", "a notice that refers to the disclaimer of warranties;", "a URI or hyperlink to the Licensed Material to the extent reasonably practicable;"; "(b) indicate if You modified the Licensed Material and retain an indication of any previous modifications"; "(c) indicate the Licensed Material is licensed under this Public License, and include the text of, or the URI or hyperlink to, this Public License." 3(a)(2): conditions may be met "in any reasonable manner based on the medium, means, and context".
  - `LICENSE-CODE` = "The MIT License (MIT)", "Copyright (c) Microsoft Corporation" [idm-cdm-mit].
  - Not stated: whether the `schemaDocuments/**/*.cdm.json` files count as "other content" (CC BY 4.0) or "code" (MIT). GitHub's repo metadata reports `CC-BY-4.0`. `schemaDocuments/` has no license file of its own. `ThirdPartyNotices.txt` lists only JS libraries (MIT; one with none supplied) and no industry standard.
  - No platform restriction appears in either license.
- Maintenance: repo not archived; created 2018-01-20; last commit 2025-01-22 ("Add missing projections ..."), previous release commit 2024-02-23 [idm-cdm-api]. README: "The CDM Schema Store will be shut down by end of March '24"; SDK 1.7.1+ bundles foundational definitions "but not the application schemas"; users of older SDKs must upgrade. Learn landing page updated 2024-10-02 [idm-cdm-learn].
- Areas in the open repo (`schemaDocuments/`, folder names verbatim):
  - Top level: `core`, `cdmfoundation`, `extensions`, `manifests`, `CustomerInsightsJourneys`, `FinancialServices`, `Healthcare`, `Marketing`, `Retail`, `Sustainability`.
  - `core/applicationCommon` (Account, Contact, Activity, Currency, BusinessUnit, Goal, SLA, Territory, User ...) then `foundationCommon` (Product, PriceList, Unit, BookableResource, Company ...) with `crmCommon`, `financialCommon`, `productInsights`.
  - `crmCommon`: `sales`, `service`, `projectCommon`, `solutions` (`customerInsights`, `marketing`, `portals`), `accelerators`.
  - `crmCommon/accelerators` in GitHub: `automotive`, `education` (`higherEducation`), `financialServices` (`banking`), `healthCare` (`electronicMedicalRecords`), `nonProfit`. Learn lists only automotive, education, healthCare [idm-cdm-acc].
  - `core/operationsCommon` (Dynamics 365 finance and operations): `Entities` and `Tables`, each with `Commerce`, `Common`, `Finance`, `HumanResources`, `ProfessionalServices`, `SupplyChain`, `System` [idm-cdm-ops].
  - `FinancialServices`: `FinancialServicesCommonDataModel`, `LoanOnboardingDataModel`, `PropertyandCasualtyDataModel`, `RetailBankingCoreDataModel`.
  - `Healthcare`: `Administration`, `Application`, `AzureAPIforFHIRsupport`, `Clinical`, `Diagnostics`, `Financial`, `Foundational`, `Medication`, `Workflow`.
  - `Retail`: `Activities`, `Asset`, `Commerce`, `Common`, `SOAClienteling`, `SOACommon`, `Visits`.
  - `Sustainability`: `CloudforSustainabilityCarbonDataModel`, `...SharedDataModel`, `...WasteDataModel`, `...WaterDataModel`.
  - Learn also shows `core/industryCommon`, described as entities "related to or are derived from solutions offered by Microsoft"; no matching `core/industryCommon` folder was seen in GitHub `core/` (only `applicationCommon`, `operationsCommon`) [idm-cdm-ind].
  - Not found in the open repo: media, manufacturing (as an industry model), energy. Manufacturing-like content exists only as `operationsCommon/SupplyChain`.
- Related Microsoft models under other terms (not part of the CDM repo licenses):
  - Dynamics 365 industry accelerators: the healthcare accelerator was deprecated 2020-11-13 and removed from download after 2021-06-30 [idm-ms-hc-dep]; the financial services accelerator was deprecated 2021-07-01 [idm-ms-fsi-dep]. The accelerators overview page now redirects (301) to microsoft.com/ai.
  - Microsoft (Cloud) for Financial Services data models (retail banking, P&C insurance in preview, small business extension, wealth management) deploy into Dataverse; the Learn page says the data "is modeled based on the Common Data Model (CDM) data schema" [idm-ms-fsi-dm]. Terms are not verified on those pages.
  - Azure Synapse database templates (page updated 2025-03-27), 25 industries: Agriculture, Airlines, Automotive, Banking, Consumer Goods, Energy & Commodity Trading, Freight & Logistics, Fund Management, Genomics, Government, Healthcare Insurance, Healthcare Provider, Life Insurance & Annuities, Manufacturing, Mining, Oil & Gas, Pharmaceuticals, Property & Casualty Insurance, R&D and Clinical Trials, Restaurants, Retail, Sustainability, Travel Services, Utilities, Wireless [idm-ms-synapse]. They are a Synapse Studio feature; no separate license file was found. The page does not say they are CDM-based.
  - Industry solutions in Microsoft Fabric (page updated 2026-04-05): healthcare data solutions, DAX Copilot integration, nonprofit data solutions (preview). Retail data solutions moved to a GitHub repository on 2025-11-14 and sustainability data solutions on 2025-10-31, with access by email request; these repos are not public, so their licenses are not verified [idm-ms-fabric].

### Third-party standards named by these sources
- HL7 FHIR R4: "This document is licensed under Creative Commons "No Rights Reserved"" (CC0). HL7 and FHIR are registered trademarks; non-trademark uses should say "their use does not constitute endorsement by HL7." [idm-fhir]
- OHDSI OMOP CDM: the repo `DESCRIPTION` says `License: Apache License 2.0`; no LICENSE file was seen at the root [idm-omop].
- CDISC COSMoS and CDISC DDF-RA (USDM): GitHub reports MIT for both [idm-cosmos], [idm-ddf].
- ACORD (insurance): the Reference Architecture and Data Model are sold by subscription to members and non-members; the AL3 standard needs a signed license agreement. Exact terms not verified [idm-acord].
- TM Forum SID (telecom): suites can be downloaded from tmforum.org, some behind login or membership; a license for the SID content was not verified [idm-tmf].
- ARTS (retail): managed by OMG since 2017 (Operational Data Model 7.3, Data Warehouse Model); license not verified [idm-arts].
- ISO 20022 (payments): iso20022.org/terms-use returned HTTP 403; license not verified. The ISO 20022 standard parts are sold as copyrighted ISO documents.

[idm-db-repo]: https://github.com/databricks-industry-solutions/lakehouse-industry-data-models
[idm-db-lic]: https://raw.githubusercontent.com/databricks-industry-solutions/lakehouse-industry-data-models/main/LICENSE.md
[idm-db-notice]: https://raw.githubusercontent.com/databricks-industry-solutions/lakehouse-industry-data-models/main/NOTICE.md
[idm-db-lic-web]: https://www.databricks.com/legal/db-license
[idm-db-blog]: https://www.databricks.com/blog/jumpstart-your-data-modeling-databricks-industry-data-models
[idm-db-fsi]: https://www.databricks.com/resources/architectures/financial-services-data-modeling
[idm-db-mmf]: https://raw.githubusercontent.com/databricks-industry-solutions/many-model-forecasting/main/LICENSE
[idm-db-old]: https://raw.githubusercontent.com/databricks-industry-solutions/diy-llm-qa-bot/main/LICENSE
[idm-db-tou]: https://www.databricks.com/legal/terms-of-use
[idm-db-brick]: https://databricks.com/blog/2022/03/17/brickbuilder-solutions-partner-developed-industry-solutions-for-the-lakehouse.html
[idm-cdm-repo]: https://github.com/microsoft/CDM
[idm-cdm-lic]: https://raw.githubusercontent.com/microsoft/CDM/master/LICENSE
[idm-cdm-mit]: https://raw.githubusercontent.com/microsoft/CDM/master/LICENSE-CODE
[idm-cdm-api]: https://api.github.com/repos/microsoft/CDM/commits?per_page=5
[idm-cdm-learn]: https://learn.microsoft.com/en-us/common-data-model/
[idm-cdm-acc]: https://api.github.com/repos/microsoft/CDM/contents/schemaDocuments/core/applicationCommon/foundationCommon/crmCommon/accelerators
[idm-cdm-ops]: https://learn.microsoft.com/en-us/common-data-model/schema/core/operationscommon/entities/overview
[idm-cdm-ind]: https://learn.microsoft.com/en-us/common-data-model/schema/core/industrycommon/overview
[idm-ms-hc-dep]: https://learn.microsoft.com/en-us/industry/healthcare/business-applications/accelerator-deprecation
[idm-ms-fsi-dep]: https://learn.microsoft.com/en-us/industry/financial-services/fsi-deprecation
[idm-ms-fsi-dm]: https://learn.microsoft.com/en-us/dynamics365/industry/financial-services/overview-data-model
[idm-ms-synapse]: https://learn.microsoft.com/en-us/azure/synapse-analytics/database-designer/overview-database-templates
[idm-ms-fabric]: https://learn.microsoft.com/en-us/industry/industry-data-solutions-fabric
[idm-fhir]: https://hl7.org/fhir/R4/license.html
[idm-omop]: https://raw.githubusercontent.com/OHDSI/CommonDataModel/main/DESCRIPTION
[idm-cosmos]: https://api.github.com/repos/cdisc-org/COSMoS
[idm-ddf]: https://api.github.com/repos/cdisc-org/DDF-RA
[idm-acord]: https://www.acord.org/standards-architecture/reference-architecture
[idm-tmf]: https://tmforum.org/resources/suite/gb922-information-framework-sid-r17-0-1
[idm-arts]: https://www.omg.org/retail/operational-data-model.htm

## Industry classifications: ISIC Rev. 4 and Rev. 5, and NAICS (retrieved 2026-12-22)

All facts retrieved 2026-12-22 to name the pack groups of SPEC 15.4.1 (D-053). ISIC titles are copied character for character from the UNSD structure files (CSV text, read and grepped). Quotes are verbatim fragments. This records what the texts say; it is not legal advice. "Not verified" means the pages read do not say, or the page could not be fetched.

### UN ISIC Rev. 4 [ic-isic4-detail]
- Name: "International Standard Industrial Classification of All Economic Activities (ISIC) Revision 4". Custodian: "United Nations Statistics Division". Publication: "Series M: Miscellaneous Statistical Papers, No. 4 Rev. 4", document symbol `ST/ESA/STAT/SER.M/4/REV.4`, ISBN 978-92-1-161518-0 (UNSD classification detail page). The detail page dates it adopted 2006, published 2007; the UN Digital Library record returned HTTP 403, so the imprint year was not checked there.
- Structure: 21 sections, 88 divisions, 238 groups, 419 classes [ic-isic4-detail]. The structure file has a `"Code","Description"` header [ic-isic4-txt].
- **Status: UNSD marks Rev. 4 "Superseded", with the note "The current version is ISIC Rev. 5"** [ic-isic4-detail].
- Sections, verbatim from the structure file [ic-isic4-txt]:

| Code | Title (ISIC Rev. 4) |
| --- | --- |
| A | Agriculture, forestry and fishing |
| B | Mining and quarrying |
| C | Manufacturing |
| D | Electricity, gas, steam and air conditioning supply |
| E | Water supply; sewerage, waste management and remediation activities |
| F | Construction |
| G | Wholesale and retail trade; repair of motor vehicles and motorcycles |
| H | Transportation and storage |
| I | Accommodation and food service activities |
| J | Information and communication |
| K | Financial and insurance activities |
| L | Real estate activities |
| M | Professional, scientific and technical activities |
| N | Administrative and support service activities |
| O | Public administration and defence; compulsory social security |
| P | Education |
| Q | Human health and social work activities |
| R | Arts, entertainment and recreation |
| S | Other service activities |
| T | Activities of households as employers; undifferentiated goods- and services-producing activities of households for own use |
| U | Activities of extraterritorial organizations and bodies |

- Divisions and classes used for the pack mapping, verbatim (Rev. 4) [ic-isic4-txt]: 01 "Crop and animal production, hunting and related service activities"; 06 "Extraction of crude petroleum and natural gas"; 07 "Mining of metal ores"; 21 "Manufacture of basic pharmaceutical products and pharmaceutical preparations"; 29 "Manufacture of motor vehicles, trailers and semi-trailers"; 35 "Electricity, gas, steam and air conditioning supply"; 36 "Water collection, treatment and supply"; 49 "Land transport and transport via pipelines"; 50 "Water transport"; 51 "Air transport"; 52 "Warehousing and support activities for transportation"; 55 "Accommodation"; 56 "Food and beverage service activities"; 58 "Publishing activities"; 59 "Motion picture, video and television programme production, sound recording and music publishing activities"; 60 "Programming and broadcasting activities"; 64 "Financial service activities, except insurance and pension funding"; 65 "Insurance, reinsurance and pension funding, except compulsory social security"; 6511 "Life insurance"; 6512 "Non-life insurance"; 6530 "Pension funding"; 66 "Activities auxiliary to financial service and insurance activities"; 6612 "Security and commodity contracts brokerage"; 6630 "Fund management activities"; 68 "Real estate activities"; 72 "Scientific research and development"; 84 "Public administration and defence; compulsory social security"; 8430 "Compulsory social security activities"; 85 "Education"; 86 "Human health activities"; 87 "Residential care activities"; 88 "Social work activities without accommodation"; 90 "Creative, arts and entertainment activities"; 93 "Sports activities and amusement and recreation activities"; 94 "Activities of membership organizations"; 9499 "Activities of other membership organizations n.e.c.".
- Explanatory notes (for example, where private health insurance falls) were not read: the Rev. 4 publication PDF could not be parsed here.

### UN ISIC Rev. 5 [ic-isic5-detail]
- Status: the UNSD detail page shows "Operational", adopted 2024 by the "UN Statistical Commission" (no session number on that page), 22 sections [ic-isic5-detail]. The UNSD ISIC page says: "The United Nations Statistical Commission, at its 54th session in 2023, endorsed revision 5 of ISIC." and "The ISIC Rev.5 publication is currently undergoing copyediting and preparation for publication." [ic-isic-page]. So: structure endorsed in 2023, the full package recorded as adopted in 2024, the printed publication not yet out. UNSD workshop slides say the 55th session (2024) endorsed the explanatory notes, introduction and implementation plan; those slides were found by search and not opened.
- Sections, verbatim from the structure file (header `"ISIC Rev 5 Code","ISIC Rev 5 Title"`) [ic-isic5-csv]:

| Code | Title (ISIC Rev. 5) |
| --- | --- |
| A | Agriculture, forestry and fishing |
| B | Mining and quarrying |
| C | Manufacturing |
| D | Electricity, gas, steam and air conditioning supply |
| E | Water supply; sewerage, waste management and remediation activities |
| F | Construction |
| G | Wholesale and retail trade |
| H | Transportation and storage |
| I | Accommodation and food service activities |
| J | Publishing, broadcasting, and content production and distribution activities |
| K | Telecommunications, computer programming, consultancy, computing infrastructure, and other information service activities |
| L | Financial and insurance activities |
| M | Real estate activities |
| N | Professional, scientific and technical activities |
| O | Administrative and support service activities |
| P | Public administration and defence; compulsory social security |
| Q | Education |
| R | Human health and social work activities |
| S | Arts, sports and recreation |
| T | Other service activities |
| U | Activities of households as employers; undifferentiated goods- and services-producing activities of households for own use |
| V | Activities of extraterritorial organizations and bodies |

  (V carries a trailing space inside the quotes in the file.)
- **Differences that matter for naming:** Rev. 4 J "Information and communication" is split into Rev. 5 J (publishing, broadcasting, content) and K (telecommunications, computing). Every letter from K onward shifts by one, so the same letter means a different section in Rev. 4 and Rev. 5. G loses "repair of motor vehicles and motorcycles": Rev. 5 puts that in 953 "Repair and maintenance of motor vehicles and motorcycles" under division 95, section T. R "Arts, entertainment and recreation" becomes S "Arts, sports and recreation". The division and class codes listed above for Rev. 4 have the same codes and titles in Rev. 5 (a few with a trailing space), though some now sit under a different section letter (for example 84 under P, 86 under R), except 60, which Rev. 5 titles "Programming, broadcasting, news agency and other content distribution activities", and 90, "Arts creation and performing arts activities" [ic-isic5-csv].

### Terms of use (UN)
- UNSD pages carry the footer "© 2026 United Nations" and link to "Terms of Use"; the pages read show no license wording, and the structure files carry no license line [ic-isic4-detail], [ic-isic4-txt].
- The un.org copyright and terms pages returned HTTP 403. The same "Terms and Conditions of Use of United Nations Web Sites" text, read on an ESCAP-hosted copy [ic-un-terms], "grants permission to Users to visit the Site and to download and copy the information, documents and materials" "for the User's personal, non-commercial use", "without any right to resell or redistribute them or to compile or create derivative works therefrom", "subject to more specific restrictions that may apply to specific Material within this Site."
- Not verified: any classification-specific license, or a statement that ISIC titles may be reused freely. Using ISIC titles as plain category words, and citing ISIC, is a different act from copying the structure files; which of these the terms cover is not stated in the texts read.

### NAICS (United States)
- **Edition in force: NAICS 2022.** OMB's final decision: "North American Industry Classification System--Revision for 2022; Update of Statistical Policy Directive No. 8 ...", 86 FR 72277-72279, 2021-12-21; it "announces its final decisions to accept the recommendations of the Economic Classification Policy Committee", for data "published for reference years beginning on or after January 1, 2022" [ic-naics-fr2021].
- **NAICS 2027 is not final.** OMB's "Statistical Policy Directive No. 8: North American Industry Classification System (NAICS) ... Request for Comments on Proposed Updates for 2027", 91 FR 42976-42981, 2026-07-13, proposes changes below the sector level only, states "There are 20 sectors in NAICS", and would apply to data "beginning with reference year 2027"; OMB "will publish final changes to NAICS for 2027 ... in the Federal Register" [ic-naics-fr2026]. No final 2027 notice was found by search on 2026-12-22.
- Official site: https://www.census.gov/naics/ and the manual "North American Industry Classification System: United States, 2022" [ic-naics-manual]. **census.gov returned HTTP 403 or timed out for every page tried** (site, manual PDF, code-list XLSX, API, citation policy), so the sector titles below are not read from census.gov itself.
- Sector titles as published by the US Bureau of Labor Statistics (title case, the Census style) [ic-naics-bls]; sector 92 is not on that BLS page, and its title "Public Administration" comes from census.gov page titles in search results only (`naics/resources/archives/sect92.html`; the 2022 Economic Census table "2022 NAICS Sector 81- Other Services (except Public Administration)"). **Confirm against census.gov before quoting as Census text.**

| Code | Title (NAICS 2022, US) |
| --- | --- |
| 11 | Agriculture, Forestry, Fishing and Hunting |
| 21 | Mining, Quarrying, and Oil and Gas Extraction |
| 22 | Utilities |
| 23 | Construction |
| 31-33 | Manufacturing |
| 42 | Wholesale Trade |
| 44-45 | Retail Trade |
| 48-49 | Transportation and Warehousing |
| 51 | Information |
| 52 | Finance and Insurance |
| 53 | Real Estate and Rental and Leasing |
| 54 | Professional, Scientific, and Technical Services |
| 55 | Management of Companies and Enterprises |
| 56 | Administrative and Support and Waste Management and Remediation Services |
| 61 | Educational Services |
| 62 | Health Care and Social Assistance |
| 71 | Arts, Entertainment, and Recreation |
| 72 | Accommodation and Food Services |
| 81 | Other Services (except Public Administration) |
| 92 | Public Administration (search result titles only; see above) |

- NAICS Canada 2022 Version 1.0 (Statistics Canada) has the same 20 sectors with different wording and codes: sentence case, 41 "Wholesale trade", 51 "Information and cultural industries", 91 "Public administration" [ic-naics-statcan]. Do not mix the two editions.
- Copyright: 17 U.S.C. 105(a): "Copyright protection under this title is not available for any work of the United States Government" [ic-usc105]. The Census site's own wording on copyright was **not verified** (403). BLS states: "everything that we publish, both in hard copy and electronically, is in the public domain" "except for previously copyrighted photographs and illustrations." and "You are free to use our public domain material without specific permission" but "we do ask that you cite the Bureau of Labor Statistics as the source." [ic-bls-copy]. NAICS is developed jointly with Statistics Canada and INEGI (Mexico); their editions fall under their own terms, not verified.

[ic-isic4-detail]: https://unstats.un.org/unsd/classifications/Family/Detail/27
[ic-isic4-txt]: https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/ISIC_Rev_4_english_structure.Txt
[ic-isic5-detail]: https://unstats.un.org/unsd/classifications/Family/Detail/2095
[ic-isic5-csv]: https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/ISIC_Rev_5_english_structure.csv
[ic-isic-page]: https://unstats.un.org/unsd/classifications/Econ/isic/4
[ic-un-terms]: https://unescap.org/about/terms-of-use
[ic-naics-fr2021]: https://www.govinfo.gov/content/pkg/FR-2021-12-21/html/2021-27536.htm
[ic-naics-fr2026]: https://www.govinfo.gov/content/pkg/FR-2026-07-13/html/2026-14086.htm
[ic-naics-manual]: https://www.census.gov/naics/reference_files_tools/2022_NAICS_Manual.pdf
[ic-naics-bls]: https://www.bls.gov/iag/tgs/iag_index_naics.htm
[ic-naics-statcan]: https://www.statcan.gc.ca/en/subjects/standard/naics/2022/v1/introduction
[ic-usc105]: https://www.law.cornell.edu/uscode/text/17/105
[ic-bls-copy]: https://www.bls.gov/opub/copyright-information.htm

## Standards report formats: SARIF 2.1.0, GitHub code scanning, sqlfluff (retrieved 2026-12-22)

All facts retrieved 2026-12-22 for the `standards` problem. SARIF facts come from the OASIS Approved Errata 01 (2023-08-28), which is the authoritative edition of SARIF 2.1.0, and its schema; GitHub facts from hosted docs (no version tag) and the codeql-action source at tag `v4.39.7`; sqlfluff facts from the source at tag `4.6.1` and the hosted `stable` docs. Source code was read, not run. Quotes are verbatim fragments. "Inference" marks a conclusion that no source states; "not documented" means the pages read do not say.

### SARIF 2.1.0 schema file [sarif-schema]
- **Schema URL** (the spec's §3.13.3 NOTE 2: "The SARIF schema is available at" this URI): `https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json`. MD5 from the release manifest: `cdfac88acd33dec95625eb0cca4bc571` [sarif-manifest] (sha256 not published; compute it when vendoring).
- **It is JSON Schema draft-04 and has no `$id`.** First lines: `"$schema": "http://json-schema.org/draft-04/schema#"`, `"title": "Static Analysis Results Format (SARIF) Version 2.1.0 JSON Schema"`, `"id": "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"`, then `"additionalProperties": false` at the root. Validate with a draft-04 validator (inference: `jsonschema.Draft4Validator`). It uses `"format": "uri-reference"` (`artifactLocation.uri`), a format that draft-04 does not define; a draft-04 validator ignores unknown formats (inference).
- The SchemaStore copy `https://json.schemastore.org/sarif-2.1.0.json` (301 to `https://www.schemastore.org/sarif-2.1.0.json`) is a **different file**: draft-07, `"$id": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json"`, and its enums have no `"type": "string"`, so it looks pre-errata (errata issue #487 "Enums in the JSON Schema should include a type") [sarif-schemastore]. GitHub's docs use this SchemaStore URL as the example `$schema` value [gh-sarif].
- **Licence.** The schema file carries no licence or copyright line. The release manifest says "Copyright (c) OASIS Open 2023. All Rights Reserved." [sarif-manifest]. The spec's Notices (OASIS IPR Policy §14.1) say "This document and translations of it may be copied and furnished to others", derivative works "that comment on or otherwise explain it or assist in its implementation may be prepared", and "However, this document itself may not be modified in any way, including by removing the copyright notice". IPR mode: "RF on RAND Terms Mode" [sarif-spec], [sarif-ipr]. §14.2 allows a short notice for deliverables "primarily intended for machine rather than human consumption": "Distributed under the terms of the OASIS IPR Policy" [sarif-ipr]. The `oasis-tcs/sarif-spec` repo's `LICENSE.md` names no open-source licence; content "is governed by the OASIS policies, including the Intellectual Property Rights (IPR) Policy" [sarif-repo-lic]. Not legal advice; inference: vendoring an **unmodified** copy for offline tests fits "copied and furnished to others" if we keep the file byte-identical and put the OASIS copyright line and the short notice next to it (for example a `NOTICE` or `README` in `vendor/`), since the file itself has no room for it without modification. Unlike the ODCS schema (Apache-2.0), this is not an open-source licence.

### SARIF 2.1.0 minimal log (schema plus spec sections) [sarif-schema], [sarif-spec]
- Root: required `version`, `runs`. `version`: `"enum": ["2.1.0"]` (§3.13.2 "SHALL have the value "2.1.0""). `$schema`: optional, `"format": "uri"`, an absolute URI of the schema (§3.13.3). Root `additionalProperties: false`.
- `runs[]` items (`run`): required `tool`. `tool`: required `driver` (§3.18.2). `toolComponent`: required `name` (§3.19.8); optional `version` ("in whatever format the component natively provides", §3.19.13), `semanticVersion` (SemVer 2.0, §3.19.12), `informationUri` (`"format": "uri"`, absolute, §3.19.17), `rules` (array of `reportingDescriptor`, §3.19.23).
- `reportingDescriptor` (rule): required **`id` only**; optional `name`, `shortDescription`, `fullDescription`, `help` (each a `multiformatMessageString`, which requires `text`), `defaultConfiguration` (`reportingConfiguration`), `properties`.
- `reportingConfiguration.level`: `"enum": ["none", "note", "warning", "error"]`, `"default": "warning"`.
- `result`: required **`message`** only (`message` is anyOf required `text` or required `id`). `ruleId`: string. `ruleIndex`: integer, `minimum -1`, `default -1`. `level`: same four values, `default "warning"`. `kind`: `["notApplicable", "pass", "fail", "review", "open", "informational"]`, default `"fail"`. `partialFingerprints`, `fingerprints`: objects with string values. `suppressions`: array of `suppression`, `uniqueItems: true`.
  - §3.27.5: "Direct producers SHALL emit either or both of ruleId and rule.id." §3.27.6: `ruleIndex` is the index into the driver's `rules`; when no `reportingDescriptor` describes the rule, "ruleIndex SHALL be absent"; if `ruleIndex` and `rule.index` are both present they SHALL be equal.
  - §3.27.10: if `kind` is not `"fail"`, `level` defaults to `"none"`; if `kind` is `"fail"` and `level` is absent, it comes from a configuration override or the rule's `defaultConfiguration`, else `"warning"`.
  - §3.27.12: a result SHOULD contain `locations`; more than one element only when all must be changed together.
- `location.physicalLocation`: anyOf required `address` or required `artifactLocation`. `artifactLocation.uri`: `"format": "uri-reference"` ("A string containing a valid relative or absolute URI."); `uriBaseId`: string; `index`: integer, min -1.
  - Relative URIs: §3.4.4 says an artifact location with a relative `uri` "SHOULD contain a property named uriBaseId"; §3.14.14 says the `originalUriBaseIds` entries map base ids to absolute URIs and their own `uriBaseId` "SHALL NOT form a loop". Errata issues #468/#480: a relative reference "SHALL NOT begin with a single slash character" (so `src/x.sql`, not `/src/x.sql`) [sarif-errata]. Base id values are **not standardised**: "The SARIF producer and any SARIF consumers need to agree on the meanings"; `SRCROOT` / `%SRCROOT%` appear only in examples (spec example: `"SRCROOT": {"uri": "src/", "uriBaseId": "PROJECTROOT"}`; GitHub's examples use `%SRCROOT%`). Errata #458: `originalUriBaseIds` URIs end with a trailing slash.
- `region.startLine`: integer, `minimum 1`; a region requires one of `startLine`, `charOffset`, `byteOffset`. §3.30.2: "The line number of the first line in a text artifact SHALL be 1." §3.30.5: "a positive integer equal to the line number of the line containing the first character in the region."
- `suppression`: required **`kind`**, `"enum": ["inSource", "external"]` (§3.35.2: "inSource" = "suppressed by a syntactic construct offered by the programming language"; "external" = "suppressed in an external, persistent store"). Optional `status`: `["accepted", "underReview", "rejected"]` (§3.35.3: "The suppression is accepted."; "The engineering team is discussing the result to decide if they will suppress it."; "The engineering team decided not to suppress the result."). Optional `justification`: user-supplied string "that explains why the result was suppressed" (§3.35.6). §3.27.23: `suppressions` absent defaults to null (state unknown); an empty array means "not suppressed"; with a non-empty array a consumer "SHALL examine the status properties". **The spec does not define which status combination means suppressed** (not documented).
  - Inference for waived findings in a file outside the source: `kind: "external"`, `status: "accepted"`, `justification` with the waiver reason; a waiver ID can go in the suppression's `properties`.
- `propertyBag` (`properties`, allowed on nearly every object): `type: object`, `additionalProperties: true`, optional `tags`: array of unique strings.

### GitHub code scanning: SARIF upload [gh-upload], [gh-sarif]
- **Action: `github/codeql-action/upload-sarif@v4`.** Latest release `v4.39.7` (2026-12-14), commit `536ab0cf61cdc964bbc218ac93b5274e7c297b2c`; the floating tag `v4` points to the same commit [gh-cq-rel]. `upload-sarif/action.yml` at `v4.39.7`: `runs.using: node24` [gh-cq-action]. v3 is still released in parallel (`v3.39.7`, same day), but "CodeQL Action v4 ... runs on the Node.js 24 runtime" (released 2025-10-07) and "CodeQL Action v3 will be deprecated at the same time as GHES 3.19, which is currently scheduled for December 2026" [gh-cq-v3dep]. Use v4.
- Inputs at `v4.39.7` [gh-cq-action]: `sarif_file` (file or directory; default `"../results"`), `category` ("String used by Code Scanning for matching the analyses"), `checkout_path` (default `${{ github.workspace }}`, used to turn absolute paths into relative ones), `ref` and `sha` (paired; ignored for PRs from forks), `token` (default `${{ github.token }}`; "the workflow needs the `security-events: write` permission"), `matrix`, `wait-for-processing` (default `"true"`). Outputs `sarif-id`, `sarif-ids`.
- Permissions (docs example): `security-events: write` (required), `actions: read` ("only for private repositories"), `contents: read` [gh-upload].
- `category`: needed to upload more than one SARIF file for the same commit; a second upload with the same tool and category replaces the first; uploading several files with the same tool and category in one run fails; each file in an uploaded directory needs a unique `runAutomationDetails.id` [gh-upload].
- Availability: "Some of these features, such as code scanning and secret scanning, are enabled for public repositories by default." Private and internal repositories need GitHub Code Security (or GitHub Advanced Security) [gh-ghas], [gh-upload]. So a public repo on the free plan can upload; workflow runs use Actions minutes [gh-about].
- What GitHub requires or reads [gh-sarif]:
  - Only SARIF `2.1.0`. Required: `$schema`, `version`, `runs[]`; `run.tool.driver`, `run.results[]`; driver `name` and `rules[]` (`version` optional; `semanticVersion` wins over `version` when present).
  - Rule: required `id`, `shortDescription.text`, `fullDescription.text`, `help.text`; optional `name` (max 255 characters), `help.markdown` (shown instead of `help.text`), `defaultConfiguration.level` (`note`, `warning`, `error`; default `warning`), `properties.tags[]`, `properties.precision` (`very-high`, `high`, `medium`, `low`), `properties.problem.severity` (`error`, `warning`, `recommendation`), `properties.security-severity` (0.0 to 10.0).
  - Result: required `message.text`, `locations[]` (at least one, for display) and `partialFingerprints`; optional `ruleId` ("has to be the same across analysis"), `ruleIndex`, `rule`, `level`. Only `partialFingerprints.primaryLocationLineHash` is used. With `upload-sarif`, GitHub "attempts to populate the `partialFingerprints` field from the source files"; through the REST API without them duplicates may appear.
  - `physicalLocation`: `artifactLocation.uri` and `region.startLine` (the table also lists `startColumn`, `endLine`, `endColumn`). Relative URIs are resolved against the repository root; absolute URIs are made relative to the checkout path; symlinked files are not displayed.
  - GitHub does not say it validates against the JSON schema; it points to the Microsoft SARIF validator for its ingestion rules. Invalid SARIF is rejected (search summary of the troubleshooting page, not opened).
- Limits [gh-sarif]: gzip-compressed file at most **10 MB**; runs per file 20; results per run 25,000 (only the top 5,000 by severity kept); rules per run 25,000; locations per result 1,000 (100 shown); tags per rule 20 (10 shown); alerts per repository 1,000,000.
- **`suppressions`: GitHub does not act on them.** The SARIF support page does not mention `suppressions`. In codeql-action issue #1230 (closed), GitHub staff wrote in May 2023 that code scanning does not process SARIF suppressions and the upload action accepts the property and ignores it, and in September 2024 "This feature has not been prioritized." [gh-cq-1230]. No later changelog entry found. A suppressed result therefore still opens an alert. The workaround named there is `advanced-security/dismiss-alerts` (MIT; not stated to be GitHub-supported), which dismisses alerts matching suppressed results [gh-dismiss]. Inference: to keep waived findings out of code scanning, drop them from the uploaded SARIF (or upload them with `level: none` and accept that they still appear), and keep the waiver in our own report.

### sqlfluff 4.6.1 [sqf-pypi]
- Release `4.6.1`, 2026-12-17 (GitHub release; tags have no `v` prefix) [sqf-rel]. Licence **MIT** (`LICENSE.md` at `4.6.1`) [sqf-lic]. `requires_python >=3.10`; classifiers 3.10 to 3.14, so **3.12 is supported**. Dependencies: platformdirs, chardet, `click<8.6.0`, `colorama>=0.3`, `diff-cover>=2.5.0`, Jinja2, pathspec, `pyyaml>=5.1`, regex, tblib, tqdm (`tomli` below 3.11); extras `rs` (`sqlfluffrs==4.6.1`, experimental Rust parts "until the 5.x release") and `testutils` [sqf-pypi], [sqf-relnotes].
- Command: `sqlfluff lint [OPTIONS] [paths]`; `paths` is a file, a directory, `-` for stdin or `.` [sqf-cli-lint]. Flags used by the harness: `--dialect` / `-d` (string), `--templater` / `-t` (`raw`, `jinja`, `python`, `placeholder`; help says the default is `jinja`), `--format` / `-f` (default `human`), `--config` (path; help: "Include additional config file. ... N.B. cfg format is required."), `--nofail` ("If set, the exit code will always be zero, regardless of violations found."), `--disable-progress-bar`, `--nocolor` / `-n`, `--processes` / `-p`, `--write-output`, `--ignore` / `-i` (for example `parsing,templating`), `--rules` / `-r`, `--exclude-rules` / `-e`, `--ignore-local-config`, `--encoding`, `--warn-unused-ignores`, `--disable-noqa`, `--quiet` / `-q` [sqf-cli-lint], [sqf-commands].
- `--format` choices (`FormatType` in `core/types.py`): `human`, `json`, `yaml`, `sarif`, `github-annotation`, `github-annotation-native`, `gitlab`, `none` [sqf-types]. Note that sqlfluff has **its own `sarif` format**; its output shape was not read.
- `ansi` is a dialect label; ANSI is the base dialect ("Inherits From" `-`) [sqf-dialects].
- **JSON output** (`--format json`): `json.dumps(result.as_records())` [sqf-commands], a list of `LintingRecord` (TypedDict in `core/linter/linted_dir.py`) with keys `filepath` (str), `violations` (list), `statistics` (`segments`, `raw_segments`, ...), `timings` (dict, may be empty) [sqf-linteddir]. Violations are sorted by `(start_line_no, start_line_pos, code)` and include warnings (`filter_warning=False`). Each violation (`SQLBaseError.to_dict` in `core/errors.py`): `start_line_no`, `start_line_pos`, `code`, `description`, `name` (rule name, `""` when no rule), **`warning`** (bool, always present) [sqf-errors]. Lint errors (`SQLLintError`) add `fixes` (list) and the source span `start_line_no`, `start_line_pos`, `start_file_pos`, `end_line_no`, `end_line_pos`, `end_file_pos` (`TemplatedFile.source_position_dict_from_slice`) [sqf-base]. Line and position are **1-based** (code comment: "the line position is 1-indexed") [sqf-base]. Parse and templating errors (base class) have only the six base keys.
- **Rename:** 3.0 release notes: "the original fields of `line_pos` and `line_no` have been renamed to `start_line_pos` and `start_line_no`", "to distinguish them from the new fields starting `end_*`" [sqf-relnotes]. Use `start_line_no`; `line_no` is gone in 3.x and 4.x.
- **Exit codes** (docs page "CLI Exit Codes"): `0` "Operation succeeded, no issues found."; `1` "Operation succeeded, issues found. For example, a linting violation was found, or one file could not be parsed."; `2` "Operation failed — an error occurred and could not be completed." ("a configuration error or an internal SQLFluff error") [sqf-exit]. Source: `EXIT_SUCCESS = 0`, `EXIT_FAIL = 1`, `EXIT_ERROR = 2` (`cli/__init__.py`) [sqf-cliinit]; `lint` exits with `result.stats(EXIT_FAIL, EXIT_SUCCESS)["exit code"]`, raises it to 1 when files were skipped and `large_file_skip_fail` is set, and exits 0 with `--nofail`; user errors exit 2 [sqf-commands]. So an unparsable file gives **1, not 2** (it is reported as a violation); use `--ignore parsing` only if that is wanted.
- **Config files** [sqf-config]: searched in order `setup.cfg`, `tox.ini`, `pep8.ini`, `.sqlfluff`, `pyproject.toml`; "Later files will (if found) will be used to overwrite any values read from earlier files"; files nearer the linted file override others; "the first four will be read like a cfg file"; sections start with `sqlfluff`, subsections separated by colons. Starter example: `[sqlfluff]` with `dialect = snowflake` and `templater = jinja`. The templater "cannot be set in config files in subdirectories of the working directory". `--config` adds a file that overrides the standard config (cfg format). Inference: pass `--ignore-local-config` too if no other config file may leak in; how `--config` ranks against nearer `.sqlfluff` files is not documented on the pages read.
- **Placeholder templater** [sqf-placeholder]: section **`[sqlfluff:templater:placeholder]`**, keys `param_style` (named style) or `param_regex` (custom regex), plus one key per parameter with a sample value (for example `my_name = 'john'`, "needs to be escaped as it will be replaced as a string during parsing"). `param_style = colon` matches `WHERE bla = :my_name`. Other styles: `colon_nospaces`, `colon_optional_quotes`, `numeric_colon`, `pyformat`, `dollar`, `databricks`, `dollar_surround`, `question_mark`, `numeric_dollar`, `percent`, `ampersand`. "When the sample values aren't provided, the templater will use parameter names themselves by default", so `:start_date` lints as the bare identifier `start_date`. Also set `templater = placeholder` under `[sqlfluff]` (or `--templater placeholder`). Official example: `[sqlfluff:templater:placeholder]` / `param_style = colon` / `my_name = 'john'`.
- **Network at runtime: not documented.** No telemetry, usage statistics or version check is mentioned on the pages read, and no HTTP client is among the dependencies listed above (inference: linting runs offline). Not verified by running it without a network.

[sarif-schema]: https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json
[sarif-manifest]: https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-manifest.txt
[sarif-spec]: https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html
[sarif-errata]: https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os.html
[sarif-ipr]: https://www.oasis-open.org/policies-guidelines/ipr/
[sarif-repo-lic]: https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/LICENSE.md
[sarif-schemastore]: https://www.schemastore.org/sarif-2.1.0.json
[gh-upload]: https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/uploading-a-sarif-file-to-github
[gh-sarif]: https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/sarif-support-for-code-scanning
[gh-about]: https://docs.github.com/en/code-security/code-scanning/introduction-to-code-scanning/about-code-scanning
[gh-ghas]: https://docs.github.com/en/get-started/learning-about-github/about-github-advanced-security
[gh-cq-rel]: https://api.github.com/repos/github/codeql-action/releases?per_page=8
[gh-cq-action]: https://raw.githubusercontent.com/github/codeql-action/v4.39.7/upload-sarif/action.yml
[gh-cq-v3dep]: https://github.blog/changelog/2025-10-28-upcoming-deprecation-of-codeql-action-v3/
[gh-cq-1230]: https://github.com/github/codeql-action/issues/1230
[gh-dismiss]: https://github.com/advanced-security/dismiss-alerts
[sqf-pypi]: https://pypi.org/pypi/sqlfluff/json
[sqf-rel]: https://api.github.com/repos/sqlfluff/sqlfluff/releases?per_page=4
[sqf-lic]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/LICENSE.md
[sqf-relnotes]: https://docs.sqlfluff.com/en/stable/reference/releasenotes.html
[sqf-cli-lint]: https://docs.sqlfluff.com/en/stable/reference/cli/lint.html
[sqf-exit]: https://docs.sqlfluff.com/en/stable/usage/cli.html
[sqf-commands]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/cli/commands.py
[sqf-cliinit]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/cli/__init__.py
[sqf-types]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/core/types.py
[sqf-linteddir]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/core/linter/linted_dir.py
[sqf-errors]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/core/errors.py
[sqf-base]: https://raw.githubusercontent.com/sqlfluff/sqlfluff/4.6.1/src/sqlfluff/core/templaters/base.py
[sqf-dialects]: https://docs.sqlfluff.com/en/stable/reference/dialects.html
[sqf-config]: https://docs.sqlfluff.com/en/stable/configuration/setting_configuration.html
[sqf-placeholder]: https://docs.sqlfluff.com/en/stable/configuration/templating/placeholder.html

## Excel workbook extraction (excel-logic-extraction)

All facts retrieved 2026-12-22 for `excel-logic-extraction`. This section only adds to "VBA project streams (MS-OVBA)", "Compound file, version 3 (MS-CFB)", "Power Query (MS-QDEFF)", "Connections and query tables", "Pivot tables in SpreadsheetML" and "BIFF8 workbook stream (MS-XLS)" above. Microsoft pages are hosted docs without a version tag. openpyxl facts come from the source of the installed wheel `openpyxl-3.1.5` (read, not run) and the hosted docs `3.1.3`; the source host (heptapod) refused automated reads. LibreOffice help pages say "LibreOffice 26.8 Help"; its configuration schemas were read on `master`, not a release tag. Quotes are verbatim fragments. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say.

### VBA in a BIFF8 `.xls`
- Storage: "The name of this storage MUST be "_VBA_PROJECT_CUR". A file MUST contain at most one VBA Storage." Its content is specified in MS-OVBA [xe-xls-vba]. MS-OVBA: storages and streams "MUST be organized according to a hierarchy rooted at the Project Root Storage" [xe-ovba-file], and its examples show "a single VBA project storage as it could be used in a workbook as described in [MS-XLS] section 2.1.7.18" [xe-ovba-ex]. So `_VBA_PROJECT_CUR` is the project root storage: it holds the `PROJECT` stream and the `VBA` storage (`_VBA_PROJECT`, `dir`, module streams), as in "VBA project streams" above.
- Where it sits: MS-XLS only says the file "is an OLE compound file" made of storages, streams and substreams [xe-xls-file]; no page read says "root". Inference: expect `_VBA_PROJECT_CUR` as a child of the CFB root (olefile path `["_VBA_PROJECT_CUR", "PROJECT"]`).
- Globals records: `ObProj` 211 (0x00D3): "The existence of the ObProj record specifies that there is a VBA project in the file" [xe-xls-obproj]. `ObNoMacros` 445 (0x01BD): an ObProj exists and there are "no forms, modules, or class modules" in the project [xe-xls-obnomacros]. `CodeName` 442 (0x01BA). Grammar order: `... RRTabId [ObProj] [ObNoMacros] [CodeName] ...` [xls-globals]; ids from [xls-ids].
- BoundSheet8 `dt` (u8): 0x00 worksheet or dialog sheet, 0x01 macro sheet (XLM), 0x02 chart sheet, 0x06 VBA module. `hsState` is the low 2 bits of the byte before `dt` [xls-boundsheet].
- The VBA storage is "Not encrypted" under every `.xls` encryption method [xe-xls-enc]. Inference: VBA stays detectable in a password-protected `.xls`, by the storage and by the `ObProj` record header (record headers are never encrypted, see below).

### Every OOXML part that can hold macros
- VBA project: `application/vnd.ms-office.vbaProject`, relationship `http://schemas.microsoft.com/office/2006/relationships/vbaProject`, at most one, implicit target of the workbook part [offmacro-vba] [xe-xlsb-vba]. MS-XLSB adds that it may have implicit relationships to the two signature parts [xe-xlsb-vba].
- Signatures (no code): `application/vnd.ms-office.vbaProjectSignature`, relationship `http://schemas.microsoft.com/office/2006/relationships/vbaProjectSignature` [xe-xlsb-sig]; `application/vnd.ms-office.vbaProjectSignatureAgile`, relationship `.../vbaProjectSignatureAgile` [xe-xlsb-sigagile]. Each "MUST be the target of an implicit relationship from the VBA project part". The V3 signature part was not looked up.
- Workbook content types: `application/vnd.ms-excel.sheet.macroEnabled.main+xml` and `application/vnd.ms-excel.template.macroEnabled.main+xml` (`.xltm`) [offmacro-wb]. Add-in (`.xlam`): `application/vnd.ms-excel.addin.macroEnabled.main+xml`, from the PRONOM signature fmt/628 [xe-pronom-xlam]; no Microsoft page found states it. Inference: a macro-enabled content type alone is no evidence of VBA (an `.xlsm` may have no VBA part).
- XLM macros (not VBA): Macro Sheet `application/vnd.ms-excel.macrosheet+xml`, relationship `http://schemas.microsoft.com/office/2006/relationships/xlMacrosheet`, root `macrosheet`, explicit target of the workbook part [xe-offmacro-ms]; International Macro Sheet `application/vnd.ms-excel.intlmacrosheet+xml`, relationship `.../xlIntlMacrosheet` [xe-offmacro-ims].
- ActiveX and OLE: the MS-XLSB part list has `ActiveX` and `ActiveX Binary` (targets of a worksheet), `OLE Object` and `OLE Package` [xe-xlsb-parts]. ActiveX Binary content type `application/vnd.ms-office.activeX`, relationship `http://schemas.microsoft.com/office/2006/relationships/activeXControlBinary` (search summary of [xe-xlsb-activexbin], page not opened). Inference: a control's event code lives in the sheet module of the VBA project, not in the ActiveX binary; an embedded Office document can carry its own VBA project, which the harness does not open, so it "cannot rule out" VBA there.
- Inference for "cannot rule out" (SPEC 5.4.1 `detected: true`): an encrypted OOXML file (the VBA part is inside `EncryptedPackage`), a package or compound file that cannot be parsed, an `ObProj` record without a readable `_VBA_PROJECT_CUR`, or an embedded Office document. Not stated by any source.

### Password to open (encryption)
- OOXML: an encrypted ECMA-376 document uses "the data spaces functionality ... to contain the entire document as a single stream in an OLE compound file" [xe-oc-overview]; such a file "MUST be an OLE compound File structure" with the `\0x06DataSpaces` storage (`Version`, `DataSpaceMap`, `DataSpaceInfo`, `TransformInfo`) [xe-oc-file]. Streams `\EncryptionInfo` and `\EncryptedPackage`; "Paths that begin with a backslash signify the root storage" [xe-oc-path]. `\EncryptedPackage`: u64 `StreamSize`, then the data, "containing the entire ECMA-376 source file in compressed form" [xe-oc-pkg]. `\EncryptionInfo`: standard encryption has version `vMajor` 0x0002, 0x0003 or 0x0004 and `vMinor` 0x0002 [xe-oc-std]; agile has 0x0004/0x0004, reserved 0x00000040, then XML in namespace `http://schemas.microsoft.com/office/2006/encryption` [xe-oc-agile]. So an encrypted `.xlsx`/`.xlsm` starts with `D0 CF 11 E0 A1 B1 1A E1`, not `PK`. Inference: `0x06` in `\0x06DataSpaces` is the character U+0006 (notation not explained on the pages read).
- `.xls`: `FilePass` 47 (0x002F): "If this record exists, the workbook MUST be encrypted." `wEncryptionType` u16: 0x0000 XOR obfuscation, 0x0001 RC4; with RC4 the next u16 is 0x0001 (RC4) or 0x0002, 0x0003, 0x0004 (RC4 CryptoAPI) [xe-xls-filepass]. Position: `WORKBOOK = BOF WORKBOOKCONTENT`, `WORKBOOKCONTENT = [WriteProtect] [FilePass] [Template] INTERFACE ...` [xls-globals], so FilePass follows BOF or WriteProtect (134, 0x0086) and comes before InterfaceHdr (0x00E1) [xls-ids]. Never encrypted: record type and size, BOF, FilePass, UsrExcl, FileLock, InterfaceHdr, RRDInfo, RRDHead, and BoundSheet8 `lbPlyPos` [xe-xls-enc]. With RC4 CryptoAPI some streams move into a stream named `encryption` [xe-xls-encstream].
- Inference: sheet or workbook protection (`Protect`, `Password` records, `sheetProtection`) is not encryption and does not block reading.

### `.xlsb` signature
- MS-XLSB Workbook part: "Content type: application/vnd.ms-excel.main", source relationship `http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument`, exactly one per package [xe-xlsb-wb]. The part list names part types, not part names [xe-xlsb-parts]; `xl/workbook.bin` is a convention.
- **Conflict.** PRONOM's `.xlsb` signature (fmt/595) searches `[Content_Types].xml` for `ContentType="application/vnd.ms-excel.sheet.binary.macroEnabled.main"` [xe-pronom-xlsb], not the MS-XLSB value. File MIME type: `application/vnd.ms-excel.sheet.binary.macroEnabled.12` [xe-pronom-xlsb]. Inference: treat a zip as `.xlsb` if the officeDocument target has either content type or ends in `.bin`, and reject it (D-040, Q-064).
- openpyxl 3.1.5 [xe-opx-src]: `SUPPORTED_FORMATS = ('.xlsx', '.xlsm', '.xltx', '.xltm')`. A path ending in `.xls` or `.xlsb` raises `InvalidFileException` with its own message; a file-like object skips the extension check, and the workbook part must then have one of the four workbook content types, else `IOError("File contains no valid workbook part")`. So `.xlam` is refused too.

### openpyxl 3.1.5
- `load_workbook(filename, read_only=False, keep_vba=KEEP_VBA, data_only=False, keep_links=True, rich_text=False)`; `KEEP_VBA` is False outside openpyxl's own tests. Docstring: `data_only` "controls whether cells with formulae have either the formula (default) or the value stored the last time Excel read the sheet"; `keep_vba` "preserve vba content (this does NOT mean you can use it)" [xe-opx-src].
- Cached values (`WorkSheetParser.parse_cell`) [xe-opx-wsreader]: with `data_only=False` a cell with `<f>` gets the formula and its `<v>` is dropped; with `data_only=True` the `<f>` is ignored and `<v>` is returned (None when absent). Inference: formula and cached value need two loads. Formula value: a `str` starting with `=`; `t="array"` gives `ArrayFormula(ref, text)`; `t="shared"` gives the master formula translated to the cell (`Translator`); `t="dataTable"` gives `DataTableFormula(**attrib)`.
- `read_only=True`: right after creating the `ReadOnlyWorksheet` the loop continues, so comments, tables, charts, images and pivots are not read [xe-opx-src].
- Tables: `ws.tables`; `Table.tableColumns` holds `TableColumn` with `calculatedColumnFormula` and `totalsRowFormula`, both `TableFormula` (`array`, text in `attr_text`, alias `text`) [xe-opx-table]. Schema: both elements are `CT_TableFormula` (0..1), `array` default false [sml-xsd]. Inference: the text has no leading `=`.
- Pivots are read (not in read-only mode): each pivot relationship of a sheet becomes `openpyxl.pivot.table.TableDefinition`, added with `ws.add_pivot` to `ws._pivots` (private); `pivot.cache` is the workbook's `CacheDefinition`, and `cache.records` is a `RecordList` when the records relationship exists [xe-opx-src] [xe-opx-wbreader]. Docs: "openpyxl provides read-support for pivot tables so that they will be preserved in existing files", and code reaches them through `ws._pivots` [xe-opx-pivot]. `DataField` constructor defaults equal the schema defaults (`subtotal="sum"`, `showDataAs="normal"`, `baseField=-1`, `baseItem=1048832`); `CacheDefinition.calculatedItems` holds `CalculatedItem` (`formula`); `CacheField` has `formula` and `databaseField` (default True) [xe-opx-pivottable] [xe-opx-pivotcache].
- **Charts are read, not dropped.** Changelog 2.5.0-a2 "Read support for charts" [xe-opx-changes]. In 3.1.5 every drawing relationship of a sheet goes through `find_images`, which reads each chart with `openpyxl.chart.reader.read_chart` and adds it with `ws.add_chart` (`ws._charts`, private). A drawing that does not parse gives "DrawingML support is incomplete and limited to charts and images only. Shapes and drawings will be lost." and no charts; an unreadable chart is skipped with a warning; images need Pillow [xe-opx-drawings]. The tutorial only warns that "shapes will be lost from existing files if they are opened and saved with the same name" [xe-opx-tutorial]. Inference: charts are found only through `graphicFrame/graphic/graphicData/chart` (`_chart_rels`), so `chartEx` charts are missed; the openpyxl chart model is lossy. Reading the `c:` XML directly is safer for `charts[]`.
- Tokenizer, public and documented [xe-opx-formula]: `from openpyxl.formula import Tokenizer` (the package exports only that name) [xe-opx-formulainit]. `Tokenizer(formula)` parses in the constructor; tokens are in `.items`; each `Token` has `.value`, `.type`, `.subtype`; bad input raises `TokenizerError`. A string that does not start with `=` gives one `LITERAL` token. Types (constant = value): `LITERAL`, `OPERAND`, `FUNC`, `ARRAY`, `PAREN`, `SEP`, `OP_PRE` = `OPERATOR-PREFIX`, `OP_IN` = `OPERATOR-INFIX`, `OP_POST` = `OPERATOR-POSTFIX`, `WSPACE` = `WHITE-SPACE`. Subtypes: `TEXT`, `NUMBER`, `LOGICAL`, `ERROR`, `RANGE` for operands; `OPEN`, `CLOSE` for `FUNC`, `PAREN`, `ARRAY`; `ARG` (comma), `ROW` (semicolon) for `SEP` [xe-opx-tokenizer]. A function opener's value includes the parenthesis (`SUM(`) [xe-opx-formula]. Only space and `\n` count as whitespace [xe-opx-tokenizer].

### Pivot details (ECMA-376 schema)
Schema facts from [sml-xsd] (the python-docx copy, read through a summary). Descriptions from the docx4java copy of the ECMA-376 1st edition reference (pages [xe-d4j-*]).
- `dataField`: `fld` required, `name` optional; `subtotal` `ST_DataConsolidateFunction`, default `sum`: `average`, `count`, `countNums`, `max`, `min`, `product`, `stdDev`, `stdDevp`, `sum`, `var`, `varp`; `showDataAs` `ST_ShowDataAs`, default `normal`: `normal`, `difference`, `percent`, `percentDiff`, `runTotal`, `percentOfRow`, `percentOfCol`, `percentOfTotal`, `index`; `baseField` int, default -1; `baseItem` default 1048832; `numFmtId` optional. openpyxl allows the same values [xe-opx-pivottable].
- Excel 2010 extension: `x14:dataField` (namespace `http://schemas.microsoft.com/office/spreadsheetml/2009/9/main`) in the data field's `extLst` has `pivotShowAs`: `percentOfParent`, `percentOfParentRow`, `percentOfParentCol`, `percentOfRunningTotal`, `rankAscending`, `rankDescending`. "If this attribute is specified, the showDataAs attribute of the ancestor CT_DataField element MUST NOT be specified" [xe-xlsx-showas] [xe-xlsx-datafield]. Inference: an absent `showDataAs` is not always `normal`; read the extension (not verified whether openpyxl keeps it).
- `calculatedItems/calculatedItem` (in the cache definition, per openpyxl's `CacheDefinition` [xe-opx-pivotcache]): `field` optional (index of the pivot field), `formula`, child `pivotArea` required [sml-xsd]. Its formulas "operate on the individual records" and "cannot use cell references or defined names" [xe-d4j-calcitem].
- Calculated fields: `cacheField/@formula` "Specifies the formula for the calculated field"; `databaseField` false means "the field was created by the application" [xe-d4j-cachefield].
- Grand totals: `pivotTableDefinition/@rowGrandTotals` and `@colGrandTotals`, boolean, default true; `dataOnRows` default false; `dataPosition` optional, no default [sml-xsd]. "whether grand totals should be displayed for the PivotTable rows" (columns for the other) [xe-d4j-ptdef]. **Not documented**: whether "for the rows" means the total row at the bottom or the total column; check against a cached pivot.
- `rowFields`/`colFields`: `field` with required `x` (`xsd:int`) [sml-xsd]. `-2` is the values field: MS-XLS `SxIvdRw`: "-2 This value specifies that the data field is on the row axis" [xe-xls-sxivdrw]; MS-OI29500 (row and column items): "If the field index is -2 valid item indexes ... shall be less than the number of elements in the dataFields collection" [xe-oi-rowitems]. Inference: `rowFields/field/@x="-2"` (or in `colFields`) puts the values on that axis. A search summary said Office may write it as 4294967294; not verified.
- `item`: `t` `ST_ItemType`, default `data`: `data`, `default`, `sum`, `countA`, `avg`, `max`, `min`, `product`, `count`, `stdDev`, `stdDevP`, `var`, `varP`, `grand`, `blank`; `h` default false; `x` optional. `pageField`: `fld` required, `item` optional, `hier`, `name`, `cap` [sml-xsd]. `pivotField/@axis`: `axisRow`, `axisCol`, `axisPage`, `axisValues`; `pivotField/@dataField` boolean [xe-opx-pivottable].
- `pivotCacheRecords`: `r` (0..n), optional `count`. `r` is an unbounded choice of `m` (no value), `n` (`v` double), `b` (`v` boolean), `e` (`v` string), `s` (`v` string), `d` (`v` dateTime), `x` (`v` unsignedInt, shared items index) [sml-xsd] [xe-d4j-r]. The official example has one child per cache field, in order [xe-d4j-r]. Inference, not stated: `x` indexes the `sharedItems` of the cache field at that position, and calculated fields have no child.

### Charts in DrawingML
- Sheet to drawing: `application/vnd.openxmlformats-officedocument.drawing+xml`, relationship `http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing` [xe-sdk-drawing]. Drawing to chart: `application/vnd.openxmlformats-officedocument.drawingml.chart+xml`, relationship `http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart`, root `c:chartSpace` [xe-sdk-chart]. Drawing to extended chart (newer chart types): `application/vnd.ms-office.chartex+xml`, relationship `http://schemas.microsoft.com/office/2014/relationships/chartEx`, root `cx:chartSpace` [xe-sdk-chartex]. `xl/drawings/drawingN.xml` and `xl/charts/chartN.xml` are conventions (not stated).
- Namespaces: `c` = `http://schemas.openxmlformats.org/drawingml/2006/chart` [xe-dml-chart]; spreadsheet drawing `http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing`; `a` = `http://schemas.openxmlformats.org/drawingml/2006/main` [xe-opx-constants]. The drawing points to a chart with the global element `c:chart` (`CT_RelId`, required `r:id`) [xe-dml-chart], found at `graphicFrame/graphic/graphicData/chart` [xe-opx-drawings].
- `chartSpace` children in order: `date1904`, `lang`, `roundedCorners`, `style`, `clrMapOvr`, `pivotSource` (`name`, `fmtId`; a pivot chart), `protection`, `chart` (required), `spPr`, `txPr`, `externalData`, `printSettings`, `userShapes`, `extLst`. `chart`: `title` (0..1), `autoTitleDeleted`, `plotArea` (1). `title/tx` is `strRef` or `rich` [xe-dml-chart].
- `plotArea` chart elements: `areaChart`, `area3DChart`, `lineChart`, `line3DChart`, `stockChart`, `radarChart`, `scatterChart`, `pieChart`, `pie3DChart`, `doughnutChart`, `barChart` (with `barDir`), `bar3DChart`, `ofPieChart`, `surfaceChart`, `surface3DChart`, `bubbleChart` [xe-dml-chart].
- Series `ser`: `idx`, `order`, `tx` (`strRef` or `v`), `cat` (one of `multiLvlStrRef`, `numRef`, `numLit`, `strRef`, `strLit`), `val` (`numRef` or `numLit`); `numRef` and `strRef` have `f` (required) and an optional `numCache`/`strCache`; scatter series use `xVal`/`yVal` [xe-dml-chart].

### Connections and the Power Query marker
- `connection` [sml-xsd]: `id` (required, unsignedInt), `name`, `description`, `type` (unsignedInt), `sourceFile`, `odcFile`, `refreshedVersion` (required), `keepAlive`, `background`, `refreshOnLoad`, `saveData`, `deleted`, `credentials` (default `integrated`); children `dbPr`, `olapPr`, `webPr`, `textPr`, `parameters`, `extLst`. `dbPr`: `connection` (required), `command`, `serverCommand`, `commandType` (default 2).
- **Power Query marker: not documented.** On Microsoft Q&A, Microsoft staff answered (2021-02-14) a question about `OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location=(the query name)`: "there is no documentation for it", and advised letting Excel generate the connection string [xe-qa-mashup]. The only official example is still the `.odc` one [odcff-ex]. Inference: treat `Provider=Microsoft.Mashup.OleDb.1` with `Data Source=$Workbook$` in `dbPr/@connection` as a Power Query connection, take the query name from `Location=`, and match it with `Section1/<name>` in the DataMashup metadata.

### LibreOffice headless conversion
- Flags [xe-lo-start]: `--headless` "allows using the application without user interface"; `--convert-to OutputFileExtension [:OutputFilterName [:OutputFilterParams[,param]]] [--outdir output_dir]`, "In absence of --outdir, current working directory is used for the result"; `--nolockcheck` "Disables check for remote instances using the installation"; `--norestore` "Disables restart and file recovery after a system crash"; `--nologo`; `--nodefault`; `--version` "Shows LibreOffice version and quits"; `-env:VAR[=VALUE]` "Set a bootstrap variable", example `-env:UserInstallation=file:///c:/my-test-profile`; `--infilter=InputFilterName[:InputFilterParam[,param]]`. The page also lists `{file} macro://./[Library.Module.MacroName]` ("applies specified macros from the file"); never pass it.
- Filter API names [xe-lo-filters]: `Calc MS Excel 2007 XML` ("Excel 2007", xlsx), `Calc Office Open XML` ("Excel 2010–365 Spreadsheet", xlsx), `Calc MS Excel 2007 VBA XML` (xlsm), `MS Excel 97` (xls). The page has no Calc example. Inference: `soffice --headless --norestore --nolockcheck -env:UserInstallation=file:///<tmp>/profile --convert-to "xlsx:Calc MS Excel 2007 XML" --outdir <out> <in>.xls`.
- **Not documented**: exit codes (inference: check that the output file exists and opens), and the format of `--version` output (measure after installing; no `soffice` in `/usr/bin` on the dev machine on 2026-12-22).
- Macros: **not documented** whether `--convert-to` runs document-event macros. Settings, from the configuration schemas on `master` [xe-lo-common] [xe-lo-calc]:
  - `/org.openoffice.Office.Common/Security/Scripting/`: `MacroSecurityLevel` int 0 ("Lowest level") to 3 ("Highest level"), default **2**; `DisableMacrosExecution` boolean, default false ("whether the macro execution is disabled in general").
  - `/org.openoffice.Office.Calc/Filter/Import/VBA/`: `Load` default true ("VBA macros are imported as comments"), `Executable` default **true** ("imported without comments to be executable"), `Save` default true ("original VBA storage is preserved").
  - Help: "Very high: Only macros from trusted file locations are allowed to run"; "High: Only macros from trusted sources and signed macros"; the default is not stated [xe-lo-macrosec]. With "Executable code" off "the VBA code will be commented out so it can be inspected, but will not run" [xe-lo-vba].
  - Inference: use a fresh profile per run and write `user/registrymodifications.xcu` in it first, with `DisableMacrosExecution` true, `MacroSecurityLevel` 3, and VBA `Load` and `Executable` false. The item syntax (`<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>`) was seen only in community posts; the official wiki refused automated reads. Inference: the plain xlsx filter cannot write a VBA part, so VBA detection must run on the original (as SPEC 5.4.1 says).
- Ubuntu 24.04 (noble, component universe): `libreoffice-calc-nogui` 4:24.2.7-0ubuntu0.24.04.7 on amd64, "office productivity suite -- spreadsheet (no GUI variant)", depends on `libreoffice-core-nogui` (or `libreoffice-core`) and `libreoffice-common` [xe-ubu-calc]; `libreoffice-nogui` is the metapackage of all nogui parts [xe-ubu-nogui]. `/usr/bin/soffice` is in `libreoffice-common` [xe-ubu-common]; `soffice.bin` is in `libreoffice-core-nogui` [xe-ubu-core]. Inference (not run): `apt-get install --no-install-recommends libreoffice-calc-nogui` provides `soffice`.
- GitHub runner `ubuntu-24.04` (readme on `main`: image 20261129.29.1, OS 24.04.5 LTS) does not mention LibreOffice, so it is **not preinstalled** [xe-gh-ubuntu]. Whether `universe` is enabled on the runner was not checked.

### Exported VBA text (`.bas`, `.cls`, `.frm`)
- Export File dialog: "Unless you specify a filename extension, Visual Basic automatically adds the default filename extension .frm for form, .bas for modules, or .cls for class modules" [xe-vba-export]. That document modules (`ThisWorkbook`, `Sheet1`) export as `.cls`: community forum only (search summary).
- MS-VBAL 4.2 [xe-vbal-mod]: a module is a header and a body. `procedural-module-header = attribute "VB_Name" attr-eq quoted-identifier attr-end`; `class-module-header = 1*class-attr` over `VB_Name`, `VB_GlobalNameSpace` ("False"), `VB_Creatable` ("False"), `VB_PredeclaredId`, `VB_Exposed`, `VB_Customizable`; `attribute = LINE-START "Attribute"`, `attr-eq = "="`. Missing class attributes default to False. The module name is the `VB_Name` value, at most 31 characters, distinct within a project. The tools that write headers are out of scope, "so their contents, including the version and all text between "BEGIN" and "END" at the start of the file is not part of the module body and is not required to conform to the VBA grammar."
- Exact class header, community source only [xe-rd-class]: `VERSION 1.0 CLASS`, `BEGIN`, `MultiUse = -1  'True`, `END`, then `Attribute VB_Name = "Thing"` and the other attributes; "if you export a standard module, it will not have that header". `.frm` headers (`VERSION 5.00`, `Begin {GUID} ...`) and the `.frx` file: not verified.
- Inference for the reader: skip an optional `VERSION` line and an optional `BEGIN` ... `END` block, then read `Attribute <name> = <value>` lines until the first other line.

[xe-xls-vba]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/27d93f33-eaa9-41d4-9ec0-7f2a69d8ff5f
[xe-xls-file]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/2e6147d9-e8ad-48b0-9ff7-bbfc51ca950d
[xe-xls-obproj]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/884177af-9129-44ce-a21a-e561b5950f52
[xe-xls-obnomacros]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/19b392c4-2173-4c2b-bad0-476c7eeb1aa5
[xe-xls-enc]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/0f2ea0a1-9fc8-468d-97aa-9d333b72d106
[xe-xls-filepass]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/cf9ae8d5-4e8c-40a2-95f1-3b31f16b5529
[xe-xls-encstream]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/3ff73530-461c-4507-9b66-9e18aba3124e
[xe-xls-sxivdrw]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/1d9d8a26-acf8-4281-bbc8-816ced4926a7
[xe-ovba-file]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/005bffd7-cd96-4f25-b75f-54433a646b88
[xe-ovba-ex]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ovba/45959aae-f299-4474-ab19-eedf8331c825
[xe-xlsb-vba]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/0b351d0c-0f5a-498d-bd44-e88dbd298b6c
[xe-xlsb-sig]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/8fbb98c8-bf03-429e-b6e8-ae024539b5b9
[xe-xlsb-sigagile]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/301bfe6b-5acc-4223-81e6-4ee2cc3fc09b
[xe-xlsb-wb]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/be874d90-2b52-4141-b7d7-d33426a615f3
[xe-xlsb-parts]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/64b2cd1e-808a-4c5d-b942-43f67711d41c
[xe-xlsb-activexbin]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xlsb/560e657c-8189-4976-823c-a663aa05fadd
[xe-offmacro-ms]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-offmacro2/1de8055f-535b-4ebc-ba18-8d25e2986c89
[xe-offmacro-ims]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-offmacro2/5623d7b1-eb7c-4347-9bb8-cdbfa1b79e19
[xe-pronom-xlam]: https://pronom.nationalarchives.gov.uk/fmt/628
[xe-pronom-xlsb]: https://pronom.nationalarchives.gov.uk/fmt/595
[xe-oc-overview]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/2995dc93-0564-468c-891a-d950464479fb
[xe-oc-file]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/11dfbc00-031a-44bc-a836-e7b9872438fd
[xe-oc-path]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/20461932-810a-468d-827f-08c68c98b76c
[xe-oc-pkg]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/b60c8b35-2db2-4409-8710-59d88a793f83
[xe-oc-std]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/2895eba1-acb1-4624-9bde-2cdad3fea015
[xe-oc-agile]: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-offcrypto/87020a34-e73f-4139-99bc-bbdf6cf6fa55
[xe-opx-src]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/reader/excel.py"
[xe-opx-wbreader]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/reader/workbook.py (WorkbookParser.pivot_caches)"
[xe-opx-wsreader]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/worksheet/_reader.py (parse_cell, parse_formula)"
[xe-opx-drawings]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/reader/drawings.py (find_images), openpyxl/drawing/spreadsheet_drawing.py (_chart_rels)"
[xe-opx-table]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/worksheet/table.py"
[xe-opx-pivottable]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/pivot/table.py"
[xe-opx-pivotcache]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/pivot/cache.py"
[xe-opx-tokenizer]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/formula/tokenizer.py"
[xe-opx-formulainit]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/formula/__init__.py"
[xe-opx-constants]: https://pypi.org/project/openpyxl/3.1.5/ "wheel 3.1.5: openpyxl/xml/constants.py"
[xe-opx-pivot]: https://openpyxl.readthedocs.io/en/3.1.3/pivot.html
[xe-opx-formula]: https://openpyxl.readthedocs.io/en/3.1.3/formula.html
[xe-opx-tutorial]: https://openpyxl.readthedocs.io/en/3.1.3/tutorial.html
[xe-opx-changes]: https://openpyxl.readthedocs.io/en/3.1.3/changes.html
[xe-xlsx-showas]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/f5b294f2-a168-46c3-b9a9-8e4f0132b78d
[xe-xlsx-datafield]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/9fa014b6-505d-4aec-baf5-9473e2b3dd63
[xe-oi-rowitems]: https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/9ddef912-0683-4190-bad8-456a7ddfca85
[xe-d4j-cachefield]: https://webapp.docx4java.org/OnlineDemo/ecma376/SpreadsheetML/cacheField.html
[xe-d4j-calcitem]: https://webapp.docx4java.org/OnlineDemo/ecma376/SpreadsheetML/calculatedItem.html
[xe-d4j-ptdef]: https://webapp.docx4java.org/OnlineDemo/ecma376/SpreadsheetML/pivotTableDefinition.html
[xe-d4j-r]: https://webapp.docx4java.org/OnlineDemo/ecma376/SpreadsheetML/r_2.html
[xe-sdk-drawing]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/DrawingsPart.json
[xe-sdk-chart]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/ChartPart.json
[xe-sdk-chartex]: https://raw.githubusercontent.com/dotnet/Open-XML-SDK/main/data/parts/ExtendedChartPart.json
[xe-dml-chart]: https://raw.githubusercontent.com/python-openxml/python-docx/master/ref/xsd/dml-chart.xsd
[xe-qa-mashup]: https://learn.microsoft.com/en-us/answers/questions/214487/documentation-on-valid-power-query-querytable-conn
[xe-lo-start]: https://help.libreoffice.org/latest/en-US/text/shared/guide/start_parameters.html
[xe-lo-filters]: https://help.libreoffice.org/latest/en-US/text/shared/guide/convertfilters.html
[xe-lo-macrosec]: https://help.libreoffice.org/latest/en-US/text/shared/optionen/macrosecurity_sl.html
[xe-lo-vba]: https://help.libreoffice.org/latest/en-US/text/shared/optionen/01130100.html
[xe-lo-common]: https://raw.githubusercontent.com/LibreOffice/core/master/officecfg/registry/schema/org/openoffice/Office/Common.xcs
[xe-lo-calc]: https://raw.githubusercontent.com/LibreOffice/core/master/officecfg/registry/schema/org/openoffice/Office/Calc.xcs
[xe-ubu-calc]: https://packages.ubuntu.com/noble/libreoffice-calc-nogui
[xe-ubu-nogui]: https://packages.ubuntu.com/noble/libreoffice-nogui
[xe-ubu-common]: https://packages.ubuntu.com/noble/amd64/libreoffice-common/filelist
[xe-ubu-core]: https://packages.ubuntu.com/noble/amd64/libreoffice-core-nogui/filelist
[xe-gh-ubuntu]: https://raw.githubusercontent.com/actions/runner-images/main/images/ubuntu/Ubuntu2404-Readme.md
[xe-vba-export]: https://learn.microsoft.com/en-us/office/vba/language/reference/user-interface-help/export-file-dialog-box
[xe-vbal-mod]: https://learn.microsoft.com/en-us/openspecs/microsoft_general_purpose_programming_languages/ms-vbal/4599fae2-3f41-4e70-968e-2398741f446b
[xe-rd-class]: https://rubberduckvba.blog/2019/07/08/about-class-modules/

## Legacy oracle: T-SQL semantics, sqlglot tsql to duckdb, SQL Server in CI (legacy-oracle)

All facts retrieved 2026-12-22 for `legacy-oracle`. This section adds to "T-SQL decimal arithmetic", "SQL Server 2019 container", "date_add / date_diff", "Division" and "round(x, n)" above, which still hold. Microsoft Learn pages are hosted docs without a version tag (default view SQL Server 2025; the `updated_at` date of each page is given in the link list). DuckDB pages are the versioned `1.5` docs (the lock has DuckDB 1.5.6). **sqlglot facts come from reading the installed wheel `sqlglot-30.40.0` (`.venv/lib/python3.12/site-packages/sqlglot/`, paths below are relative to it); nothing was run, because the session that wrote this had no shell.** So no emitted SQL string here is a measured output: each one is "derived" from the code path, and every one needs a probe (`uv run python -c "import sqlglot; print(sqlglot.transpile(sql, read='tsql', write='duckdb')[0])"`) and a DuckDB vector before the oracle relies on it. "Inference" marks a conclusion that no source states. "Not documented" means the pages read do not say.

### T-SQL: CONVERT styles and truncation
- Styles [lo-cast]: 20 or 120 = `yyyy-MM-dd HH:mm:ss` (ODBC canonical, 24-hour); 21, 25 or 121 = `yyyy-MM-dd HH:mm:ss.fff`, "default for time, date, datetime2, and datetimeoffset"; 23 = `yyyy-MM-dd` (ISO8601); 12 = `yyMMdd`, 112 = `yyyyMMdd` (ISO); 126 = `yyyy-MM-ddTHH:mm:ss.fff` (no spaces). Footnote 6 (126, 127): "For a milliseconds (`fff`) value of 0, the millisecond decimal fraction value won't display", e.g. `2022-11-07T18:26:20.000` displays as `2022-11-07T18:26:20`. Example O: `CONVERT(NVARCHAR(30), SYSDATETIME(), 126)` gives `2010-07-20T13:44:31.5879025` (7 digits for datetime2). Styles 20/120, 23 and 21/25/121 "always return the century"; styles 1xx with footnote 1 (100, 106, 107, 109, 113, 130) and all `yy` styles are nondeterministic; 23, 112, 120, 126 are not.
- Truncation: "Conversions to binary, char, nchar, nvarchar, varbinary, or varchar are truncated, except" int/smallint/tinyint to char/varchar (`*`, "too short to display") and money, decimal, float, real to any character type (error) [lo-cast]. "When converting from datetime or smalldatetime values, use an appropriate char or varchar data type length to truncate unwanted date parts" [lo-cast]. char and varchar page: "values that are too long for the new data type are truncated" [lo-char]. Example D: `CAST(EnglishProductName AS CHAR(10))` returns `Long-Sleev` [lo-cast].
- Default length when `n` is omitted in CAST or CONVERT: 30; in a declaration: 1 [lo-char].
- Not documented: the output of style 120 or 126 for a **date** (not datetime) input, and that `CONVERT(char(7), <date>, 120)` gives `yyyy-mm`. Inference from the truncation rule: `CONVERT(char(7), d, 120)` = first 7 characters of the formatted string = `yyyy-mm` for datetime and datetime2; for date it holds only if the formatted string starts with `yyyy-mm` (measure it).
- `CONVERT(date, '2026-06-01', 23)`: style 23 is listed as input/output, and footnote 3 says the format column is the "Input when you convert to datetime" [lo-cast]. Not documented for `date` as target; inference: returns `2026-06-01` (measure).

### T-SQL: char(n), varchar(n), trailing spaces
- `char(n)`: "Fixed-size string data", n bytes; varchar(n): variable size [lo-char]. Padding is described for insert into columns: with `ANSI_PADDING ON`, `char(n)` values are padded with trailing blanks to the column length; varchar keeps trailing blanks and is not padded [lo-ansipad]. "In SQL Server 2017 (14.x) and later versions ... ANSI_PADDING is always set to ON" [lo-ansipad].
- **Not documented** on the pages read: that the result of `CAST(x AS char(n))` in an expression is padded with spaces to n, and how a driver returns a char(n) value. Inference: char(n) is fixed size, so padded; measure with `DATALENGTH(CAST('ab' AS char(6)))` and the pyodbc value.
- `CAST(LEFT(s,6) AS varchar(6))`: not documented as such; from the rules above it returns the first 6 characters, unpadded, with trailing spaces kept if `s` has them.
- Comparison: "Transact-SQL considers the strings 'abc' and 'abc ' to be equivalent for most comparison operations. The only exception to this rule is the LIKE predicate" (when the right side of LIKE has a trailing space). `SET ANSI_PADDING` "affects storage but not comparisons" [lo-strcmp]. Inference: `=`, `<`, `>`, GROUP BY and DISTINCT on strings are blind to trailing spaces in SQL Server; DuckDB's text page says nothing about trailing spaces [lo-duck-text], so assume exact comparison there and add a correction rule plus a vector.

### T-SQL: decimal arithmetic and rounding
- Result type table [lo-precision] (re-read; same as "T-SQL decimal arithmetic" above): `e1*e2` precision `p1+p2+1`, scale `s1+s2`; `e1/e2` precision `p1-s1+s2+max(6, s1+p2+1)`, scale `max(6, s1+p2+1)`; `+`/`-` scale `max(s1,s2)`. A non-decimal operand uses the precision and scale of its type; "an int data type ... has a precision of 10 ... and a scale of 0". Above 38: for `*` and `/` the scale becomes `min(scale, 38-(precision-scale))` if the integral part is below 32 ("The result might be rounded in this case"), stays if below 6 when the integral part is above 32, and becomes 6 if above 6 when the integral part is above 32.
- `SUM(decimal(p,s))` = `decimal(38,s)` [ms-sum]; integer / integer truncates [ms-divide]; the last digit of a decimal division is truncated (measured on 2019, see above).
- Conversion: "By default, SQL Server uses rounding when converting a number to a decimal or numeric value with a lower precision and scale"; overflow is error 8115 when ARITHABORT or ANSI_WARNINGS is ON [lo-decimal]. CAST page: numeric to numeric "Round", numeric to int "Truncate", float to numeric "Round"; `CAST(10.6496 AS NUMERIC)` = 11, `CAST(-10.6496 AS NUMERIC)` = -11 [lo-cast].
- **Not documented**: the tie rule of CAST/CONVERT to decimal. Only `ROUND` states half away from zero [ms-round]. Inference: CAST ties go away from zero too; measure `CAST(0.125 AS decimal(4,2))` and `CAST(-0.125 AS decimal(4,2))`.

### T-SQL: functions and clauses
- `EOMONTH(start_date [, month_to_add])` returns **date**; with an offset it adds months first and raises an error on overflow; examples: datetime `'12/1/2024'` gives `2024-12-31`, `EOMONTH('2024-12-31', -1)` = `2024-11-30` [lo-eomonth].
- `DAY(date)` returns **int**, the same value as `DATEPART(day, date)`; time-only input returns 1; `DAY(0)` = 1 (0 = 1900-01-01) [lo-day].
- `DATEADD` returns the input type; `DATEDIFF` counts boundaries (see "date_add / date_diff" above, [ms-dateadd], [ms-datediff]).
- `ISNULL(check, replacement)`: "Returns the same type as check_expression"; the replacement "is implicitly converted to the type of check_expression" and "can be truncated if replacement_value is longer than check_expression"; a literal NULL first argument gives the replacement's type [lo-isnull].
- `NULLIF(a, b)`: "Returns the same type as the first expression"; equal inputs give "a null value of the type of the first expression" [lo-nullif].
- `TOP (expression)`: converted to bigint; "When you use TOP with the ORDER BY clause, the result set is limited to the first n number of ordered rows. Otherwise, TOP returns the first n number of rows in an undefined order"; `TOP (@p)` is a documented example; parentheses are optional only for an integer constant; WITH TIES needs ORDER BY and the order of tied rows "is arbitrary" [lo-top]. Inference: `TOP 1 ... ORDER BY k` with ties on `k` is nondeterministic in SQL Server, so live and emulated outputs can differ unless the ORDER BY is unique.
- APPLY: the right side "is evaluated against every row of the left_table_source"; with CROSS "no rows are produced" for a left row whose right side is empty; with OUTER one row is produced [lo-from]. A `TOP 1 ... ORDER BY` subquery inside APPLY is not shown in the docs; inference: per left row, the first row by that order.
- `BETWEEN`: TRUE if `test >= begin` and `test <= end` (inclusive); NULL inputs follow the two comparisons [lo-between].
- `ROW_NUMBER()` returns **bigint**, ORDER BY is required, and it is nondeterministic unless the partition and ORDER BY values are unique [lo-rownumber].
- Table hints: `NOLOCK` = `READUNCOMMITTED` (dirty reads). `NOLOCK`, `READUNCOMMITTED`, `UPDLOCK`, `REPEATABLEREAD`, `SERIALIZABLE`, `READCOMMITTED`, `TABLOCK`, `TABLOCKX`, `PAGLOCK`, `ROWLOCK`, `NOWAIT`, `READPAST`, `XLOCK`, `SNAPSHOT` and `NOEXPAND` may be written without `WITH` (`FROM t (TABLOCK)`), alone; omitting `WITH` is deprecated [lo-hints].

### DuckDB 1.5
- `VARCHAR(n)`: "The maximum length n has no effect and is only provided for compatibility"; `CHAR(n)` is listed as an alias of `VARCHAR(n)`; to limit length use `CHECK (length(val) <= 10)` [lo-duck-text]. So **a cast to VARCHAR(n) or CHAR(n) neither truncates nor pads.** Padding and trailing-space comparison: not documented [lo-duck-text].
- DECIMAL: width 1 to 38, scale 0 to width, default `DECIMAL(18,3)`; stored as INT16/INT32/INT64/INT128 by width [lo-duck-numeric].
- Division: "DuckDB uses approximate floating-point arithmetic for all divisions that involve fixed-point decimals and accordingly returns floating-point data types" [lo-duck-numeric]. The page does not name DOUBLE. Integer / integer is floating point and `//` is integer division ([duck-num], above).
- Rounding in casts [lo-duck-numeric]: DECIMAL to integer: "round to the nearest integer, with ties (halfs) rounded away from zero"; FLOAT or DOUBLE to integer: "ties (halfs) rounded to the nearest even number". **Not documented**: the rounding of DOUBLE to DECIMAL(p,s) and of DECIMAL to a DECIMAL with a lower scale [lo-duck-numeric], [lo-duck-cast]. Overflow in a cast throws an error [lo-duck-cast]. `round(v, s)` ties: not documented (see "round(x, n)" above).
- Inference for parity: `CAST(CAST(COUNT(*) AS decimal(18,4)) / n AS decimal(18,4))` computes a DOUBLE quotient in DuckDB but a truncated `decimal(p, max(6, ...))` quotient in SQL Server, then each engine rounds to 4 places with its own (partly undocumented) rule. The last digit can differ; a correction rule needs vectors.
- `LATERAL`: "allows subqueries in the FROM clause to refer to previous subqueries"; "DuckDB detects when LATERAL joins should be used, making the use of the LATERAL keyword optional"; only the comma form is shown (`FROM range(3) t(i), LATERAL (SELECT i + 1) t2(j)`) [lo-duck-from]. Not documented on that page: `ORDER BY ... LIMIT` inside a lateral subquery, `JOIN LATERAL ... ON true`, `LEFT JOIN LATERAL`, and whether `INNER JOIN` without `ON` parses. Measure on 1.5.6.
- `strftime(date|timestamp, format)` returns a string; `strptime` returns a timestamp (`1992-03-02 00:00:00` for a date-only input) [lo-duck-fmt]. Codes: `%Y` year with century; `%m`, `%d`, `%H`, `%M`, `%S` zero-padded; `%-m`, `%-d` not padded; `%f` microseconds `000000 - 999999`; `%g` milliseconds `000 - 999`; `%n` nanoseconds [lo-duck-fmt].
- `last_day(DATE '1992-09-20')` = `1992-09-30`; `date_diff(part, start, end)` = "The number of part boundaries between startdate and enddate, inclusive of the larger date and exclusive of the smaller date"; `DATE + 5` = `1992-03-27` but `DATE + INTERVAL 5 DAY` = `1992-03-27 00:00:00` (a timestamp) [lo-duck-date].

### sqlglot 30.40.0: tsql to duckdb (read, not run)
Parse side (`parsers/tsql.py`) and generate side (`generators/duckdb.py`, `generator.py`):
- `CONVERT(type, value, style)` becomes `exp.Convert`; `Generator.convert_sql` (`generator.py` 5831-5871) looks the style up in `TSQL.CONVERT_FORMAT_MAPPING` (`dialects/tsql.py` 97-137): `"23": "%Y-%m-%d"`, `"112": "%Y%m%d"`, `"120": "%Y-%m-%d %H:%M:%S"`, `"121": "%Y-%m-%d %H:%M:%S.%f"`, `"126": "%Y-%m-%dT%H:%M:%S.%f"`. Target DATE gives `exp.StrToDate`; DATETIME/DATETIME2 gives `exp.StrToTime`; a text type with a length gives `TryCast(TimeToStr(value, fmt), to)` (TRY_CAST, because the parsed Convert has no `strict`); a text type without a length gets length 30. DuckDB writes `TimeToStr` as `STRFTIME(x, fmt)` (line 1860) and maps CHAR, VARCHAR, NCHAR, NVARCHAR to `TEXT`, keeping the length (lines 1916-1937, `generator.py` 1896-1914).
- Derived outputs and verdicts:
  - `CONVERT(char(7), d, 120)` -> `TRY_CAST(STRFTIME(d, '%Y-%m-%d %H:%M:%S') AS TEXT(7))`. **Wrong**: DuckDB ignores the length [lo-duck-text], so the result is the full 19-character string, not `yyyy-mm`. Also TRY_CAST turns errors into NULL.
  - `CONVERT(varchar(10), d, 23)` -> `TRY_CAST(STRFTIME(d, '%Y-%m-%d') AS TEXT(10))`. Correct value (the string is exactly 10 characters), if DuckDB accepts `TEXT(10)` (not documented; probe).
  - `CONVERT(char(8), d, 112)` -> `TRY_CAST(STRFTIME(d, '%Y%m%d') AS TEXT(8))`. Correct value (8 characters); no padding needed.
  - `CONVERT(varchar(19), d, 126)` -> `TRY_CAST(STRFTIME(d, '%Y-%m-%dT%H:%M:%S.%f') AS TEXT(19))`. **Wrong**: `%f` always writes 6 digits [lo-duck-fmt] and the length is ignored, so DuckDB returns 26 characters; T-SQL returns 19 (truncated). Without truncation it would still differ: T-SQL writes 3 digits for datetime, 7 for datetime2, and none when the milliseconds are 0 [lo-cast].
  - `CONVERT(date, s, 23)` -> `exp.StrToDate`, written by `strtodate_sql` (lines 2958-2966) as `CAST(STRPTIME(s, '%Y-%m-%d') AS DATE)`. Correct for well-formed input.
  - `CAST(x AS varchar(6))` -> `CAST(x AS TEXT(6))`; `CAST(x AS char(6))` -> `CAST(x AS TEXT(6))`. **Wrong** when `x` is longer than 6 (no truncation in DuckDB) and, for char, when it is shorter (no padding).
  - `EOMONTH(d)` -> `exp.LastDay(TsOrDsToDate(d))` (`_build_eomonth`, lines 177-187); DuckDB `_last_day_sql`. Expected `LAST_DAY(CAST(d AS DATE))`; correct.
  - `DAY(EOMONTH(d))` -> `exp.Day(TsOrDsToDate(...))` (lines 387-391). Expected correct (int day of month).
  - `DATEADD(day, 1 - DAY(@d), @d)` -> `exp.DateAdd` (`build_date_delta`), written by `_date_delta_to_binary_interval_op` (lines 347-384) as a `+ INTERVAL ... DAY` expression. **Type differs**: DATE + INTERVAL is a timestamp in DuckDB [lo-duck-date], DATEADD on a date returns date [ms-dateadd]. Same day, different type and text form.
  - `DATEDIFF(day, a, b)` -> `exp.DateDiff(this=TimeStrToTime(b), expression=TimeStrToTime(a))` (`_build_date_delta`, lines 208-236); `_date_diff_sql` (lines 1011-1036) writes `DATE_DIFF('DAY', <a>, <b>)` with both sides cast to TIMESTAMP. Both engines count boundaries; expected correct for `day`.
  - `ISNULL(a, 0)` -> `build_coalesce(..., is_null=True)`, written as `COALESCE(a, 0)`. Value correct for numeric `a`; **type rule differs**: ISNULL takes the first argument's type and may truncate the replacement [lo-isnull], COALESCE does not.
  - `SELECT TOP (@n) ...` -> `exp.Limit` (`parser.py` 6171-6188, `top=True`), written as `LIMIT`. Correct only with a unique ORDER BY (see TOP above).
  - `CROSS APPLY (SELECT TOP 1 ... ORDER BY ...) lt` -> `exp.Lateral(cross_apply=True)` (`parser.py` 4860-4915) inside a join with no ON; `lateral_op` writes `INNER JOIN LATERAL` and `join_sql` adds no ON (`generator.py` 3084-3175). Derived: `INNER JOIN LATERAL (SELECT ... ORDER BY ... LIMIT 1) AS lt` with no `ON`. **Unknown** whether DuckDB 1.5.6 parses that; probe it, and rewrite to `CROSS JOIN LATERAL` or `JOIN LATERAL ... ON TRUE` if it does not.
  - `WITH (NOLOCK)` and `t (NOLOCK)` -> both parsed into `exp.WithTableHint` (the bare form only for the 15 hints in `BARE_TABLE_HINTS`, lines 324-340 and 744-794); DuckDB sets `TABLE_HINTS = False` (line 1644), so hints are dropped. Correct (DuckDB has no dirty reads to emulate).
  - `CAST(SUM(x) AS decimal(38,2))` -> `CAST(SUM(x) AS DECIMAL(38, 2))`. Syntax correct; the value matches only if both engines round the same way (DuckDB rule not documented).
  - `CAST(CAST(COUNT(*) AS decimal(18,4)) / n AS decimal(18,4))` -> same shape. **Semantics differ**: DuckDB divides in floating point [lo-duck-numeric], SQL Server in decimal with a truncated last digit; see the inference under DuckDB.
  - `@Param`: the T-SQL tokenizer has `VAR_SINGLE_TOKENS = {"@", "$", "#"}` (`dialects/tsql.py` 164) and the base single token `"@"` is `TokenType.PARAMETER` (`tokens.py` 161); DuckDB writes `exp.Parameter` with `PARAMETER_TOKEN = "$"` (line 1640). Whether `@d` is parsed as a parameter (giving `$d`) or as an identifier `@d` could not be settled by reading (the scanner is not in Python source read here). Either way it is not a value; replace parameters with literals before generating.
- Inference: the oracle needs correction rules at least for: text length (truncate with `LEFT(x, n)`, pad char(n) with `RPAD` or compare with trailing spaces trimmed), style 126 fractions, DATEADD result type, decimal division, and the CROSS APPLY join form. Each rule needs a live-versus-emulated vector.

### SQL Server 2022 container on GitHub-hosted runners
- Image `mcr.microsoft.com/mssql/server:2022-latest`; specific tags look like `2022-CU11-ubuntu-22.04` [lo-docker]. Only x86-64 Linux hosts; at least 2 GB of disk and **at least 2 GB of RAM**; Docker Engine 1.8 or later [lo-docker].
- Required: `ACCEPT_EULA` ("Set the ACCEPT_EULA variable to any value"; examples use `Y`) and `MSSQL_SA_PASSWORD` ("at least eight characters" and the password policy: three of four sets, up to 128 characters); `SA_PASSWORD` is deprecated [lo-docker].
- Tools: "Starting with SQL Server 2022 (16.x) CU 14 and SQL Server 2019 (15.x) CU 28, the container images include the mssql-tools18 package", in `/opt/mssql-tools18/bin` instead of `/opt/mssql-tools/bin`; examples call `/opt/mssql-tools18/bin/sqlcmd`. "Recent versions of sqlcmd are secure by default"; add `-No` if the connection fails [lo-docker]. `-C` trusts the server certificate ([ms-sqlcmd], read 2026-12-18; not re-read today).
- Readiness: "The server is ready for connections once the SQL Server error logs display the message: SQL Server is now ready for client connections. This is an informational message; no user action is required" [lo-docker]. **Startup time: not documented.**
- Runners [lo-gh-runners]: standard Linux runner for **public** repositories: 4 CPU, 16 GB RAM, 14 GB SSD, x64; for **private** repositories: 2 CPU, 8 GB RAM, 14 GB SSD, x64. Labels in both rows: `ubuntu-latest`, `ubuntu-24.04`, `ubuntu-22.04`, `ubuntu-26.04`. The page does not say what `ubuntu-latest` maps to; its link points to the Ubuntu 24.04 readme. Inference: both sizes meet the 2 GB minimum.

[lo-cast]: https://learn.microsoft.com/en-us/sql/t-sql/functions/cast-and-convert-transact-sql "updated 2026-11-02"
[lo-char]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/char-and-varchar-transact-sql "updated 2026-11-02"
[lo-ansipad]: https://learn.microsoft.com/en-us/sql/t-sql/statements/set-ansi-padding-transact-sql "updated 2026-10-19"
[lo-strcmp]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/string-comparison-assignment "updated 2026-10-19"
[lo-precision]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/precision-scale-and-length-transact-sql "updated 2026-10-19"
[lo-decimal]: https://learn.microsoft.com/en-us/sql/t-sql/data-types/decimal-and-numeric-transact-sql "updated 2026-10-19"
[lo-eomonth]: https://learn.microsoft.com/en-us/sql/t-sql/functions/eomonth-transact-sql "updated 2026-10-19"
[lo-day]: https://learn.microsoft.com/en-us/sql/t-sql/functions/day-transact-sql "updated 2026-10-19"
[lo-isnull]: https://learn.microsoft.com/en-us/sql/t-sql/functions/isnull-transact-sql "updated 2026-11-02"
[lo-nullif]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/nullif-transact-sql "updated 2026-11-02"
[lo-top]: https://learn.microsoft.com/en-us/sql/t-sql/queries/top-transact-sql "updated 2026-11-02"
[lo-from]: https://learn.microsoft.com/en-us/sql/t-sql/queries/from-transact-sql "updated 2026-11-02"
[lo-between]: https://learn.microsoft.com/en-us/sql/t-sql/language-elements/between-transact-sql "updated 2026-10-19"
[lo-rownumber]: https://learn.microsoft.com/en-us/sql/t-sql/functions/row-number-transact-sql "updated 2026-11-02"
[lo-hints]: https://learn.microsoft.com/en-us/sql/t-sql/queries/hints-transact-sql-table "updated 2026-11-26"
[lo-docker]: https://learn.microsoft.com/en-us/sql/linux/install-upgrade/quickstart-install-docker?view=sql-server-ver16 "updated 2026-10-14, 2022 tab"
[lo-duck-text]: https://duckdb.org/docs/1.5/sql/data_types/text.html
[lo-duck-numeric]: https://duckdb.org/docs/1.5/sql/data_types/numeric.html
[lo-duck-cast]: https://duckdb.org/docs/1.5/sql/data_types/typecasting.html
[lo-duck-from]: https://duckdb.org/docs/1.5/sql/query_syntax/from.html
[lo-duck-fmt]: https://duckdb.org/docs/1.5/sql/functions/dateformat.html
[lo-duck-date]: https://duckdb.org/docs/1.5/sql/functions/date.html
[lo-gh-runners]: https://docs.github.com/en/actions/reference/runners/github-hosted-runners

## Semantic layer: MetricFlow 0.214 and Apache Ossie 0.1.1 (retrieved 2026-12-23)

All facts retrieved 2026-12-23 for the `semantic-layer` problem.

Installed (dist-info in `.venv`): metricflow 0.214.0 (Apache-2.0), dbt-core 1.12.8, dbt-duckdb 1.12.0 and duckdb 1.5.6. The metricflow wheel also ships the packages `metricflow_semantic_interfaces` and `metricflow_semantics` and the module `msi_pydantic_shim` (its `RECORD`). There is no separate `dbt-semantic-interfaces`. dbt-core 1.12.8 requires `metricflow<1.0,>=0.213.0` (`dbt_core-1.12.8.dist-info/METADATA` L37) and imports `metricflow_semantic_interfaces` directly.

**dbt-metricflow is not installed.** There is no dist-info, no `dbt_metricflow` package and no `mf` script in `.venv/bin`. `pyproject.toml` declares only `metricflow = ["metricflow>=0.214"]`, and `uv.lock` has no `dbt-metricflow`. The `metricflow` row of "Binding extras" above is therefore wrong about dbt-metricflow.

Paths are relative to `.venv/lib/python3.12/site-packages/`. The source was **read, not run**. "Inference" marks a conclusion no source states.

### MetricFlow YAML as dbt 1.12 parses it (Q-015)
dbt-core 1.12.8 parses two syntaxes (`dbt/contracts/graph/unparsed.py`, `dbt/parser/schema_yaml_readers.py`).

**v1 (top-level `semantic_models:` and `metrics:`):**
- `semantic_models[]` (`UnparsedSemanticModel`, L965-975): `name`, `model` (`ref('...')`), `config`, `description`, `label`, `defaults: {agg_time_dimension}`, `entities`, `measures`, `dimensions`, `primary_entity`.
- Entity (L214-219): `name`, `type` (`primary|unique|foreign|natural`), `role`, `expr`, `description`, `label`, `config`.
- Dimension (L149-173): `name`, `type` (`categorical|time`), `type_params: {time_granularity, validity_params}`, `expr`, `is_partition`, `description`, `label`, `config`. The MSI schema requires `type_params` on a time dimension. dbt reports a missing granularity as a deprecation (`dbt/contracts/graph/semantic_manifest.py` L127-134).
- Measure (L951-961): `name`, `agg`, `expr`, `agg_params: {percentile, use_discrete_percentile, use_approximate_percentile}`, `non_additive_dimension: {name, window_choice: min|max, window_groupings}`, `agg_time_dimension`, `create_metric`, `description`, `label`, `config`.
- A metric **that has `type_params` is v1** (`UnparsedMetric`, L409-417; the dispatch is in `schema_yaml_readers.py` L664-676). Its keys: `name`, `type`, **`label` (required)**, `description`, `filter`, `time_granularity`, `config`, `meta`, `tags` and `type_params` (L316-371). `type_params` holds:
  - `measure`: a name, or `{name, filter, alias, join_to_timespine, fill_nulls_with}`;
  - `numerator`, `denominator`: each a **metric** name, or `{name, filter, alias, offset_window, offset_to_grain}`;
  - `expr`, and `metrics` (a list of metric inputs);
  - `conversion_type_params`, and `cumulative_type_params: {window, grain_to_date, period_agg: first|last|average}`.
- Putting `window` or `grain_to_date` directly under `type_params` is an error by default. The flag `require_nested_cumulative_type_params` defaults to true (`dbt/contracts/project.py` L378), checked in `semantic_manifest.py` L81-105.

**v2 ("prefer UnparsedMetricV2 instead as of late 2025", `unparsed.py` L410):**
- On a model entry in `models:` (`UnparsedModelUpdate`, L569-585): `semantic_model: true | {name, enabled, group, config}`, `primary_entity`, `agg_time_dimension`, `metrics: [...]`, `derived_semantics: {entities, dimensions}`. Columns gain `entity`, `dimension` and `granularity` (L238-249).
- Metric (`UnparsedMetricV2`, L428-460):
  - common: `name`, `type`, `label` (optional), `description`, `filter`, `time_granularity`, `config`, `hidden`;
  - simple: `agg`, `percentile`, `percentile_type: discrete|continuous`, `join_to_timespine`, `fill_nulls_with`, `expr`, `non_additive_dimension: {name, window_agg, group_by}`, `agg_time_dimension`;
  - cumulative: `window`, `grain_to_date`, `period_agg`, `input_metric`;
  - ratio: `numerator`, `denominator`;
  - derived: `input_metrics` (with `expr`);
  - conversion: `entity`, `calculation`, `base_metric`, `conversion_metric`, `constant_properties`.
- A simple v2 metric needs `agg` (L466-467) and must sit under a model with `semantic_model`. Otherwise parsing fails with "simple metrics in v2 YAML must be attached to semantic_model" (`schema_yaml_readers.py` L477-484). A top-level `metrics:` entry without `type_params` is parsed as v2.
- MSI calls measures legacy: a rule "will be irrelevant once measures are no longer supported" (`metricflow_semantic_interfaces/transformations/convert_count.py` L75-79). MetricFlow turns every measure into a simple metric before planning (`.../transformations/pydantic_rule_set.py` L76-95).

**Enums:**
- `agg` (`metricflow_semantic_interfaces/type_enums/aggregation_type.py`): `sum`, `min`, `max`, `count_distinct`, `sum_boolean`, `average`, `percentile`, `median`, `count`.
- `count` needs an `expr` (`expr: 1` counts rows). It becomes `SUM(CASE WHEN <expr> IS NOT NULL THEN 1 ELSE 0 END)` (`convert_count.py` L57-72, L85-96).
- Metric types (`type_enums/metric_type.py`): `simple`, `ratio`, `cumulative`, `derived`, `conversion`.
- Granularities: `nanosecond` to `year`. DuckDB cannot use `nanosecond` (`metricflow/protocols/sql_client.py` L47-48).

**Filters:**
- `filter` is a string or a list of strings, using Jinja: `{{ Dimension('entity__dim') }}`, `{{ TimeDimension('entity__dim', 'month') }}`, `{{ Entity('entity') }}`, `{{ Metric('metric', group_by=['entity']) }}`. Builder methods: `.grain('day')`, `.date_part('month')`, `.descending(...)` (`metricflow_semantic_interfaces/parsing/text_input/rendering_helper.py` L25-197).
- A filter becomes a WHERE on the rows **before aggregation** (`metricflow/dataflow/builder/dataflow_plan_builder.py` L2111, L2135-2136).

**Shipped JSON Schema:**
- File: `metricflow_semantic_interfaces/parsing/generated_json_schemas/default_explicit_schema.json` (draft-07, title "MetricFlow file schema"), Apache-2.0 like the wheel.
- It describes **MetricFlow's own YAML files**: singular top-level keys `semantic_model`, `metric`, `project_configuration`, and `node_relation: {alias, schema_name, database, relation_name}` instead of `model: ref()`. It does **not** validate dbt YAML.
- Names must match `(?!.*__).*^[a-z][a-z0-9_]*[a-z0-9]$`.

**Time spine:**
- dbt fails to parse a project that has semantic models but no time spine at day grain or finer: "The semantic layer requires a time spine model with granularity DAY or smaller" (`dbt/contracts/graph/semantic_manifest.py` L265-275).
- One way is a model with `time_spine: {standard_granularity_column: <col>, custom_granularities: [...]}` whose column has `granularity: day` (`dbt/artifacts/resources/v1/model.py` L138-146; `semantic_manifest.py` L186-224).
- The other way is the legacy model named `metricflow_time_spine` with a column `date_day` (`dbt/constants.py` L23-25; `semantic_manifest.py` L252-286).
- `MetricFlowEngine` also raises when the manifest has no time spine (`metricflow_semantics/time/time_spine_source.py` L68-69).

### Running MetricFlow in process on DuckDB
1. **Parse.** `dbtRunner().invoke(["parse", ...])` writes `<target>/semantic_manifest.json` and `<target>/osi_document.json` (`dbt/parser/manifest.py` L2633-2656; file names in `dbt/constants.py` L19-20). Parsing validates the semantic manifest (L541-543).
2. **Load.** Use `metricflow_semantics.model.dbt_manifest_parser.parse_manifest_from_dbt_generated_manifest(json_text)`, which returns a `PydanticSemanticManifest`. It applies transforms that dbt does not: "The serialized object in the dbt project does not have all transformations applied" (L23-46). `PydanticSemanticManifest.parse_raw` alone (pydantic v1 API through `msi_pydantic_shim`) skips them.
3. **Engine.** Build `metricflow_semantics.model.semantic_manifest_lookup.SemanticManifestLookup(semantic_manifest)` (L28), then `metricflow.engine.metricflow_engine.MetricFlowEngine(semantic_manifest_lookup, sql_client)` (L441-449). The other arguments are for tests.
4. **SQL client.** metricflow 0.214 ships only the protocol `metricflow.protocols.sql_client.SqlClient` (L66-123), and the wheel has no DuckDB or SQLAlchemy client (`RECORD`). A client must provide:
   - properties `sql_engine_type` (`SqlEngine`) and `sql_plan_renderer` (`SqlPlanRenderer`);
   - methods `query(stmt, sql_bind_parameter_set) -> MetricFlowDataTable`, `execute`, `dry_run`, `close`, `render_bind_parameter_key`.

   For DuckDB use `SqlEngine.DUCKDB` and `metricflow.sql.render.duckdb_renderer.DuckDbSqlPlanRenderer()`, and build rows with `MetricFlowDataTable.create_from_rows(column_names, rows)` (`metricflow/data_table/mf_table.py` L186-193). dbt-metricflow's `AdapterBackedSqlClient(adapter: BaseAdapter)` does this over a dbt adapter, but it is not installed [sl-abc].
5. **Query.**
   - Build the request with `MetricFlowQueryRequest.create(metric_names=[...], group_by_names=["metric_time__month"], where_constraints=[...], order_by_names=[...], limit=..., time_constraint_start=..., time_constraint_end=...)` (L183-229).
   - `engine.query(request)` returns `MetricFlowQueryResult(query_spec, dataflow_plan, sql, result_df: Optional[MetricFlowDataTable], result_table)` (L254-262).
   - `engine.explain(request).sql_statement` gives the SQL without running it (L265-295).
   - Group-by names join `metric_time`, `__` and the grain (`metricflow_semantic_interfaces/naming/keywords.py`).
6. **Results lose precision.** `MetricFlowDataTable` turns `Decimal` into `float` and `date` into `datetime`, and drops time zones (`mf_table.py` L252-279). Inference: fixtures compared through `result_df` need a tolerance; to keep decimals, run the SQL from explain on DuckDB directly.
7. **Telemetry.** `TelemetryReporter` has only a Python-logger handler (`metricflow/telemetry/reporter.py`; `metricflow_engine.py` L90-91). No network call was found in the metricflow package.

**Arithmetic:**
- Ratio SQL is `CAST(num AS DOUBLE) / CAST(NULLIF(den, 0) AS DOUBLE)` (`metricflow/sql/render/expr_renderer.py` L351-370). There is no integer division, a zero or NULL denominator gives NULL, and the result is a double.
- A derived `expr` is pasted in as raw SQL (`metricflow/plan_conversion/to_sql_plan/dataflow_to_subquery.py` L661-666), so integer division in it follows the engine (see "Division" above).
- `fill_nulls_with` becomes a COALESCE on simple and cumulative metrics (L646-660).

**CLI alternative: dbt-metricflow 0.16.0.**
- PyPI upload 2026-11-16, Apache-2.0. It requires `metricflow==0.214.0`, `dbt-core<1.13,>=1.11` and `update-checker`, and has an extra `dbt-duckdb` [sl-pypi].
- None of the 40 newest tags of `dbt-labs/metricflow` is a dbt-metricflow tag, so dbt-metricflow was read at tag `v0.214.0`, which matches its `metricflow==0.214.0` pin. Script: `mf = 'dbt_metricflow.cli.main:cli'` [sl-mfpy].
- Command: `mf query --metrics a,b --group-by metric_time__month --where "<sql>" --order metric_time__month --limit N --start-time <iso8601> --end-time <iso8601> --csv <path> --explain --decimals N --quiet`. `--metrics`, `--group-by` and `--order` are comma-separated; `--where` repeats [sl-mfutil], [sl-mfmain].
- It reads `<project>/target/semantic_manifest.json`, a fixed path, so a custom target path is not found. It never runs `dbt parse`; it runs `dbt debug --quiet` [sl-mfdca].
- The project and profiles directories come from `DBT_PROJECT_DIR` / `DBT_PROFILES_DIR`, or else the working directory [sl-mfcfg].
- Every invocation runs `UpdateChecker().check(...)` [sl-mfmain]. Inference: that is a network call, so not usable in unit tests.

### SQL engines (Q-005)
- `SqlEngine` (`metricflow/protocols/sql_client.py` L15-30) has 10 members: BigQuery, DuckDB, Redshift, Postgres, Snowflake, Databricks, Trino, Vertica, Athena, ClickHouse.
- Renderers in `metricflow/sql/render/`: `athena.py`, `big_query.py`, `clickhouse.py`, `databricks.py`, `duckdb_renderer.py`, `postgres.py`, `redshift.py`, `snowflake.py`, `trino.py`, `vertica.py` (`RECORD` L131-143).
- **No Microsoft Fabric, SQL Server or Synapse** engine or renderer exists. dbt-metricflow's `SupportedAdapterTypes` lists the same ten, and any other adapter type raises `ValueError` [sl-abc]. dbt-metricflow has an extra `dbt-clickhouse<2,>=1.8` [sl-pypi].

### Apache Ossie 0.1.1 (Q-004)
**Release and format:**
- `apache/ossie` has one tag, `osi-0.1.1-rc1`, and no GitHub releases [os-tags]. At that tag, `version.txt` is `0.1.1`, and the Version History of `spec.md` says "0.1.1 | 2025-12-11 | Initial release" [os-spec].
- The site calls it "a declarative YAML standard"; its example is `version: "0.3.0.dev0"`, which is main [os-site]. Every example in the spec is YAML.
- Schema: `core-spec/osi-schema.json` (JSON Schema 2020-12, `$id` `https://github.com/open-semantic-interchange/OSI/core-spec/osi-schema.json`), next to `core-spec/spec.yaml` [os-schema]. The newer name `ossie-schema.json` exists on main only.

**Field names** (`*` = required; every object has `additionalProperties: false` except AIContext) [os-schema]:
- Root: `version`* (const `"0.1.1"`), `dialects` (`ANSI_SQL`, `SNOWFLAKE`, `MDX`, `TABLEAU`, `DATABRICKS`, `MAQL`), `vendors` (`COMMON`, `SNOWFLAKE`, `SALESFORCE`, `DBT`, `DATABRICKS`, `GOODDATA`), `semantic_model[]`*.
- SemanticModel: `name`*, `description`, `ai_context`, `datasets[]`* (at least 1), `relationships[]`, `metrics[]`, `custom_extensions[]`.
- Dataset: `name`*, `source`*, `primary_key[]`, `unique_keys[[]]`, `description`, `ai_context`, `fields[]`, `custom_extensions[]`.
- Field: `name`*, `expression`*, `dimension: {is_time}`, `label`, `description`, `ai_context`, `custom_extensions[]`. Fields use "scalar SQL expressions (no aggregations)" [os-spec].
- Expression: `{dialects: [{dialect*, expression*}]}`, at least 1.
- Relationship: `name`*, `from`*, `to`*, `from_columns[]`*, `to_columns[]`*.
- Metric: `name`*, `expression`*, `description`, `ai_context`, `custom_extensions[]`. Metrics are "aggregate expessions [sic] on fields" that "can span multiple datasets" [os-spec].
- CustomExtension: `{vendor_name*, data*}`, where `data` is a JSON string. AIContext: a string, or an open object `{instructions, synonyms[], examples[]}`.

**What 0.1.1 cannot express:** neither the schema nor the spec has a metric that references another metric, a metric type, cumulative windows or grain-to-date, filters as a construct, parameters, rounding, a time grain (only `is_time`), units, currency, or datatypes. A ratio or derived metric can exist only as one aggregate SQL string [os-schema], [os-spec].

**Licence:**
- `LICENSE` is Apache-2.0. The README says "All code in this repository is licensed under the Apache 2.0 license" and "The specification and documentation is licensed under the Creative Commons Attribution license (CC BY)". `LICENSE-Docs` is CC BY 4.0 [os-readme].
- Which licence covers `osi-schema.json` is not stated. Both allow vendoring with attribution (plus the NOTICE for Apache-2.0).

**Converters:**
- The tag has `converters/gooddata`, `polaris`, `salesforce` and `snowflake` [os-conv]. There is none for dbt or MetricFlow, Databricks or Fabric.
- The installed metricflow 0.214 has `metricflow.converters.msi_to_osi.MSIToOSIConverter` and `metricflow.converters.osi_to_msi.OSIToMSIConverter`, and dbt-core 1.12 uses both:
  - dbt writes `target/osi_document.json` on every manifest write (`dbt/parser/manifest.py` L2638; `dbt/contracts/graph/semantic_manifest.py` L152-175).
  - dbt loads OSI `*.json` files from `osi-paths` (default `["osi", "OSI"]`, `dbt/config/project.py` L491-492) for versions `0.1.0` and `0.1.1` (`dbt/constants.py` L22; `dbt/parser/osi.py`). Each dataset must match a dbt model by alias, schema and database.
- What MSI to OSI produces (`msi_to_osi.py`):
  - version `"0.1.1"`, one semantic model named `semantic_model`, and dataset `source` set to the relation name;
  - entities, dimensions and measures become fields, and relationships come from entities;
  - **ratio** becomes `(num) / (den)` with no NULLIF and no cast (L298-329), unlike the engine's SQL;
  - **derived** becomes `expr` with the inputs substituted (L331-351);
  - **cumulative** becomes its base aggregation only, with issue `CUMULATIVE_SEMANTICS_LOSS`;
  - conversion metrics, hidden metrics and natural entities are dropped (L84-108; `metricflow/converters/converter_issues.py`);
  - metric filters become a `CASE WHEN` inside the aggregate (L431-453).
- **The output is not valid 0.1.1 when datatypes are set.** `OSIField` and `OSIMetric` carry a `datatype` ("see apache/ossie core-spec/ossie-schema.json", `metricflow/converters/models.py` L34-46, L85-136), written whenever the MSI datatype is set (`msi_to_osi.py` L105, L154). 0.1.1 has no `datatype` and forbids extra properties. metricflow's dialect and vendor enums also lack `MAQL` and `GOODDATA` (`models.py` L10-17, L49-56).

**main (`0.3.0.dev0`, not used):** the root object is the model itself (no `semantic_model` array). It adds `datatype`, `display_name`, `extended_metadata`, `nonportable_extensions`, a Relationship `cardinality`, Expression `sql` / `nonportable_dialects`, and `TableSource`. It still has no parameters and no filters [os-main].

### Contradictions with the repository (not changed here)
- `docs/examples/binding-template.metricflow.orders.yml`: the metric `net_revenue` has `type_params` and no `label`. dbt 1.12 therefore parses it as v1 `UnparsedMetric`, where `label` is required (`unparsed.py` L409-414), so parsing fails. Inference: the rest of the template is valid v1, but it uses the legacy measures.
- SPEC 10 says the `metricflow` binding is "queried for fixtures". That needs either dbt-metricflow (not installed, and it calls an update checker over the network) or a harness `SqlClient` for DuckDB.
- SPEC 10 and 15.2 export `ossie` "pinned 0.1.1". The built-in dbt/MetricFlow export carries that label but can include `datatype`. Cumulative metrics lose their window, and ratios lose `NULLIF`.

[sl-pypi]: https://pypi.org/pypi/dbt-metricflow/0.16.0/json
[sl-mfpy]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/pyproject.toml
[sl-mfmain]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/dbt_metricflow/cli/main.py
[sl-mfutil]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/dbt_metricflow/cli/utils.py
[sl-mfcfg]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/dbt_metricflow/cli/cli_configuration.py
[sl-mfdca]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/dbt_metricflow/cli/dbt_connectors/dbt_config_accessor.py
[sl-abc]: https://raw.githubusercontent.com/dbt-labs/metricflow/v0.214.0/dbt-metricflow/dbt_metricflow/cli/dbt_connectors/adapter_backed_client.py
[os-site]: https://ossie.apache.org/
[os-tags]: https://api.github.com/repos/apache/ossie/tags
[os-schema]: https://raw.githubusercontent.com/apache/ossie/osi-0.1.1-rc1/core-spec/osi-schema.json
[os-spec]: https://raw.githubusercontent.com/apache/ossie/osi-0.1.1-rc1/core-spec/spec.md
[os-readme]: https://raw.githubusercontent.com/apache/ossie/osi-0.1.1-rc1/README.md "also LICENSE and LICENSE-Docs at the same tag"
[os-conv]: https://github.com/apache/ossie/tree/osi-0.1.1-rc1/converters
[os-main]: https://raw.githubusercontent.com/apache/ossie/main/core-spec/ossie-schema.json

## Modeling patterns: dbt snapshots and DuckDB MERGE (retrieved 2026-12-23)

All facts retrieved 2026-12-23 for the `modeling-patterns` problem. Installed: dbt-core 1.12.8, dbt-adapters 1.25.0, dbt-duckdb 1.12.0, duckdb 1.5.6. Paths are relative to `.venv/lib/python3.12/site-packages/`; `snapshots/` is short for `dbt/include/global_project/macros/materializations/snapshots/`. The source was **read, not run**: no experiment was made, so behaviour that matters needs a test. "Inference" marks a conclusion no source states. The dbt docs pages are not versioned, so where they and the installed source differ, the source counts.

### Defining a snapshot
- YAML form: `snapshots[]` with `name`, `relation: ref('...')|source('...', '...')`, `description` and `config` ([mp-snap]). The SQL `{% snapshot %}` block with a `config()` call still works but is "a legacy method" since 1.9 ([mp-snapcfg]).
- An entry with `relation` becomes a node whose SQL is `select * from {{ <relation> }}` (`dbt/parser/schemas.py` L325-372, L366). `relation` must be one plain `ref` or `source` expression (`dbt/clients/jinja_static.py` L179-212). An entry without `relation` only patches a SQL snapshot.
- Locations: `.sql` snapshot blocks are read only from `snapshot-paths` (default `["snapshots"]`, `dbt/config/project.py` L489). YAML files are read from every source path, `models/` included (`dbt/parser/read_files.py` L446-450, L476-480; `project.py` L495-503). The docs disagree with each other: [mp-paths] allows YAML snapshots next to models since 1.9, [mp-snap] says "you cannot co-locate snapshots and models in the same directory". The source has no such check for YAML.
- `relation` may point to an **ephemeral** model; the docs recommend it for transformations ([mp-snap]). Its SQL is added as a CTE like for any other node (`dbt/compilation.py` L526-625). Inference: a view or table model works too, because the SQL is a plain `select * from <relation>`.
- Config keys (`dbt/artifacts/resources/v1/snapshot.py` L10-42):
  - `strategy`: `check`, `timestamp`, or a custom name that resolves to the macro `snapshot_<name>_strategy` (`snapshots/strategies.sql` L4-32; [mp-strategy]);
  - `unique_key`: a string or a list; `check_cols`: `all` or a list; `updated_at`; `dbt_valid_to_current` (a SQL expression);
  - `snapshot_meta_column_names`, with exactly the keys `dbt_valid_from`, `dbt_valid_to`, `dbt_scd_id`, `dbt_updated_at`, `dbt_is_deleted`;
  - `hard_deletes`: `ignore` (default), `invalidate`, `new_record`; any other value is an error, and so is combining it with the legacy `invalidate_hard_deletes` (`dbt/adapters/base/impl.py` L2060-2079);
  - `schema`, `database`, `alias`, and the older `target_schema` / `target_database`.
- `unique_key`, `check_cols` and `updated_at` are pasted into the SQL unquoted (`snapshots/helpers.sql` L303-312; `strategies.sql` L116). Inference: names that need quotes must be written with them.
- **`generate_schema_name` applies to snapshots**: the same parser code sets database, schema and alias for every node (`dbt/parser/base.py` L303-333, L449-453; [mp-snap]). `target_schema`, when set, overrides the result (L327-331).

### Running and rebuilding
- `dbt build` has a runner for snapshots in the same queue as models (`dbt/task/build.py` L45-54, L115-139) and runs selected resources "in DAG order" ([mp-build]). A model that calls `ref('<snapshot>')` therefore runs after it. `--select <name>` matches the last part of the fqn, which is the snapshot name (`schemas.py` L345-346).
- **`--full-refresh` does nothing to a snapshot.** The materialization never calls `should_full_refresh()` (`snapshots/snapshot.sql`, whole file; L88 even passes `full_refresh_mode=False`). The docs say the same, under a note for dbt v2.0 and later ([mp-build]).
- There is no option to rebuild. The first-load branch runs only when the table does not exist (`snapshot.sql` L10-14, L30-34). Inference: a rebuild means dropping the table first, outside or before `dbt build`. An existing view under the same name is an error (L16-18).

### The snapshot time
- One macro gives it: `snapshot_get_time()` (`dbt/include/global_project/macros/adapters/timestamps.sql` L10-16). It is used:
  - as `updated_at` of the `check` strategy when none is configured (`strategies.sql` L153), on the first load too (`helpers.sql` L240-244);
  - for the end of hard-deleted rows, with **both** strategies (`helpers.sql` L145-147), and for `new_record` rows (L44, L194-195).
- On DuckDB (`dbt/include/duckdb/macros/adapters.sql` L434-449):

  ```sql
  {% macro duckdb__current_timestamp() -%}
    now()
  {%- endmacro %}
  {% macro duckdb__snapshot_get_time() -%}
    {{ current_timestamp() }}::timestamp
  {%- endmacro %}
  ```

  The type is `TIMESTAMP` without time zone. The cast from `TIMESTAMPTZ` uses the session time zone, "which defaults to the system time zone" ([mp-ddb-ts]), so **the default is local time, not UTC**.
- `snapshot_string_as_time(ts)` gives `'<ts>'::timestamp` (`adapters.sql` L442-445). No snapshot macro read here calls it.
- **The root project can override it.** `adapter.dispatch(name, 'dbt')` searches the root project first, then `dbt`, and in each package `duckdb__` before `default__` (`dbt/context/providers.py` L160-233; `dbt` is among the dependencies, `dbt/config/runtime.py` L421-460; [mp-dispatch]). Either `duckdb__snapshot_get_time` or `default__snapshot_get_time` in the root project wins; no `dispatch:` config is needed.
  - Override `duckdb__snapshot_get_time`, not `snapshot_get_time`: `get_snapshot_get_time_data_type()` dispatches directly and would skip the second form (`timestamps.sql` L18-24).
- `cast('{{ var("harness_run_at") }}' as timestamp)` fits every place the macro is used: it is a scalar expression of type `TIMESTAMP`, the same type as the default. A `var` without a default raises when missing (`dbt/context/base.py` L174-197), so a build cannot fall back to the clock.
  - Write the value in UTC **without an offset**: for a type without time zone "the offsets or time zone specifications are ignored" ([mp-ddb-ts]).
- With `invalidate` or `new_record`, dbt compares the type of this macro with that of `dbt_updated_at` and only warns when they differ (`helpers.sql` L282-293).

### Strategies
**`check`** (`strategies.sql` L147-189):
- A row changed when, for any checked column, `old != new` or exactly one side is null (L164-173). That is **null-safe**.
- Without `updated_at`: `dbt_valid_from` and `dbt_updated_at` of the new version and `dbt_valid_to` of the closed one are all the snapshot time (`helpers.sql` L72-75, L83-85). With `updated_at` configured, all three take the source column instead.
- **A checked column that the snapshot table does not have yet marks every row as changed** (`strategies.sql` L126-138, L161-162), so each current key gets a new version in that run.

**`timestamp`** (L53-85):
- A row changed when `snapshotted_data.dbt_valid_from < source_data.<updated_at>` (L70-72): strictly greater, and compared with `dbt_valid_from`, not with a stored `updated_at`. A null `updated_at` never counts as a change (inference from SQL comparison rules).
- `dbt_valid_from` of the new version and `dbt_valid_to` of the closed one are the new `updated_at`. **The snapshot time is not used**, except for hard deletes.
- When `updated_at` is equal or older, differences in other columns are ignored.

**Consequence:** only `check` without `updated_at` makes versions start and end at `run_at`. To detect changes through a source timestamp and still use `run_at`, `check_cols: [<timestamp column>]` works (inference); it also reacts when the timestamp goes back.

**Not guarded:** neither strategy checks that the snapshot time is later than the open version's `dbt_valid_from`. Inference: a `run_at` in the past closes a row before it began.

### Writing the rows
- DuckDB gets its own `snapshot_merge_sql`, without `MERGE` (`dbt/include/duckdb/macros/snapshot_helper.sql` L6-22): an `update` of `dbt_valid_to` where `dbt_scd_id` matches, the change type is `update` or `delete` and `dbt_valid_to is null`; then an `insert` of the rows of type `insert`. Both go out in one statement call, followed by one commit (`snapshot.sql` L84-99).
- Columns of a new table, in order: the source columns, `dbt_scd_id`, `dbt_updated_at`, `dbt_valid_from`, `dbt_valid_to`, and `dbt_is_deleted` only with `new_record` (`helpers.sql` L240-247). They can be renamed but not left out. There is **no `is_current` column**.
- The open row has `dbt_valid_to` null, or `dbt_valid_to_current` when set (L296-300).
- New source columns are added with `alter table ... add column` and stay null in old versions (`snapshot.sql` L57-61; `snapshot_helper.sql` L44-50). With `check_cols` as a list that leaves the column out, no new version is made. Columns that leave the source stay in the table, and no type is changed apart from the size of string columns ([mp-snap]).

### Hard deletes and returning keys
- `invalidate` sets `dbt_valid_to` of the open row to the snapshot time (`helpers.sql` L140-156), whatever the strategy.
- A key that returns later is compared only with open rows (L52-67). There is none, so it is inserted as a new version **with identical or changed values alike**, and the gap stays visible. The docs do not describe this case ([mp-hard]).
  - `check`: the new version starts at the snapshot time.
  - `timestamp`: it starts at the source's `updated_at`. Inference: when that did not change, the new version overlaps the closed one and gets the same `dbt_scd_id`.
- `ignore`: the row stays open, so a key that returns unchanged leaves no trace.

### `dbt_scd_id`, duplicates and nulls
- `md5(coalesce(cast(<key> as varchar ), '') || '|' || ... || '|' || coalesce(cast(<updated_at> as varchar ), ''))` over the key columns in order and then the version start (`strategies.sql` L42-47, L74-75, L178-179; `dbt/adapters/base/relation.py` L406-414). For `check` the last part is the snapshot time cast to text.
- Collisions (inference from the formula):
  - Two runs with the same `run_at` and changed data: the open row gets `dbt_valid_to = dbt_valid_from`, and a second row with the same `dbt_scd_id` is added. With unchanged data the second run writes nothing.
  - Null and `''` hash the same, and so do the list keys `('a|b','c')` and `('a','b|c')`.
- **Duplicate source keys raise no error**: dbt "will not test the uniqueness of this key" ([mp-uk]). Inference: the first load inserts both rows with the same `dbt_scd_id` (`check`). From then on each source row is compared with each open row of the key, so differing duplicates produce new versions on every run.
- **Null keys**: a single key is joined with `=` (`helpers.sql` L323-324), a list with `equals()` per column (L316-322), which is also a plain `=` unless the behaviour flag `enable_truthy_nulls_equals_macro` is on (default false; `dbt/include/global_project/macros/utils/equals.sql` L5-14; `dbt/adapters/base/impl.py` L131-135). Inference: a row with a null in any key column never matches, so it is inserted again on every run. `invalidate` closes the previous copy each time; `ignore` leaves them all open.
- Inference: a uniqueness test and a not-null test on the relation the snapshot reads, before the snapshot runs, are needed. dbt has no check of its own.

### DuckDB 1.5: MERGE and transactions
- Conditions: `WHEN MATCHED`, `WHEN NOT MATCHED [BY TARGET]`, `WHEN NOT MATCHED BY SOURCE`. Actions: `UPDATE`, `DELETE`, `INSERT`, `DO NOTHING`, `ERROR`. Every clause can have `AND <condition>`, and a condition can have several clauses, but only one without `AND` ("only one unconditional ... clause is supported") ([mp-ddb-transform], tag v1.5.6). The docs show most of these, but not `DO NOTHING` or `ERROR` ([mp-ddb-merge]).
- `UPDATE` and `DELETE` are rejected under `WHEN NOT MATCHED BY TARGET` only ([mp-ddb-bind], v1.5.6). DuckDB's own test covers `BY SOURCE THEN DELETE` ([mp-ddb-bysource], v1.5.0). **No test or docs example was found for `BY SOURCE [AND ...] THEN UPDATE SET ...`**; the parser and binder accept it.
- Within a condition the first clause that applies wins, in the order written ([mp-ddb-exec], v1.5.6).
- **Several source rows for one target row raise no error in 1.5**: the operator has no check ([mp-ddb-exec]), and the 2.0 migration guide says a MERGE like that "now throws an error instead of silently using one of the source rows" ([mp-ddb-mig]). For `UPDATE ... FROM` the docs do not cover this case.
- Inference: one MERGE cannot close a version and insert its successor from a single source row, because a row gets one action. SCD2 needs a source that lists changed keys twice, or an `UPDATE` followed by an `INSERT` as dbt-duckdb does.
- Statements in one transaction see each other's changes: DuckDB's test runs insert, update, delete and selects on one table inside one transaction and gets the changed rows ([mp-ddb-local], v1.5.6). The docs only state isolation from other transactions ([mp-ddb-tx]). That test creates its table in the same transaction; none was found that updates rows committed earlier and then inserts, although dbt-duckdb does this in every snapshot run.

### Incremental `merge` in dbt-duckdb 1.12.0
Adds to "Incremental models in dbt-duckdb 1.12.0" above.
- `unique_key` as a list or a string gives plain `DBT_INTERNAL_SOURCE.k = DBT_INTERNAL_DEST.k`, joined with `AND` (`dbt/include/duckdb/macros/materializations/incremental_strategy/merge.sql` L12-30). It is **not null-safe**, and the `enable_truthy_nulls_equals_macro` flag has no effect here. Inference: rows with a null key are inserted again on every run.
- `merge_update_columns` limits the `UPDATE SET` list, `merge_exclude_columns` removes columns from it (case-insensitive); setting both is an error (`.../models/incremental/column_helpers.sql` L61-83). Either one switches from `UPDATE BY NAME` to an explicit list (`merge.sql` L67-72, L128-149). New rows still get every column (`INSERT BY NAME`, L74-76). [mp-dd-readme] documents both keys.
- An insert-only merge is possible with `merge_clauses: {when_matched: [{action: do_nothing}], when_not_matched: [{action: insert, mode: by_name}]}` (L67-76, L154-155, L186-187; not in the docs read, inference).

### Contradictions with the repository (not changed here)
- SPEC 32 gives `dimension_scd2` the columns `valid_from`, `valid_to` and `is_current`. dbt snapshots can rename the first two but have no `is_current`, and always add `dbt_scd_id` and `dbt_updated_at`. Identical rows from both bindings need a model or view on top of the snapshot, or the same extra columns in `plain_sql`.
- The dbt binding (`src/harness/bindings/transform/dbt/binding.py` L249) passes `--full-refresh` for a rebuild. Snapshots ignore it, so the binding has to drop the snapshot table itself.
- Contracts do not apply to snapshots (see "Model contracts" above), so the enforced contract of the other models does not cover them.

[mp-snap]: https://docs.getdbt.com/docs/build/snapshots
[mp-snapcfg]: https://docs.getdbt.com/reference/snapshot-configs
[mp-paths]: https://docs.getdbt.com/reference/project-configs/snapshot-paths
[mp-strategy]: https://docs.getdbt.com/reference/resource-configs/strategy
[mp-hard]: https://docs.getdbt.com/reference/resource-configs/hard-deletes
[mp-uk]: https://docs.getdbt.com/reference/resource-configs/unique_key
[mp-build]: https://docs.getdbt.com/reference/commands/build
[mp-dispatch]: https://docs.getdbt.com/reference/dbt-jinja-functions/dispatch
[mp-dd-readme]: https://raw.githubusercontent.com/duckdb/dbt-duckdb/1.12.0/README.md
[mp-ddb-ts]: https://duckdb.org/docs/1.5/sql/data_types/timestamp
[mp-ddb-merge]: https://duckdb.org/docs/1.5/sql/statements/merge_into
[mp-ddb-tx]: https://duckdb.org/docs/1.5/sql/statements/transactions
[mp-ddb-mig]: https://duckdb.org/docs/2.0/operations_manual/migration
[mp-ddb-transform]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/parser/transform/statement/transform_merge_into.cpp
[mp-ddb-bind]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/planner/binder/statement/bind_merge_into.cpp
[mp-ddb-exec]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/persistent/physical_merge_into.cpp
[mp-ddb-bysource]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.0/test/sql/merge/merge_into_by_source.test
[mp-ddb-local]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/test/sql/transactions/test_transaction_local_data.test

## Reference data (dbt seeds)

All facts retrieved 2026-12-23 for the `reference-data` problem. Installed: dbt-core 1.12.8, dbt-adapters 1.25.0, dbt-common 1.39.0, dbt-duckdb 1.12.0, agate 1.9.1, duckdb 1.5.6. Paths are relative to `.venv/lib/python3.12/site-packages/`; `seeds/` is short for `dbt/include/global_project/macros/materializations/seeds/`. The source was **read, not run**: no experiment was made. DuckDB's C++ files were read at tag v1.5.6 through a summarizing fetch, so they are cited without line numbers. "Inference" marks a conclusion no source states; "to be tested" marks a point that must be measured before the harness relies on it. The dbt docs pages are not versioned.

### Seed config and properties
- All seven keys are valid in a properties file under `seeds[].config`, and in `dbt_project.yml` with a `+` prefix; seeds cannot be configured from the CSV ([rd-cfg]). In source: `delimiter` (default `,`) and `quote_columns` (default none) in `dbt/artifacts/resources/v1/seed.py` L14-18; `enabled`, `alias`, `schema` in `config.py` L47-59 of the same directory; `column_types` L109-112; `full_refresh` L113.
- `column_types`: a map of column name to database type. The names are **case-sensitive** ([rd-types]) and must equal the header cell exactly. A name that is not in the header gives only a warning and is ignored (`dbt/context/providers.py` L1311-1329).
- `quote_columns`: when unset, dbt quotes the column names (`dbt/adapters/base/impl.py` L1207-1220; no override found in the duckdb adapter's `impl.py`). The docs recommend setting it explicitly ([rd-quote]).
- `schema` and `alias` go through `generate_schema_name` and `generate_alias_name` like every other node (see "Sources, schemas, aliases, databases" above).
- `full_refresh` in the config wins over the `--full-refresh` flag (`dbt/include/global_project/macros/materializations/configs.sql` L6-12).
- `fast` is a key of dbt-duckdb only (next section). dbt's check for unknown config keys runs only for BigQuery, Databricks, Redshift and Snowflake (`dbt/jsonschemas/jsonschemas.py` L19-24, L183-193). Inference: `fast` in the YAML raises no deprecation warning on DuckDB. It is not in the dbt-duckdb README ([rd-dd-readme]).
- **`seed-paths` is not needed** when the CSV files are in `seeds/`: the default is `["seeds"]` (`dbt/config/project.py` L484-486; [rd-paths]). Custom paths must be relative to `dbt_project.yml` ([rd-paths]). Only `.csv` files are read (`dbt/parser/read_files.py` L466-470). YAML files are read from every source path, `seeds/` and `models/` included (`project.py` L495-503).
- **Data tests can be attached to seed columns** with `seeds[].columns[].data_tests` ([rd-seeds]; `dbt/parser/schemas.py` L240-243).
- Model contracts do not cover seeds (see "Model contracts" above).

### `dbt build` with seeds
- `build` runs seeds: the runner map has `NodeType.Seed` (`dbt/task/build.py` L45-54), and the docs say resources run "in DAG order" ([rd-build]). A selected seed runs before the selected models that `ref()` it.
- Data tests on a seed run before the models downstream of it, and a failing test with severity `error` skips them (`build.py` L38-43, L255-260 adds the test edges; [rd-build]).
- **A seed that is only named by `ref()` and not selected is not built.** The queue holds the selected nodes only (`dbt/graph/selector.py` L378-389), and "Whichever resources are selected, those are the ones that `build` will run/test/snapshot/seed" ([rd-build]). Inference: the model then reads the table left by an earlier run, or fails when there is none. Select the seed by name, or use `+<model>` to include all ancestors.

### Loading in dbt-duckdb 1.12.0
- `duckdb__create_csv_table` (`dbt/include/duckdb/macros/seed.sql` L58-84): `create table <this> (<column> <type>, ...)` in header order. The type is the `column_types` entry, otherwise the type agate inferred. No constraints are written.
- `duckdb__seed_column_type` (`dbt/include/duckdb/macros/utils/data_types.sql` L12-20) returns the declared type unchanged, except a bare `float`, which becomes `DOUBLE` when the flag `duckdb_float_as_double` is on.
- `duckdb__load_csv_rows` (`seed.sql` L10-56) has two paths:
  - **`fast` (default true)**: DuckDB reads the CSV file itself, not the agate table (L11-19):

    ```sql
    COPY <this> FROM '<path>' (FORMAT CSV, HEADER TRUE, DELIMITER '<delimiter>', NULLSTR ['', 'null', 'NULL', 'Null'])
    ```

    There is no config to change these options or to add others.
  - `fast: false`: `insert into <this> (<columns>) values (?, ...)` in batches of 10,000 rows, with the values parsed by agate (L22-52).
- **Quoted nulls are read as NULL.** The COPY does not set `allow_quoted_nulls`, whose default is `true`: "Allow the conversion of quoted values to `NULL` values" ([rd-ddb-csv]; also in [rd-ddb-opts]).
  - DuckDB's own tests show it: `42,""` gives NULL by default and an empty string with `allow_quoted_nulls=False` ([rd-ddb-qn]), and a `COPY` into an existing table gives NULL for a column whose quoted values are kept with `allow_quoted_nulls=False` ([rd-ddb-esq]).
  - So `""`, `"null"`, `"NULL"` and `"Null"` all become NULL, quoted or not. The comparison is exact, byte by byte ([rd-ddb-scan]): `nUll` and a cell with only spaces stay text.
  - Consequence: **a seed cannot hold an empty string or the text `null`** in a VARCHAR column. The `plain_sql` binding must turn the same four spellings into NULL, or the file check must refuse them.
- The two paths differ. Agate compares after `strip().lower()` (`agate/data_types/text.py` L26-32), so with `fast: false` a cell with only spaces, ` null ` and `nUll` become NULL too.

### What the COPY sniffs
- `auto_detect` is `true` by default ([rd-ddb-opts]) and the dbt-duckdb COPY does not turn it off. The sniffer runs for a COPY as well, even though the columns come from the table ([rd-ddb-mfi]).
  - **Fixed:** delimiter, header, null strings, column names and types. For `COPY` "the types of the table that we are copying into will be used instead" of detected types ([rd-ddb-auto]).
  - **Sniffed:** quote, escape, comment character and line ending, from a sample of 20,480 rows ([rd-ddb-auto], [rd-ddb-dialect]).
- Quote and escape candidates: none, `"` or `'` as the quote, with none, `"`, `'` or `\` as the escape ([rd-ddb-dialect]). **Risk, to be tested:** a file where values begin and end with `'` may be read with `'` as the quote character.
- Comment candidates: none or `#`. `#` is accepted only when at least one `#` line has another number of columns and at least 60% of the detected comment lines qualify ([rd-ddb-dialect]). Inference: data rows that start with `#` and have all columns are kept. To be tested.
- Date and timestamp formats: the docs say the type step is skipped for `COPY`, but the sniffer source calls `DetectTypes()` in every full sniff ([rd-ddb-sniff]). **Not settled:** whether a non-ISO date such as `03/04/2024` fails or is read with a detected format. ISO 8601 dates only, checked by the harness, avoid the question.
- Columns are matched **by position**: without a column list the COPY takes the table's columns in order ([rd-ddb-bind]). With `HEADER TRUE` set by the user, a header name that differs from the table is not an error in the header step ([rd-ddb-header]).
- Rows with too few or too many columns are errors in DuckDB ([rd-ddb-faulty]); `null_padding` is off by default ([rd-ddb-opts]).
- Spaces ([rd-ddb-scan]): unquoted values are not trimmed; spaces inside the quotes are kept; spaces between the closing quote and the delimiter are dropped.
- Doubled quotes are the default escape (`escape` is `"`, [rd-ddb-csv]). The docs pages read say nothing about newlines inside quoted values. **To be tested:** a `""` pair and an embedded newline through this exact COPY, also in a file whose only quoted value is the last one.

### Agate reads the file first
- `load_agate_table()` always parses the whole file, in the `fast` path too (`seeds/seed.sql` L12). There the agate table gives only the column names and the row count (L33-36, and `create_csv_table`).
- Every column in `column_types` is forced to agate `Text` (`dbt_common/clients/agate_helper.py` L59-74) and is skipped by the type tester (`agate/type_tester.py` L102-105, L118-121). **With `column_types` for all columns nothing is inferred**, and no cell can fail a cast: `Text.cast` raises nothing.
- What can still fail in agate, before anything is loaded:
  - a row with more values than the header: `ValueError` (`agate/table/__init__.py` L119-122), reported as a compilation error (`providers.py` L1337-1338; `dbt/exceptions.py` L287-292);
  - a file that is not UTF-8 (`agate_helper.py` L154; a UTF-8 BOM is skipped, L155-156);
  - a cell longer than Python's `csv` field limit (`agate/csv_py3.py` L29-37).
- A row with **fewer** values is padded with nulls by agate (`table/__init__.py` L123-124); only the COPY refuses it.
- An empty or repeated header name is renamed (`agate/utils.py` L266-292: a letter, or `<name>_2`) with a warning only.
- A bad value for the declared type (for example `abc` in a `DECIMAL` column) passes agate and fails in the COPY.
- **Header only, no rows:** the table is created with the declared types and the load is skipped (`seeds/seed.sql` L26-37). An existing table is truncated. A column without `column_types` gets agate's first candidate, `Integer` (inference from `type_tester.py` L123-129).
- A file of 0 bytes: `next(reader)` in `agate/table/from_csv.py` L73 has no header to read. Inference: `StopIteration`, which `load_agate_table` does not catch. To be tested.

### An existing seed table
- Not a full refresh: `truncate table`, then the load. **The table keeps its old columns and types** (`seeds/helpers.sql` L33-44). The docs say renamed or added columns make the load fail and need `--full-refresh` ([rd-seeds]); changed `column_types` need it too ([rd-types]).
- **With the `fast` COPY, a renamed or reordered header with the same number of columns may load silently into the old columns**, because columns are matched by position and dbt compares nothing. Inference from the source above, to be tested. With `fast: false` the insert names the columns (`seed.sql` L24, L37), so a renamed column fails.
- Full refresh (config or flag): the table is dropped and created again from the new header and types (`helpers.sql` L35-37).
  - The drop is `drop table if exists ... cascade` where the catalog supports it (`dbt/include/duckdb/macros/adapters.sql` L368-376). Whether DuckDB then drops dependent views was not checked.
  - The drop runs with `auto_begin=False` (L369), while the create and the load open a transaction (`seed.sql` L18, L79). Inference: when no transaction is open yet, the drop commits on its own, and a load that fails afterwards leaves no table. To be tested.
- A **view** with the same name is an error (`seeds/seed.sql` L24-25).
- Inference: `full_refresh: true` in each seed's config makes column and type changes safe without a flag. Seeds are small, so the cost is low.

### Seed size and state
- dbt hashes a seed's content up to 1 MiB (`--maximum-seed-size-mib`, `DBT_ENGINE_MAXIMUM_SEED_SIZE_MIB`, default 1, 0 means no limit; `dbt/cli/params.py` L334-340). A larger file gets a hash of its path only (`dbt/parser/read_files.py` L135-148; `dbt/contracts/files.py` L170-174), so `state:modified` misses content changes ([rd-state]).
- It does not limit loading, and `dbt build --select` without `state:` does not use it. Inference: it has no effect on the harness, which selects by name and passes `--no-partial-parse` (`src/harness/bindings/transform/dbt/binding.py` L289-301).

### To be tested before relying on it
1. `""`, `"null"`, a cell with only spaces, and spaces around quoted and unquoted values, through the dbt COPY and through `plain_sql`.
2. A doubled quote, an embedded newline, CRLF line endings, values wrapped in `'`, and rows starting with `#`.
3. A date that is not ISO 8601, and a decimal with more digits than the declared scale.
4. A renamed or reordered header of the same width without a full refresh.
5. A full refresh whose load fails: is the old table still there?
6. A header-only file and a 0-byte file.

[rd-cfg]: https://docs.getdbt.com/reference/seed-configs
[rd-types]: https://docs.getdbt.com/reference/resource-configs/column_types
[rd-quote]: https://docs.getdbt.com/reference/resource-configs/quote_columns
[rd-paths]: https://docs.getdbt.com/reference/project-configs/seed-paths
[rd-seeds]: https://docs.getdbt.com/docs/build/seeds
[rd-build]: https://docs.getdbt.com/reference/commands/build
[rd-state]: https://docs.getdbt.com/reference/node-selection/state-comparison-caveats
[rd-dd-readme]: https://raw.githubusercontent.com/duckdb/dbt-duckdb/1.12.0/README.md
[rd-ddb-csv]: https://duckdb.org/docs/1.5/data/csv/overview
[rd-ddb-auto]: https://duckdb.org/docs/1.5/data/csv/auto_detection
[rd-ddb-faulty]: https://duckdb.org/docs/1.5/data/csv/reading_faulty_csv_files
[rd-ddb-opts]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/include/duckdb/execution/operator/csv_scanner/csv_reader_options.hpp
[rd-ddb-mfi]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/csv_scanner/table_function/csv_multi_file_info.cpp
[rd-ddb-dialect]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/csv_scanner/sniffer/dialect_detection.cpp
[rd-ddb-sniff]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/csv_scanner/sniffer/csv_sniffer.cpp
[rd-ddb-header]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/csv_scanner/sniffer/header_detection.cpp
[rd-ddb-scan]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/execution/operator/csv_scanner/scanner/string_value_scanner.cpp
[rd-ddb-bind]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/src/planner/binder/statement/bind_copy.cpp
[rd-ddb-qn]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/test/sql/copy/csv/test_allow_quoted_nulls_option.test
[rd-ddb-esq]: https://raw.githubusercontent.com/duckdb/duckdb/v1.5.6/test/sql/copy/csv/empty_string_quote.test

## Report layer: Evidence, Lightdash, openpyxl (Q-028, Q-029)

Retrieved 2026-12-27; the last pages (parts of the Lightdash schemas and types, openpyxl pages) on 2026-12-28. Nothing was installed or run for these notes; what a real build showed later is under "Evidence 40.1.8: seen in a real build". Web pages and source files were read through a summarizing fetch, so they are cited without line numbers; openpyxl was read from the installed package. "Inference" marks a conclusion no source states; "to be tested" marks a point to measure before relying on it.

### Evidence: two products with one name
- **Evidence Core** was announced on 2026-08-26 ([ev-core]): new Markdoc syntax (`{% line_chart ... /%}`), a standalone CLI binary, live queries and no build step ([ev-migrate]). The `main` branch holds only this product; the repository is not archived and is MIT ([ev-repo]).
  - Direct connectors: Snowflake, Fabric, SQL Server, ClickHouse, BigQuery, Databricks, Postgres, Cube, Redshift, Athena, MotherDuck ([ev-llms]). **No local DuckDB file**: none in the docs, none seen in `core/src/connectors`; the MotherDuck page says "no local DuckDB engine is involved" ([ev-motherduck]).
  - Self-hosting is a running server (`evidence serve`, image `evidencedev/serve`) with a direct connector ([ev-selfhost]). The README still says "self-host the generated static site" ([ev-readme]); no static build command was found in the docs.
  - The install page has no version pinning and no checksums ([ev-cli]).
- **The npm version (legacy)** is `@evidence-dev/evidence` 40.1.8, released 2026-02-06, MIT ([ev-npm], [ev-releases]). It is still the `latest` dist-tag, and no `deprecated` field was seen in the version metadata. No later release was found in the 15 newest GitHub releases. Its source is no longer on `main`, only at the tag `@evidence-dev/evidence@40.1.8`. No end-of-support date was found.
  - The official template replaced its scripts with deprecation messages on 2026-08-20. The last usable commit is `4b13d42e157bf0a5218ba8927912abe3f8f1c248` of 2026-02-06 ([ev-template]). `npx degit evidence-dev/template` therefore gives a project that does not build.
- **Node:** `engines` is `>=18`; the docs say "Node.js ≥18.13, 20 or 22" and npm 7 or above ([ev-sysreq]); the repository's `.nvmrc` is 22.11.0. Node 18 and 20 are end of life. **Node 22 is in maintenance LTS until 2027-04-30**, not active LTS. Node 24 (maintenance since 2026-10-20) and 26 (active LTS since 2026-10-28) are not named by the Evidence docs ([node-schedule]).

### Evidence 40.1.8: project
- Template at the commit above: `package.json`, `package-lock.json`, `evidence.config.yaml`, `.npmrc` (`loglevel=error`, `audit=false`, `fund=false`), `pages/index.md`, `sources/needful_things/{connection.yaml,needful_things.duckdb,orders.sql}`, `.evidence/customization/custom-formatting.json`, `degit.json`, `.gitignore`.
- Scripts: `build: evidence build`, `build:strict: evidence build:strict`, `dev: evidence dev --open /`, `sources: evidence sources`, `sources:strict: evidence sources --strict`, `preview: evidence preview`; `"type": "module"`.
- Dependencies needed for DuckDB (inference: the other connectors can be left out of both files): `@evidence-dev/evidence` ^40.1.8, `@evidence-dev/core-components` ^5.4.2, `@evidence-dev/duckdb` ^2.0.1. The template's `overrides` are `jsonwebtoken` 9.0.0, `trim@<0.0.3` `>0.0.3`, `sqlite3` 5.1.5, `axios` ^1.7.4.
- `evidence.config.yaml`: `appearance`, `theme`, and `plugins.components."@evidence-dev/core-components": {}`, `plugins.datasources."@evidence-dev/duckdb": {}`.
- `sources/<name>/connection.yaml`: `name` (letters, digits, `_`, `-`), `type: duckdb`, `options.filename`; optional `buildOptions.batchSize` (default 1,000,000).
  - `filename` is relative to the **source directory**; `:memory:` and `md:` are taken as they are. A file is opened `READ_ONLY`. An `initialize.sql` in the directory runs when the connection opens and is not a source query ([ev-duckdb]).
  - `connection.options.yaml` holds secrets, base64-encoded, and overrides `options`; `EVIDENCE_SOURCE__<name>__<key>` overrides both ([ev-srcconfig]). DuckDB needs neither.
- Each `sources/<source>/<query>.sql` becomes the table `<source>.<query>` ([ev-sources]).
- **Numbers become floats.** The connector maps DECIMAL and BIGINT to a JavaScript number, and the parquet writer maps numbers to `Float64` and dates to `TimestampMillisecond` ([ev-duckdb], [ev-parquet]). Inference: compare with a tolerance or round first; integers above 2^53 lose digits.

### Evidence 40.1.8: pages
- Frontmatter: `title`, `description`, `og:image`, `queries` (files under `queries/`) ([ev-syntax]).
- Query fence: ```` ```sql name ````, in DuckDB dialect. Chaining: `from ${other_query}`, compiled to a subquery; a circular or missing reference is a compiler error ([ev-queries]).
- Inputs in SQL:

  | Component | Form |
  | --- | --- |
  | Dropdown | `'${inputs.x.value}'`; with `multiple`: `in ${inputs.x.value}`, no quotes |
  | ButtonGroup | `'${inputs.x}'` (source: `$inputs[name] = v?.value ?? null`) |
  | TextInput | docs show `{inputs.x.value}` and `{inputs.x}`; the source sets an object with `toString`, `sql` (quoted and escaped) and `search` |
  | DateRange | `'${inputs.x.start}'`, `'${inputs.x.end}'` |
  | DateInput | `'${inputs.x.value}'`; with `range`: `.start`, `.end` |

- An input that is not set yet is the text `(SELECT NULL WHERE 0 /* An Input has not been set */)` ([ev-layout]). **To be tested:** whether a `defaultValue` is already applied when the page is prerendered; no source read settles it for Dropdown and DateRange.
- `fmt` takes an Excel format code (`fmt='#,##0.00'`), a built-in name or a custom one ([ev-fmt]). Built-in names include `num0` to `num4`, `num0k`, `pct0` to `pct3`, `usd2`, `eur0`, `shortdate`, `yyyy`, `id`. The currency list is usd, aud, brl, cad, cny, eur, gbp, jpy, inr, krw, ngn, rub, sek: **no vnd**, so use an Excel code ([ev-builtin]).

### Evidence 40.1.8: components
- `DataTable`: `data` (required), `rows` (10), `title`, `subtitle`, `totalRow` (false), `sort`, `search`, `downloadable`, `groupBy` (one column), `groupType` (`accordion`, `section`), `subtotals`, `subtotalFmt`, `emptySet` (`error`, `warn`, `pass`; default `error`), `emptyMessage` ([ev-datatable]).
- `Column`: `id` (required), `title`, `align`, `fmt`, `fmtColumn`, `totalAgg` (`sum` by default, `mean`, `weightedMean`, `median`, `min`, `max`, `count`, `countDistinct`, or any string or value), `totalFmt`, `weightCol`, `contentType`, `colGroup`. A total from another query: `totalAgg={totals[0].revenue} totalFmt='#,##0'`.
- `colGroup` gives a shared header above columns. No pivot component was found in the component list: pivot in SQL.
- `BigValue`: `data`, `value` (required), `title`, `fmt`, `comparison`, `comparisonTitle`, `comparisonFmt`, `comparisonDelta`, `downIsGood`, `sparkline`, `emptySet` ([ev-bigvalue]).
- `BarChart`: `data` (required), `x`, `y`, `y2`, `y2SeriesType`, `series`, `sort`, `type` (`stacked` by default, `grouped`, `stacked100`), `swapXY`, `xFmt`, `yFmt`, `title`, `subtitle`, `xAxisTitle`, `yAxisTitle`, `legend`, `labels`, `emptySet` ([ev-bar]). **`sort` is true by default**, so set `sort=false` to keep the query order. More than one `y`: `y={['a','b']}`.
- `LineChart` ([ev-line]): the same data props, plus `step`, `markers`, `handleMissing` (`gap`, `connect`, `zero`). `AreaChart` ([ev-area]): `type` is `stacked` or `stacked100`. `ScatterPlot` ([ev-scatter]): `x`, `y`, `series`, `tooltipTitle`, `shape`, `pointSize`. Combined charts: `<Chart>` with `<Bar>`, `<Line>`, `<Area>`, `<Scatter>` ([ev-mixed]).
- **No pie component.** The docs build one with `<ECharts config={{...}}/>` and a series of `type: 'pie'` whose rows are named `name` and `value` ([ev-echarts]).
- `Dropdown`: `name` (required), `data`, `value`, `label`, `multiple`, `defaultValue`, `noDefault`, `selectAllByDefault`, `order`, `where`, `title`; `DropdownOption`: `value`, `valueLabel` ([ev-dropdown]). `ButtonGroup`: `name`, `data`, `value`, `label`, `defaultValue`, `order`, `display`; `ButtonGroupItem`: `value`, `valueLabel`, `default` ([ev-buttongroup]). `TextInput`: `name`, `title`, `placeholder`, and `defaultValue` in the source only ([ev-textinput]). `DateRange`: `name`, `data`, `dates`, `start`, `end`, `title`, `presetRanges`, `defaultValue` (a preset name) ([ev-daterange]). `DateInput`: the same, plus `range`.

### Evidence 40.1.8: build
- `npm run sources` first, then `npm run build` or `build:strict`. The output is always copied to `./build`; `EVIDENCE_BUILD_DIR` changes only the message ([ev-clijs]).
- `build:strict` fails when a SQL query fails or a component renders an error. A component with a valid query without rows fails too, because `emptySet` defaults to `error` ([ev-deploy]). `sources --strict` rethrows errors of a source query; without it the CLI logs them and goes on.
- Source data: `.evidence/template/static/data/<source>/<table>/<table>.parquet` and `<table>.schema.json`, listed in `static/data/manifest.json` under `renderedFiles`. The build moves each parquet file into a subdirectory named after its MD5 and rewrites the manifest ([ev-clijs], [ev-evalsources]).
- Query results of a page: `api/<route_hash>/<additional_hash>/all-queries.json` maps a query name to a hash, and `api/prerendered_queries/<hash>.arrow` is Arrow IPC. They are written below `.svelte-kit/output/prerendered/dependencies` and the browser fetches them from `/api/...` ([ev-cache], [ev-layout]). Inference: after a build they are in `build/api/`. To be tested, with whether the numbers also stand in the HTML.
- Network: DuckDB-WASM is bundled, at build and in the browser, and no remote URL was found in the files read (`app.html`, `+layout.js`, both DuckDB clients). Inference: a DuckDB-WASM extension that is not built in would be downloaded; to be tested by building without network.
- **Telemetry is on by default** and goes to Segment. The opt-out is `"send_anonymous_usage_stats": "no"` in `evidence.settings.json`, read from the current directory. The environment variable `SEND_ANONYMOUS_USAGE_STATS` is read only when no settings object is passed, and `logQueryEvent` always passes one ([ev-telemetry]). `vite build` runs in `.evidence/template`, so whether the file in the project root covers that step is to be tested.
- `npm ci --ignore-scripts`: the template's lockfile marks `hasInstallScript` on `@sveltejs/kit` 2.8.4, `esbuild` 0.25.12 and 0.21.5, `fsevents` 2.3.3, `sqlite3` 5.1.5 and `svelte-preprocess` 5.1.3.
  - DuckDB needs no script: `@duckdb/node-api` 1.4.2-r.1 gets its binary from platform packages (`@duckdb/node-bindings-linux-x64`).
  - esbuild works without its script when optional dependencies are installed ([esbuild]). The kit script only syncs a project with a `svelte.config.js`; the `svelte-preprocess` script only prints a message. `sqlite3` comes with the SQLite connector (inference), which is not needed.
  - Inference: the flag works for a DuckDB-only project. To be tested.
- The connector's DuckDB is 1.4.2, older than the harness's 1.5. DuckDB 1.0 to 1.5 write storage version 64 (v1.0.0) by default, and a newer format needs an explicit `STORAGE_VERSION` ([ev-ddb-storage]). Inference: 1.4.2 reads a file of 1.5 written with the default. To be tested.

### Evidence 40.1.8: seen in a real build
Built on 2026-12-28 with Node 22.24.0 on Linux: the reports of RET-001 and RET-002, with the lock file of the binding.
- `npm ci --ignore-scripts`, `npm run sources` and `npm run build` work without any install script, and the DuckDB 1.4.2 of the connector reads the database file that DuckDB 1.5 wrote.
- **The build needs the network.** The DuckDB-WASM of the build loads its Parquet extension from `extensions.duckdb.org`; without a network it waits and does not end. This answers the inference above.
- The numbers in `all-queries.json` and the Arrow files are those of the pages for the `defaultValue` of each input, so a default is applied when a page is prerendered.
- Components of a project: a Svelte file in `components/` is found by its name on every page when its module script says `export const evidenceInclude = true` (`@evidence-dev/sdk` 4.0.2, [ev-loader] L43 to L71). `QueryLoad`, which `@evidence-dev/core-components` 5.4.2 exports from `dist/atoms/query-load/index.js`, waits for a query, and `fmt(value, format)` of `@evidence-dev/component-utilities/formatting` formats a value with an Excel format code ([ev-formatting] L247).

### Lightdash 3.556.1: content as code
- Latest GitHub release: 3.556.1, 2026-12-27 ([ld-release]). The npm package `@lightdash/cli` was already at 3.563.0 a day later, needs Node 24 or later and has a `postinstall` that runs `track.sh` ([ld-cli]). Rendering needs neither.
- JSON Schemas (draft-07) in `packages/common/src/schemas/json/`. The licence is MIT for everything outside `packages/backend/src/ee` ([ld-license]). All `$ref`s seen are internal (`#/$defs/...`). The Git blob ids below equal those of the vendored files; their sha256 values follow in the next section:

  | File | Bytes | Git blob |
  | --- | --- | --- |
  | `chart-as-code-1.0.json` [ld-chart] | 233,528 | `b341a465430b9f836cd910c36f2e36d6958c50dd` |
  | `dashboard-as-code-1.0.json` [ld-dash] | 70,302 | `b6e64638a84154e8c65c215f8d5a72b1a80d1bae` |
  | `lightdash-dbt-2.0.json` [ld-dbt] | 116,080 | `44acafa69c3ed72ac35adda4310acf19d544933c` |

- Folders: `lightdash/charts/*.yml` (SQL charts too), `lightdash/dashboards/*.yml`, `lightdash/spaces/*.space.yml`. New content needs `lightdash upload --force` ([ld-code]). `lightdash lint` checks files against these schemas ([ld-lint]).
- **Chart**, required: `name`, `tableName`, `slug`, `spaceSlug`, `version` (always `1`), `chartConfig`, `metricQuery`. Optional: `contentType: chart`, `description`, `tableConfig` (`columnOrder`, required inside), `pivotConfig` (`columns` required, `rows`), `dashboardSlug`, `parameters`, `updatedAt`, `downloadedAt`, `access`, `verified`.
  - `metricQuery`, required: `exploreName`, `dimensions`, `metrics`, `filters`, `sorts` (`fieldId`, `descending`), `limit`, `tableCalculations`. Optional: `additionalMetrics`, `customDimensions`, `metricOverrides`, `dimensionOverrides`, `timezone`.
  - `chartConfig.type`: `big_number`, `cartesian`, `custom`, `data_app_viz`, `funnel`, `gauge`, `map`, `pie`, `sankey`, `table`, `treemap`.
  - cartesian `config`: `layout` (`xField`, `yField` as a list, `flipAxes`, `stack`) and `eChartsConfig` (`series`, `xAxis`, `yAxis`). A series needs `type` (`line`, `bar`, `scatter`, `area`) and `encode` with `xRef.field` and `yRef.field` ([ld-saved]).
  - big_number `config`: `selectedField`, `label`, `comparisonField`, `showComparison`. pie `config`: `groupFieldIds`, `metricId`, `isDonut`, `showLegend`.
  - table `config`: `columns`, `showColumnCalculation`, `showRowCalculation`, `showSubtotals`, `metricsAsRows`, `showTableNames`, `hideRowNumbers`. Inference from the names: `showColumnCalculation` is the "Show column totals" option of the docs. Row totals exist only in pivot tables, and the server computes totals with its own queries ([ld-table]).
- **SQL chart** (`contentType: sql_chart`), required: `name`, `description` (may be null), `slug`, `sql`, `limit`, `config`, `chartKind`, `spaceSlug`, `version`. It is in the same schema file and folder.
- **Dashboard**, required: `name`, `slug`, `spaceSlug`, `version` (`1`), `tiles`, `tabs`. Optional: `contentType: dashboard`, `description`, `filters`, `config`, `parameters`, `updatedAt`, `downloadedAt`.
  - Tile, required: `type`, `x` (0 to 35), `y`, `w` (1 to 36), `h`, `properties`; optional `tileSlug`, `tabSlug`, `tabUuid`, `uuid`. Types and required `properties`: `saved_chart` (`chartSlug`), `sql_chart` (`chartSlug`, `chartName`), `markdown` (`title`, `content`), `heading` (`text`), `loom`, `data_app`, `composer_chart`.
  - Tab: `name`, `order` required; `uuid`, `slug`, `hidden`.
  - `filters.dimensions[]`: `target` (`tableName`, `fieldId`) and `operator` required; `values`, `tileTargets`. Items of `metrics` and `tableCalculations` also need `id`. Operators include `equals`, `notEquals`, `include`, `inBetween`, `greaterThanOrEqual`, `inTheCurrent`.
- **dbt YAML:** from dbt 1.10 on, `config.meta`; before that `meta` ([ld-metrics], [ld-dims]). Column: `columns[].config.meta.dimension` (`type`, `label`, `format`, `time_intervals`, `hidden`) and `columns[].config.meta.metrics.<name>`; model: `models[].config.meta.metrics.<name>`. `metrics` is a map, not a list.
  - Metric types: `count`, `count_distinct`, `sum`, `sum_distinct`, `average`, `average_distinct`, `median`, `percentile`, `min`, `max`, `number`, `boolean`, `date`, `string`, `percent_of_previous`, `percent_of_total`, `running_total`.
  - A ratio is `type: number` with `sql: ${total_revenue} / ${order_count}`. Aggregate types cannot reference other metrics.
  - `format` takes a spreadsheet expression (`'[$$]#,##0.00'`); `round` is legacy and ignored next to one.
- **Field id:** `<table>_<name>`, where a `.` in the name becomes `__` (`getItemId`, [ld-item]). The suffix of a time interval (`order_date_month`) is shown in the metrics docs as `${dimension_month}`.
- `metricQuery.filters` has the optional keys `dimensions`, `metrics` and `tableCalculations`. Each is a group object, `{and: [...]}` or `{or: [...]}`, not a list. A rule needs `operator` and `target`; its `id` is generated on upload when absent. The keys of the rule's `target` were not read; the dashboard schema uses other ones.
- Required keys of a metric in the dbt schema: `type` for a column metric; a model metric also needs `sql`. The two summaries of this file were not fully consistent, so check it in the vendored file.

### Lightdash 3.556.1: parameters and metadata schemas
Retrieved 2026-12-28 from https://docs.lightdash.com/guides/using-parameters.md , https://docs.lightdash.com/semantic-layer/dimensions.md and the release tag `3.556.1`.
- Parameters stand in `lightdash.config.yml` under `parameters.<name>` (`label`, `type`: `string`, `number` or `date`, `default`, `options`, `options_from_dimension: {model, dimension}`, `allow_custom_values`), or in a model. One of the last three is needed, or nobody can set a value. SQL reads them as `${lightdash.parameters.<name>}`, always as quoted text, so other types need a cast. A `date` parameter shows a date picker and ignores `options_from_dimension`.
- They work in the SQL of dimensions, additional dimensions and metrics. An additional dimension stands under `columns[].config.meta.additional_dimensions.<name>` (`type`, `sql`, `hidden`).
- The project config schema requires the key `spotlight`.

| Vendored file | sha256 |
| --- | --- |
| `chart-as-code-1.0.json` | `dd2c859b0d3aaff56cdf0598837b3f51bab05c35585153446b77666bf74a44c1` |
| `dashboard-as-code-1.0.json` | `fdd5cc0a2bee66b75c9ac6067c6ee25b5c4e9044f8b873f25e36d2b784d2a068` |
| `lightdash-dbt-2.0.json` | `883e14f6e60108adbcef3ea1556ff929bc88a7b39e4df95e264fff2620dfe45e` |
| `lightdash-project-config-1.0.json` | `b410c96fa8684a3b066d626372bdfd6a612b148e8e99dfd25565bc1b0bb94ced` |

### openpyxl 3.1.5: reproducible files
- `save_workbook` sets `workbook.properties.modified` to the current time on every save (`openpyxl/writer/excel.py` L292), so setting `modified` before `wb.save()` has no effect. `properties.created` defaults to now and can be set (`openpyxl/packaging/core.py` L100-108).
- Zip entry dates: `archive.writestr(name, ...)` takes the current time ([py-zip]); each worksheet goes through a temporary file and `archive.write` (`excel.py` L203), so it carries the time and mode of that file.
- **No supported switch for a fixed time was found.** Way out: after saving, write every member again with `ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))`, `compress_type=ZIP_DEFLATED` and a fixed `external_attr`, and replace `dcterms:modified` in `docProps/core.xml`; or call `ExcelWriter(wb, archive).save()`, which skips L292, with fixed `properties.created` and `modified`, and then normalize the zip dates. Inference: another zlib build may compress differently, so compare the member contents across machines, not only the file hash.
- `docProps/app.xml` holds `Microsoft Excel Compatible / Openpyxl 3.1.5` (`openpyxl/packaging/extended.py` L129): stable for one openpyxl version.

### openpyxl 3.1.5: tables and charts
- `ws.add_table(Table(displayName=..., ref=...))`. "Table headers and column headings must always contain strings", and names are unique in the workbook ([opx-tables]). A header that is not a string only gives a warning and is written as `str(value)` (`openpyxl/worksheet/_writer.py` L273-275), so the cell and the table differ: write header cells as strings. `displayName` cannot contain a space (`worksheet/table.py` L191).
- In write-only mode the headings must be set by hand and match the cells, "otherwise Excel may consider the file invalid and remove the table" ([opx-tables]).
- Totals row: `totalsRowCount`, `TableColumn.totalsRowFunction` (`sum`, `min`, `max`, `average`, `count`, `countNums`, `stdDev`, `var`, `custom`), `totalsRowLabel`. The docs do not cover it. The automatic filter takes the whole `ref` (`table.py` L329); inference: with a totals row, set `autoFilter` without that row.
- Charts: `BarChart`, `LineChart`, `AreaChart`, `PieChart`, `ScatterChart`; default size 15 x 7.5 cm, anchor `E15`. One chart object cannot be on two sheets (`excel.py` L121).
- **Axes:** `delete` defaults to `None` and the element is then left out (`openpyxl/chart/axis.py` L107). Set `chart.x_axis.delete = False` and `chart.y_axis.delete = False`. `Legend.overlay` and `Title.overlay` are left out in the same way; set them to `False`.
- Users report missing axes and an overlaid title in Excel from 3.1.4 on. One of them fixed it by removing ` Compatible / Openpyxl` from `docProps/app.xml`; the maintainer calls it a bug in Excel ([opx-thread]). To be checked in real Excel, which CI does not have.

### Contradictions with the repository (not changed here)
- D-035 and SPEC 40 expect Evidence to be "built when Node is present". That holds only for the legacy npm version, which has had no release since 2026-02-06 and whose newest documented Node version ends on 2027-04-30. The current product cannot read a DuckDB file.

[ev-core]: https://evidence.dev/blog/evidence-core
[ev-migrate]: https://docs.evidence.dev/migration-guide.md
[ev-repo]: https://api.github.com/repos/evidence-dev/evidence
[ev-readme]: https://raw.githubusercontent.com/evidence-dev/evidence/main/README.md
[ev-llms]: https://docs.evidence.dev/llms.txt
[ev-motherduck]: https://docs.evidence.dev/direct-connectors/motherduck.md
[ev-selfhost]: https://docs.evidence.dev/self-host/index.md
[ev-cli]: https://docs.evidence.dev/cli.md
[ev-npm]: https://registry.npmjs.org/@evidence-dev/evidence/latest
[ev-releases]: https://api.github.com/repos/evidence-dev/evidence/releases?per_page=15
[ev-template]: https://github.com/evidence-dev/template/tree/4b13d42e157bf0a5218ba8927912abe3f8f1c248
[ev-sysreq]: https://legacy-docs.evidence.dev/guides/system-requirements
[ev-duckdb]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/datasources/duckdb/index.cjs
[ev-srcconfig]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/sdk/src/plugins/datasources/loadSourceConfig.js
[ev-evalsources]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/sdk/src/plugins/datasources/evalSources.js
[ev-parquet]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/universal-sql/src/build-parquet.js
[ev-cache]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/universal-sql/src/cache-duckdb.js
[ev-layout]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/sites/example-project/src/pages/+layout.js
[ev-clijs]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/evidence/cli.js
[ev-telemetry]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/telemetry/index.cjs
[ev-builtin]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/component-utilities/src/builtInFormats.js
[ev-sources]: https://legacy-docs.evidence.dev/core-concepts/data-sources
[ev-syntax]: https://legacy-docs.evidence.dev/core-concepts/syntax
[ev-queries]: https://legacy-docs.evidence.dev/core-concepts/queries
[ev-fmt]: https://legacy-docs.evidence.dev/core-concepts/formatting
[ev-datatable]: https://legacy-docs.evidence.dev/components/data/data-table
[ev-bigvalue]: https://legacy-docs.evidence.dev/components/data/big-value
[ev-bar]: https://legacy-docs.evidence.dev/components/charts/bar-chart
[ev-line]: https://legacy-docs.evidence.dev/components/charts/line-chart
[ev-area]: https://legacy-docs.evidence.dev/components/charts/area-chart
[ev-scatter]: https://legacy-docs.evidence.dev/components/charts/scatter-plot
[ev-mixed]: https://legacy-docs.evidence.dev/components/charts/mixed-type-charts
[ev-echarts]: https://legacy-docs.evidence.dev/components/charts/custom-echarts
[ev-dropdown]: https://legacy-docs.evidence.dev/components/inputs/dropdown
[ev-buttongroup]: https://legacy-docs.evidence.dev/components/inputs/button-group
[ev-textinput]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/ui/core-components/src/lib/atoms/inputs/text/TextInput.svelte
[ev-daterange]: https://legacy-docs.evidence.dev/components/inputs/date-range
[ev-deploy]: https://legacy-docs.evidence.dev/deployment/overview
[ev-loader]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/sdk/src/plugins/components/loaders/file-loader.js
[ev-formatting]: https://raw.githubusercontent.com/evidence-dev/evidence/%40evidence-dev/evidence%4040.1.8/packages/lib/component-utilities/src/formatting.js
[ev-ddb-storage]: https://duckdb.org/docs/1.5/internals/storage
[node-schedule]: https://raw.githubusercontent.com/nodejs/Release/main/schedule.json
[esbuild]: https://esbuild.github.io/getting-started/
[ld-release]: https://api.github.com/repos/lightdash/lightdash/releases/latest
[ld-cli]: https://registry.npmjs.org/@lightdash/cli/latest
[ld-license]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/LICENSE
[ld-chart]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/packages/common/src/schemas/json/chart-as-code-1.0.json
[ld-dash]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/packages/common/src/schemas/json/dashboard-as-code-1.0.json
[ld-dbt]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/packages/common/src/schemas/json/lightdash-dbt-2.0.json
[ld-code]: https://docs.lightdash.com/workflow/content-as-code.md
[ld-lint]: https://docs.lightdash.com/workflow/cli/lint.md
[ld-saved]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/packages/common/src/types/savedCharts.ts
[ld-table]: https://docs.lightdash.com/visualizations/table.md
[ld-metrics]: https://docs.lightdash.com/references/metrics
[ld-dims]: https://docs.lightdash.com/references/dimensions
[ld-item]: https://raw.githubusercontent.com/lightdash/lightdash/3.556.1/packages/common/src/utils/item.ts
[py-zip]: https://docs.python.org/3.12/library/zipfile.html
[opx-tables]: https://openpyxl.readthedocs.io/en/stable/worksheet_tables.html
[opx-thread]: https://groups.google.com/g/openpyxl-users/c/khC6BTqaH3Y

## Agent runtime: headless agents, MCP and skills (agent-runtime, Q-009, Q-034)

All bullets retrieved 2026-12-28. **Nothing was run for these notes**: no agent CLI was started and the Python snippet was not executed. Long pages were read in parts through a summarizing fetch, so they are cited without line numbers; the MCP SDK was read from the installed package. "Inference" marks a conclusion no source states; "to be tested" marks a point to measure before relying on it.

The Claude Code docs are not versioned and describe the newest release, 2.1.358 of 2026-12-24 ([ar-changelog]). Installed here: 2.1.311. Minimum versions are given where the docs name them.

### Claude Code: `claude -p` flags
- **Prompt on stdin:** `echo "question" | claude -p` is documented; with neither an argument nor stdin the run fails with `Input must be provided either through stdin or as a prompt argument when using --print` ([ar-errors]). With both, stdin is extra input to the prompt. Piped stdin is capped at 10 MB ([ar-headless]).
- `--output-format text|json|stream-json` ([ar-cli]).
  - `json` prints one result object. It has no list of the tool calls (inference from the result type below; only `permission_denials` names tools).
  - `stream-json` prints one JSON object per line: `system/init` (model, tools, `mcp_servers`, plugins), `assistant` messages with `tool_use` blocks, `user` messages with `tool_result` blocks, then `result`. Find `result` by `type`, because messages can follow it ([ar-headless], [ar-loop]).
  - Every documented `stream-json` output example passes `--verbose`. A sentence that `stream-json` alone requires it was not found; pass both.
- **Result fields** ([ar-ts]): `type: "result"`, `subtype`, `is_error`, `session_id`, `uuid`, `num_turns`, `duration_ms`, `duration_api_ms`, `total_cost_usd`, `usage`, `modelUsage` (camel case), `permission_denials[]` (`tool_name`, `tool_use_id`, `tool_input`), `stop_reason`, optional `terminal_reason`, `structured_output`, `api_error_status`.
  - `result` (text) exists only with `subtype: "success"`. Other subtypes carry `errors: string[]`: `error_max_turns`, `error_max_budget_usd`, `error_during_execution`, `error_max_structured_output_retries`.
  - **`subtype: "success"` with `is_error: true` is a failure** (sign-in, rate limit): check `is_error` first ([ar-headless]).
  - `usage` covers the main loop only; `modelUsage` covers subagents too. Cost is a client-side estimate ([ar-loop]).
  - `earlier_results` needs 2.1.353, so 2.1.311 does not have it.
- **Exit codes:** 0 on success, non-zero when the run fails, 143 after SIGTERM ([ar-headless]). An error result also exits non-zero ([ar-loop]). No table of codes was found. Inference: a denied tool call does not fail the run, so read `permission_denials`.
- `--max-turns N` (print mode only, no default limit) and `--max-budget-usd X` (print mode only; spend can pass the cap by one response) ([ar-cli], [ar-loop]).
- `--permission-mode default|acceptEdits|plan|auto|dontAsk|bypassPermissions`; `manual` is an alias of `default`. Without the flag or a setting, `-p` starts in `default` (2.1.302 or later) ([ar-cli], [ar-headless]).
- `--permission-prompts host|none` (2.1.259 or later): `none` denies everything that would prompt, tells Claude that nobody can approve, and removes `AskUserQuestion` ([ar-headless]).
- `--mcp-config <file or JSON> ...`, space-separated. With `-p` the first turn waits for these servers up to `MCP_TIMEOUT` (default 30 s). An invalid entry is skipped and the run goes on: check `mcp_servers` and `mcp_server_errors` in `system/init` ([ar-headless]).
- `--strict-mcp-config`: only servers of `--mcp-config`; `.mcp.json`, `~/.claude.json` and plugins are skipped. A built-in `claude-artifacts` server can still load ([ar-cli]).
- `--setting-sources user,project,local`: comma-separated list of the settings files to load. Without `project`, `.mcp.json` is not read either ([ar-cli], [ar-perm]).
- `--settings <file or JSON>`: above the user, project and local files, below managed settings ([ar-settings]).
- `--resume <session id>`, `--continue`, `--fork-session`, `--session-id <uuid>`, `--no-session-persistence` (print mode only), `--append-system-prompt`, `--append-system-prompt-file`, `--model <alias or full name>`, `--add-dir <dir> ...` ([ar-cli]).
- `--bare` **skips** hooks, skills, commands, subagents, MCP servers, auto memory and CLAUDE.md. Settings files and permission rules are still read, hooks passed with `--settings` do not run either, and it needs an API key instead of a subscription login. The docs say it "will become the default for `-p` in a future release" ([ar-headless]). SPEC 16.6 forbids it for the runner. No flag to opt out of that future default was found.
- `--restricted` and `--safe-mode` also drop project customizations ([ar-cli]).
- A program that captures stdout should know: background work can keep a finished run open for up to 10 minutes, longer for a background command (`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS`) ([ar-headless]).

### Claude Code: permissions without a person
- **A call that needs approval is denied** in `-p` when nothing approves it: Claude reads the denial and the run goes on. Approval comes from an allow rule, a hook or `--permission-prompt-tool` ([ar-headless], [ar-hooks]).
- **Official ways without `--dangerously-skip-permissions`:**
  - `--permission-mode acceptEdits` plus `--allowedTools` for commands. It approves file edits and `mkdir`, `touch`, `rm`, `rmdir`, `mv`, `cp`, `sed` inside the working directories ([ar-modes]).
  - `--permission-mode dontAsk` plus `--allowedTools`: every call that would prompt is denied. Reads in the working directories and the read-only command set (`ls`, `cat`, `grep`, `find`, read-only `git`, ...) still run. Edits can then be scoped with a rule such as `Edit(/migrations/**)` ([ar-modes], [ar-perm]).
- **Rule syntax** ([ar-perm]):
  - `Bash(uv run harness *)` and `Bash(uv run harness:*)` are the same rule. `:*` works only at the end. The space before `*` matters. With a trailing ` *` the bare command matches too.
  - A compound command (`&&`, `||`, `;`, `|`, `&`, newline) needs every part allowed. An allow rule for a command does not allow its `> file` target.
  - Only `timeout`, `time`, `nice`, `nohup`, `stdbuf`, `command`, `builtin` and `noglob` are stripped before matching. `uv run` is not named, so the rule must contain it. An environment prefix is skipped only for known-safe variables.
  - `Edit(path)` covers Write and NotebookEdit too; `Write(path)` matches nothing. In CLI flags `/path` starts at the primary working directory and `//path` is absolute.
  - MCP: `mcp__harness__get_contract` for one tool; `mcp__harness__*` or `mcp__harness` for a server. An allow rule `mcp__*` is ignored; as a deny rule it covers all servers.
  - `--allowedTools` and `--disallowedTools` take one comma-separated string (`"Bash,Read,Edit"`) or several quoted rules (`"Bash(npm test)" "Read"`); both forms are in the docs. A bare name in `--disallowedTools` removes the tool.
- Order: hooks, deny, ask, permission mode, allow. A deny at any level wins over `--allowedTools`. A PreToolUse hook's deny holds even in `bypassPermissions` ([ar-sdkperm]).
- **Protected paths:** writes to `.claude/`, `.git/`, `.vscode/`, `.mcp.json`, `.pre-commit-config.yaml` and others are never approved by `acceptEdits` or by an allow rule in a settings file; `dontAsk` denies them ([ar-modes]). Inference: with nobody to answer, `acceptEdits` denies them too.

### Claude Code: what a repository loads in `-p`
- **Hooks and project skills load by default**, "even in a folder you've never trusted", without a trust dialog ([ar-headless]). In a folder that was never trusted ([ar-perm]):

| Supplied by the repository | In `-p` |
| --- | --- |
| hooks, `env`, a skill's `allowed-tools` | used |
| servers in `.mcp.json` | connected without asking, approved or not |
| `permissions.allow` and `additionalDirectories` in `.claude/settings.json` | **not used**; warning on stderr |
| `deny` and `ask` rules | used |

- So `enableAllProjectMcpServers` and `enabledMcpjsonServers` are not needed in `-p`; they answer the interactive prompt. Committed to `.claude/settings.json` they are ignored until the folder is trusted. `disabledMcpjsonServers` rejects a server in every session type ([ar-mcp], [ar-setref]).
- Connecting is not permission: the server's tools still need an allow rule (inference from the rules above).
- Allow rules for the runner belong in `--allowedTools`, because a fresh clone is not trusted. Trust of a repository covers its worktrees ([ar-perm]).
- `AGENTS.md` is read directly since 2.1.277, but only without a `CLAUDE.md`; the import `@AGENTS.md` stays valid ([ar-memory]).

### `.mcp.json` (project scope)
- Shape: `{"mcpServers": {"<name>": {"command": "...", "args": ["..."], "env": {"K": "V"}, "timeout": 60000}}}`. No formal schema was found. **An entry without `type` is a stdio server**; a `url` without `type` is an error ([ar-mcp]).
- `timeout`: milliseconds per tool call, at least 1000, overrides `MCP_TOOL_TIMEOUT` (default about 28 hours). An idle stdio call fails after 30 minutes. Startup has its own limit, `MCP_TIMEOUT`, 30 s ([ar-mcp], [ar-env]).
- Expansion: `${VAR}` and `${VAR:-default}` in `command`, `args`, `env`, `url`, `headers`. An unset variable without a default stays as literal text with a warning; an empty variable counts as set ([ar-mcp]).
- **`CLAUDE_PROJECT_DIR` is set in the server's environment**, not in Claude Code's own. Inside `.mcp.json` it therefore needs a default: `${CLAUDE_PROJECT_DIR:-.}` ([ar-mcp]).
- **Working directory:** no `cwd` field and no general rule is documented; the MCP page says to read `CLAUDE_PROJECT_DIR` instead. The desktop page says that the variable "points at the folder it starts in" ([ar-desktop]).
- Output: warning above 10,000 tokens, limit 25,000 tokens (`MAX_MCP_OUTPUT_TOKENS`); a text result over 50,000 characters is saved to a file ([ar-mcp]). MCP tools are deferred behind tool search by default; `"alwaysLoad": true` on the server loads them upfront ([ar-mcp]).

### Skills in Claude Code
- **Symlinks:** "a `<skill-name>` entry in the enterprise, personal, or project location can be a symlink to a directory elsewhere on disk" ([ar-skills]). So `.claude/skills/<name>` may link to `agent/skills/<name>`. A symlink of `.claude/skills` itself is not documented.
- Another folder: `--add-dir <dir>` loads `<dir>/.claude/skills/` (that sub-path is fixed), and `--plugin-dir <dir>` loads `<dir>/skills/`. No setting for a free path was found. `.agents/skills` is not in the documented locations ([ar-skills]).
- Frontmatter: all fields are optional, `description` recommended. Fields: `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`, `hooks`, `paths`, `shell`, `metadata`, `license`, `compatibility`. Unknown fields are ignored without an error.
- `name` defaults to the folder name and becomes the `/command`. The folder name `synced` is reserved. `description` plus `when_to_use` is cut at 1,536 characters in the listing. Keep `SKILL.md` under 500 lines.
- `allowed-tools` of a project skill applies in `-p` even in an untrusted folder: treat it as a permission grant in review.
- In a worktree that has its own `.claude/skills`, only that copy loads ([ar-worktrees]).
- In `-p`, a prompt that starts with `/skill-name` runs that skill ([ar-headless]).

### Agent Skills open standard ([ar-agentskills], unversioned)
| Field | Required | Limits |
| --- | --- | --- |
| `name` | yes | 1-64 characters; lowercase letters, digits, hyphens; no hyphen at the start or end, no `--`; **must equal the folder name** |
| `description` | yes | 1-1024 characters; what the skill does and when to use it |
| `license` | no | name or bundled file |
| `compatibility` | no | 1-500 characters |
| `metadata` | no | map of string to string |
| `allowed-tools` | no | space-separated string; experimental |

- `SKILL.md`: YAML frontmatter, then Markdown. Under 500 lines, body under 5,000 tokens recommended. Optional folders `scripts/`, `references/`, `assets/`; references one level deep, with relative paths. Validator: `skills-ref validate <dir>`.
- Stricter than Claude Code: a skill that follows the standard is valid in both.

### Settings in worktrees and clones (Q-034)
| | Linked worktree (terminal) | Separate clone |
| --- | --- | --- |
| `.claude/settings.json` and its hooks | the worktree's own file (read from the session's primary working directory) | the clone's own file |
| `.claude/settings.local.json` | **the main checkout's file** (since 2.1.211; exceptions: Windows, files not owned by the user) | the clone's own file, absent after `git clone` (inference: a clone is its own main checkout) |
| `CLAUDE_PROJECT_DIR` | the worktree | the clone |
| Skills | the worktree's `.claude/skills` | the clone's |

- Sources: [ar-settings], [ar-worktrees], [ar-hooks]. A local file left in the starting directory by a version before 2.1.211 is still read next to the root file; for a key set in both, the root file wins ([ar-settings]). Worktree sessions of the desktop app read settings, hooks, skills and `.mcp.json` from the main checkout ([ar-worktrees]).
- **`env` of a settings file overwrites the same variable exported in the shell** ([ar-setref]). Between files: `--settings`, then local, project, user.
- Inference, to be tested: `HARNESS_MODE=runtime claude -p` in a worktree does not hold when the main checkout's local file sets `HARNESS_MODE=build`. Two documented ways around it: `--settings '{"env":{"HARNESS_MODE":"runtime"}}'` (wins over the local file), or `--setting-sources user,project` (does not load the local file). A separate clone avoids the question.

### MCP Python SDK 2.3.0
Source paths are under `.venv/lib/python3.12/site-packages/`. The docs site ([ar-py]) follows the newest release; PyPI has 2.4.1 (2026-12-23), the lock has 2.3.0 (2026-10-02).
- Register with `@server.tool(...)` (the parentheses are required) or `server.add_tool(fn, name=, title=, description=, annotations=, meta=, structured_output=)` (`mcp/server/mcpserver/server.py`). The description defaults to the docstring. A second tool with the same name is ignored with a warning. A parameter name may not start with `_`.
- `ToolAnnotations` attributes are snake case: `title`, `read_only_hint` (default false), `destructive_hint` (default true), `idempotent_hint` (default false), `open_world_hint` (default true). On the wire they are camel case, and the camel case alias is accepted as input (`mcp_types/_types.py`). They are hints, not security.
- **Errors** (`mcpserver/tools/base.py`, `mcpserver/exceptions.py`):

| Raised in a tool | The client gets |
| --- | --- |
| `ToolError("text")` | a result with `is_error=True` and the text `Error executing tool <name>: text` |
| any other exception | `is_error=True` and only `Error executing tool <name>`; the traceback goes to the server log |
| `MCPError(code=, message=, data=)` | a protocol error: `call_tool` raises `MCPError`, the model sees nothing |
| arguments that fail the schema | `is_error=True` with the pydantic text, which can repeat the caller's values |
| unknown tool | `is_error=True`, `Unknown tool: <name>` |

- `from mcp.server.mcpserver.exceptions import ToolError`; the class is not re-exported by `mcp`, `mcp.server` or `mcp.server.mcpserver`. An error result has `structured_content=None`; a tool may return its own `CallToolResult(content=[...], structured_content={...}, is_error=True)`, whose structured part is then not validated (`utilities/func_metadata.py`).
- **Structured output:** `-> dict[str, Any]` (also a pydantic model or a TypedDict) gives `structured_content` equal to the dict, plus the same JSON as text. Lists and scalars are wrapped as `{"result": ...}`. A bare `-> dict` gives no structured output. The docs say `structured_output=True` accepts a bare `dict`; in the 2.3.0 source that raises `InvalidSignature` (read, not run), so annotate `dict[str, Any]`.
- Inference from the source: unknown argument names are dropped silently, because the argument model does not set `extra="forbid"`.
- **Sync tools run in a worker thread** (`anyio.to_thread.run_sync`). Inference: two calls can run at once, so a tool must not share a DuckDB connection without a lock.
- **stdio:** `server.run()` (default transport `"stdio"`), or `await server.run_stdio_async()`. While it serves, file descriptor 1 points at stderr and descriptor 0 at the null device, so a stray `print` does not break the protocol (`mcp/server/stdio.py`). `MCPServer(...)` calls `logging.basicConfig` at `INFO`, to stderr; set `log_level=`.
- **Middleware:** `async def mw(ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult`, passed as `MCPServer(name, middleware=[mw])`. It wraps every message, before validation: `ctx.method == "tools/call"`, `ctx.params["name"]`, `ctx.params.get("arguments")`. **Provisional**: "the signature may change in a 2.x minor release" (`mcp/server/context.py`, `server.py`). A wrapper around the registered functions avoids that risk.
- **In-memory client:** `mcp.Client(server)`, for tests; no process, port or JSON-RPC framing in the default mode. The same class takes `StdioServerParameters(command=, args=, env=, cwd=)` and then starts the process; only `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM` and `USER` are inherited, everything else goes in `env`.

```python
# Written from the 2.3.0 source; not executed.
import asyncio
from typing import Any

from mcp import Client
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

server = MCPServer("harness", log_level="WARNING")


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_state(migration_id: str) -> dict[str, Any]:
    """State of one migration."""
    if migration_id != "RET-001":
        raise ToolError(f"unknown migration {migration_id}")
    return {"id": migration_id, "state": "specified"}


async def check() -> None:
    async with Client(server) as client:
        listed = await client.list_tools()
        assert listed.tools[0].annotations.read_only_hint is True
        ok = await client.call_tool("get_state", {"migration_id": "RET-001"})
        assert not ok.is_error
        assert ok.structured_content == {"id": "RET-001", "state": "specified"}
        bad = await client.call_tool("get_state", {"migration_id": "X"})
        assert bad.is_error
        assert bad.content[0].text == "Error executing tool get_state: unknown migration X"


asyncio.run(check())
```

### Other agent CLIs (documentation examples only)
| | OpenAI Codex CLI | Gemini CLI | GitHub Copilot CLI |
| --- | --- | --- | --- |
| Command | `codex exec "<prompt>"` | `gemini -p "<prompt>"` | `copilot -p "<prompt>"` |
| Prompt on stdin | `codex exec -` | piped stdin is read as context; headless without a TTY | `... \| copilot` without `-p`; with `-p`, stdin is ignored |
| Machine output | `--json` (JSON Lines) | `--output-format json` (`response`, `stats`, `error`) | `--output-format=json` (JSON Lines), `-s` for the answer only |
| Permissions | read-only sandbox by default; `--sandbox workspace-write` | not checked | `--allow-tool='shell(git:*)'`, `--deny-tool` |
| Project MCP file | `.codex/config.toml`, `[mcp_servers.<name>]`, trusted projects only | `.gemini/settings.json`, `mcpServers` | `.mcp.json` or `.github/mcp.json`; skipped with `-p` in an untrusted folder unless `GITHUB_COPILOT_PROMPT_MODE_WORKSPACE_MCP=true` |
| Project skills | `.agents/skills`, symlinked folders followed | `.gemini/skills` or `.agents/skills` | `.github/skills`, `.claude/skills` or `.agents/skills` |
| `AGENTS.md` | read by default | only when named in `context.fileName` | read by default |

- Sources: Codex [ar-codex-exec], [ar-codex-mcp], [ar-codex-skills], [ar-codex-agents]; Gemini [ar-gem-headless], [ar-gem-auto], [ar-gem-mcp], [ar-gem-skills], [ar-gem-md]; Copilot [ar-cop-prog], [ar-cop-run], [ar-cop-mcp], [ar-cop-skills], [ar-cop-instr].
- Codex refuses to run outside a Git repository without `--skip-git-repo-check`; `--full-auto` is no longer supported.
- Gemini CLI exit codes: 0, 1 (error), 42 (bad input), 53 (turn limit). For the unpaid tier and Google One users, "Gemini CLI was replaced by Antigravity CLI on June 18th, 2026" ([ar-gem-auto]).

### Contradictions with the repository (not changed here)
- `harness.yaml` has `claude -p --output-format json`. stdin is right, but the command has no permission mode and no allow rules, so edits and `uv run harness ...` are denied; it has no turn or budget limit; and `json` does not carry the tool calls, which `stream-json --verbose` does.
- SPEC 16.4 and D-043 call `.claude/settings.local.json` "per worktree". In a linked worktree started from a terminal, Claude Code reads the main checkout's file (Q-034).

[ar-changelog]: https://code.claude.com/docs/en/changelog
[ar-headless]: https://code.claude.com/docs/en/headless
[ar-cli]: https://code.claude.com/docs/en/cli-reference
[ar-errors]: https://code.claude.com/docs/en/errors
[ar-ts]: https://code.claude.com/docs/en/agent-sdk/typescript
[ar-loop]: https://code.claude.com/docs/en/agent-sdk/agent-loop
[ar-sdkperm]: https://code.claude.com/docs/en/agent-sdk/permissions
[ar-perm]: https://code.claude.com/docs/en/permissions
[ar-modes]: https://code.claude.com/docs/en/permission-modes
[ar-settings]: https://code.claude.com/docs/en/settings
[ar-setref]: https://code.claude.com/docs/en/settings-reference
[ar-env]: https://code.claude.com/docs/en/env-vars
[ar-hooks]: https://code.claude.com/docs/en/hooks
[ar-mcp]: https://code.claude.com/docs/en/mcp
[ar-desktop]: https://code.claude.com/docs/en/desktop
[ar-skills]: https://code.claude.com/docs/en/skills
[ar-worktrees]: https://code.claude.com/docs/en/worktrees
[ar-memory]: https://code.claude.com/docs/en/memory
[ar-agentskills]: https://agentskills.io/specification
[ar-py]: https://py.sdk.modelcontextprotocol.io/
[ar-codex-exec]: https://learn.chatgpt.com/docs/non-interactive-mode.md
[ar-codex-mcp]: https://learn.chatgpt.com/docs/extend/mcp?surface=cli
[ar-codex-skills]: https://learn.chatgpt.com/docs/build-skills
[ar-codex-agents]: https://learn.chatgpt.com/docs/agent-configuration/agents-md
[ar-gem-headless]: https://geminicli.com/docs/cli/headless.md
[ar-gem-auto]: https://geminicli.com/docs/cli/tutorials/automation/
[ar-gem-mcp]: https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/mcp-server.md
[ar-gem-skills]: https://geminicli.com/docs/cli/skills.md
[ar-gem-md]: https://geminicli.com/docs/cli/gemini-md/
[ar-cop-prog]: https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference
[ar-cop-run]: https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/run-cli-programmatically
[ar-cop-mcp]: https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers
[ar-cop-skills]: https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills
[ar-cop-instr]: https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions
