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
| `dlt` | dlt 1.33.0 | `dlt` | Apache-2.0 | Own extras include `duckdb` and `sql_database` |
| `dbt` | dbt-core 1.12.8, dbt-duckdb 1.12.0 | `dbt` (`dbt.cli.main`, `dbt.adapters.duckdb`) | Apache-2.0 | dbt-core now depends on metricflow |
| `metricflow` | metricflow 0.214.0, dbt-metricflow 0.16.0 | `metricflow`, `dbt_metricflow` | Apache-2.0 | dbt-metricflow pins `metricflow==0.214.0` and `dbt-core>=1.11,<1.13` |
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

The tag is the pin, not `main` (D-001). After the release, commit https://github.com/bitol-io/open-data-contract-standard/commit/448f7b9 (PR #360, 2026-10-29) changed `oneOf` to `anyOf` in `DataQualityOperators` in the same ODCS file on `main`. It is the only commit to that file since the tag. With the pinned file, a `library` or `sql` quality rule must have exactly one operator (`mustBe`, `mustBeGreaterThan`, ...); on `main` it may combine several.

### Confirmed ODCS 3.2.0 facts
Read in the pinned schema and in the docs at tag `v3.2.0`, 2026-12-17.
- `synonyms` (schema objects and properties): array of objects, plain strings are invalid. `synonym` is required; optional `id`, `description`, `locale`, `source`, `status`, `customProperties`; no other keys. `locale` is documented as a BCP 47 tag (`en-US`, `fr-FR`), but the schema only checks that it is a string. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/schema.md
- Servers: every server needs `server` and `type`; `type` is a closed enum that includes `custom` and has no `fabric`. `type: custom` adds only optional fields (`host`, `port`, `database`, `schema`, `catalog`, `warehouse`, `endpointUrl`, ...). Unknown keys are rejected, so other details go in `customProperties`, which is allowed on every server. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/infrastructure-servers.md
- `physicalType` on schema objects: free string. `table`, `view`, `topic` and `file` are examples, not an enum, so `query` is valid (Q-003). https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/schema.md
- `library` quality: `metric` is required, one of `nullValues`, `missingValues`, `invalidValues`, `duplicateValues`, `rowCount`. The docs define `arguments.properties` (array of property names) for schema-level `duplicateValues`, and `arguments.validValues` or `arguments.pattern` for `invalidValues`. The schema types `arguments` only as an object, so it does not catch wrong argument names. https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/data-quality.md
- `slaProperties[]`: `property` and `value` are required. `unit` is a free string, so `h` and `d` both validate. The docs name only `d`, `day`, `days`, `y`, `yr`, `years` "etc." and "Units use the ISO standard"; `latency` with `unit: d` is the official example, and `h` is not listed. A unit list is only proposed (RFC-0070, https://github.com/bitol-io/tsc/issues/153). https://github.com/bitol-io/open-data-contract-standard/blob/v3.2.0/docs/service-level-agreement.md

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
- Exit codes: `0` lets the call proceed (unless JSON output denies it), and Claude does not see stderr. `2` blocks a PreToolUse call and gives stderr to Claude; on PostToolUse it only shows stderr to Claude, because the tool already ran. Any other code is a non-blocking error: the call proceeds. https://code.claude.com/docs/en/hooks
- Timeout: 600 seconds by default for command hooks, set with `timeout` (seconds). A timed-out PreToolUse hook does **not** block the call. `"onFailure": "block"` (v2.1.295 or later) makes a timeout, a failed start, or an exit code other than 0 or 2 block it. Same page.
- `CLAUDE_PROJECT_DIR` can be read by hook scripts. It is the directory the session started in (the worktree with `--worktree`). Same page.
- `env` in settings files reaches every subprocess Claude Code starts, and hooks inherit that environment. Exceptions are `OTEL_*` exporter variables, credentials when `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, and a list of names that project and local settings cannot set. A settings value normally overrides the shell. Project and local values apply after the workspace is trusted (at startup with `-p`), and a saved change is reapplied to a running local session. https://code.claude.com/docs/en/settings-reference#env and https://code.claude.com/docs/en/hooks
- `.claude/settings.local.json` in a git worktree: Claude Code uses the file at the **main checkout's root**, not one per worktree (the root location applies since v2.1.211; exceptions include Windows). https://code.claude.com/docs/en/settings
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
