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
