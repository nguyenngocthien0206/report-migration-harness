# Transforms

A transform turns landing tables into staging, intermediate and mart relations. You write a neutral spec and one canonical SELECT. A binding builds it, and two bindings must give the same rows.

## From landing to a mart

1. Write the output contract: `in.*` for staging and intermediate, `mart.*` for a mart.
2. Write `transforms/<layer>/<domain>/<name>.transform.yaml` and the SQL file it names.
3. `harness sql check <file>` checks the SQL against the spec and the function catalog.
4. `harness plan <transform>` shows which binding each platform would use, and what is not supported. It plans that one transform: plan the transforms it reads on their own.
5. `harness transform build <transform>` builds it, and the transforms it reads, into `.local/target.duckdb`. Every result is checked against its contract.

With the demo (RET-001):

```
uv run harness demo setup --no-docker
uv run harness ingest run ing.salesdb.sales_order
uv run harness plan tr.mart.retail.monthly_net_revenue --platform duckdb
uv run harness transform build tr.mart.retail.monthly_net_revenue
uv run harness transform build tr.mart.retail.monthly_net_revenue --binding dbt
```

The first build writes `dev_staging.stg_salesdb__sales_order` and `dev_marts.mart_monthly_net_revenue`. The `dbt` build writes the same relations to `sbx_dbt_staging` and `sbx_dbt_marts`.

## Relations and sandboxes

| What | Where |
| --- | --- |
| Output | `<prefix><schema>.<output.name>`. The schema is the one of the output contract's DuckDB server, else the layer name |
| Prefix | The first transform binding of `harness.yaml` uses the prefix of the environment (`dev_`). Any other binding uses its sandbox, `sbx_<binding>_`, so both can be built and compared |
| Input: a reference table | Loaded from its CSV into the schemas of the same binding, such as `dev_ref.recharge_channel_map`. See [Reference data](reference-data.md) |
| Input: a landing contract | The landing table of the environment, such as `dev_landing_salesdb.sales_order`, for every binding |
| Input: a transform, or a contract that a transform builds | That transform's output, in the schemas of the same binding |

`harness transform build` only writes to `dev`, on the local DuckDB file. Other environments go through gates.

## Bindings

| Binding | Renders | Runs |
| --- | --- | --- |
| `plain_sql` | Numbered scripts in `build/transform/plain_sql/duckdb/`: `create or replace view` or `table ... as`, an incremental script, and `manifest.json` | One transaction per transform |
| `dbt` | A dbt project in `build/transform/dbt/duckdb/`: one model per transform with an enforced contract, `not_null` tests on required columns, a grain test, sources for landing tables | `dbt build` in a process of its own (`uv sync --extra dbt`) |

Both bindings get the same compiled job and decide nothing on their own. Relations, column types, parameters and the business timezone are settled before rendering.

dbt runs without anything of yours. `HOME` points to an empty folder, so `~/.dbt` is never read or written. The repository's `.env` is not loaded (`PYTHON_DOTENV_DISABLED=1`). Usage statistics are off, and target and logs stay in the build folder.

Rendering for Databricks, Fabric, Snowflake, BigQuery and ClickHouse is part of [`platform-rendering`](../problems/platform-rendering.md). Until then `harness plan` names the binding for those platforms and warns that it cannot be rendered yet.

## Checks of every build

| Before building | After building |
| --- | --- |
| The SQL passes `harness sql check` | Column names and order equal the contract |
| The SELECT gives exactly the contract's columns | Types equal the contract's types (see below) |
| Each column comes out as a type the typemap accepts for its logical type, such as `DECIMAL` or `DOUBLE` for `number`. A VARCHAR where the contract says integer stops the build: cast it in the SQL | Required columns hold no null |
| For a pattern that keeps rows: keys are unique, required columns hold no null | The grain has no duplicates |
| | What the pattern promises: periods, versions that do not overlap, weights, no missing day |

A column's type is the typemap's `render` type of its logical type. For a number, precision and scale come from the property's `physicalType` (for example `decimal(18,2)`), else the typemap default (`DECIMAL(38,6)` on DuckDB). Both bindings cast every column to that type, so their results compare.

Transforms are built level by level: a level holds the transforms that read only earlier levels, and each binding builds one level in one run. A failed check stops the build with exit 1. Later levels are not built.

## Incremental transforms

`materialization: incremental` needs an `incremental` block with `unique_key` and a cursor (TRF-005). The cursor is an output column of type date or timestamp (Q-041): each incremental run computes the whole query and keeps the rows from the highest cursor in the relation, minus `lookback`, so no row is built from part of its input. The first run and `--full-refresh` build everything.

| Strategy | What a run does | `plain_sql` | `dbt` |
| --- | --- | --- | --- |
| `merge` | Rows of the window replace the rows with the same key; new keys are added. `unique_key` must equal the grain | `MERGE INTO` | `merge` |
| `append` | Rows after the highest cursor, or from the start of the lookback when there is one, are added when their key is not there yet. A row that is there never changes (Q-042) | `INSERT` | `append`, with the key filter in the model |
| `insert_overwrite` | `unique_key` names coarser partition columns, such as a month. Every row whose partition values are among the rows of the window is deleted, then the window is inserted | `DELETE` and `INSERT` | `delete+insert` (Q-040) |

`unique_key` columns must be required in the contract: a null key never matches, so a changed row would be added a second time. An incremental run gives the same rows as a full one as long as source rows only change inside the window.

## Physical design

The `physical` block (SPEC 31) only shapes storage. `harness plan` checks it against the platform profile. A part that the platform cannot do is ignored with a warning when the block says `optional: true`; otherwise plan and build stop. On DuckDB only `table_format: native` applies, and neither binding reads the block yet: the conformance suite proves that a build with the block and one without it give the same rows, and the proof for rendered partitions and clusters comes with `platform-rendering`.

## Patterns

`pattern` says what one row is and what a run changes. Write the SELECT for the business columns, and leave the rest to the pattern (SPEC 32).

| Pattern | What a run does | Fields |
| --- | --- | --- |
| `select` | Builds the SELECT, as `materialization` says | |
| `fact_transaction` | One row per event. `keys` are required output columns | `keys` |
| `fact_periodic_snapshot` | One row per entity and period | `snapshot_period` |
| `fact_accumulating_snapshot` | Adds new rows and updates the ones that are there. A null milestone never erases a date (Q-093) | `milestones` |
| `dimension_scd0` | Adds new keys. The first values stay | `natural_key` |
| `dimension_scd1` | Adds new keys and overwrites the ones that are there | `natural_key` |
| `dimension_scd2` | Closes the version of a key when a tracked column changes, and opens a new one | `natural_key`, `tracked_columns`, `valid_from`, `valid_to`, `is_current`, `hard_deletes` |
| `snapshot` | The history of a source without a change log. Always writes `valid_from` and `valid_to` (Q-092) | `unique_key`, `strategy`, and `updated_at` or `check_columns` |
| `bridge` | Many-to-many. The weights of each value of the first key add up to 1 (Q-094) | `keys`, `weight` |
| `calendar` | One row per day. The harness writes the SQL | `start`, `end`, `fiscal_year_start_month`, `week_start`, `holidays_ref` |

The date column in the grain of a `fact_periodic_snapshot` is its period: each value is the first day of its `snapshot_period`, checked on every build. Weeks start on Monday, or on the `week_start` of the calendar the transform reads. An incremental snapshot keeps the period in `unique_key` and is never appended. A period held as text, like RET-001's `report_month`, is not checked (Q-043).

### Patterns that keep rows

The accumulating snapshot, the three dimensions and `snapshot` take `materialization: table` and no `incremental` block (Q-091). Rows that leave the source stay. In every run the key must be unique and required columns must hold no null: if not, the build stops before it writes anything.

### Histories and the run time

`dimension_scd2` and `snapshot` keep versions. The contract declares the validity columns, the SQL does not give them, and the grain is the key plus `valid_from`. An open version has a null `valid_to`. A version holds from `valid_from` up to, but not including, `valid_to`, so join with `t >= valid_from and (valid_to is null or t < valid_to)`, never with `between`.

```
uv run harness transform build tr.intermediate.telco.dim_subscriber --run-at 2026-02-01T00:00:00Z
```

- Every build has one run time, `--run-at`, by default now, in UTC. New versions start at it and closed ones end at it (Q-097). `strategy: timestamp` uses the `updated_at` of the source instead.
- A change in a column that is not tracked writes nothing.
- `hard_deletes: close` closes a key that left the source, and opens a new version when it comes back. `ignore` leaves it open.
- The same run time again changes nothing. An earlier one is refused.
- `--full-refresh` drops the versions, and they cannot be built again. The build warns about it.
- To point a fact at one version, compute `surrogate_key(<natural key>, valid_from)` in the transform that joins the dimension.

With `dbt`, a history is a dbt snapshot, `<name>__history`, and a table with the columns of the contract. The table is the record: the snapshot is made again from it before every run, so do not edit or read the snapshot. You can change the preferred binding, and the history goes on.

### Calendar

A calendar has no `sql` and no `inputs`. Copy the contracts `ref.core.calendar` and `ref.core.holidays` from the core pack; the output may have fewer columns, as long as `calendar_date` is there. A fiscal year is named by the calendar year in which it ends (Q-098).

### Conformed dimensions and late data

Register a dimension that several products share in `catalog/conformed_dimensions.yaml`:

```yaml
dimensions:
  - {dimension: subscriber, product: target.telco.subscribers, contract: in.telco.dim_subscriber}
```

Marts then read that contract. A transform that builds the same dimension again breaks TRF-006 (Q-096).

An incremental fact declares `lookback` and `unknown_member` (TRF-007). In the SQL, `:unknown_member` holds that value: `coalesce(d.customer_key, :unknown_member)` (Q-095). Once the member arrives, a run whose lookback still covers the fact gives it the real key.

Mappings, FX rates and holidays are [reference data](reference-data.md): the build loads the tables that the transforms read.

## Parameters

`:business_timezone` is the `harness.businessTimezone` of the output contract (D-047). `:unknown_member` is the `unknown_member` of the spec. Other parameters are written as literals from their `default`. A parameter without a default stops the build.

## The RET-001 reference

`transforms/staging/sales/` and `transforms/mart/retail/` hold the RET-001 transforms, with their contracts in `catalog/contracts/`. Copies for graders live in `evals/reference/RET-001/`. Built with either binding, the mart equals the RET-001 answer of the demo estate.
