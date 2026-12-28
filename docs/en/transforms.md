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
| Input: a reference table | Loaded from its CSV into the schemas of the same binding, such as `dev_ref.recharge_channel_map`. See [Reference data](#reference-data) |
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

Mappings, FX rates and holidays are [reference data](#reference-data): the build loads the tables that the transforms read.

## Reference data

Channel maps, test SIM lists, FX rates and category lists change the numbers of every report that uses them. Here they are files in Git with a contract, checks, a report of what a change moves, and the approval of a steward.

### Files of a table

| File | Holds |
| --- | --- |
| `reference_data/<domain>/<name>.refdata.yaml` | The spec: key, validity columns, owner, steward, who approves |
| `reference_data/<domain>/<name>.csv` | The rows |
| `catalog/contracts/reference/ref.<domain>.<name>.odcs.yaml` | The contract: columns, types, meaning |
| `reference_data/<domain>/<name>.approval.yaml` | The approval of the last change. Only `harness refdata` writes it |

```yaml
id: ref.telco.recharge_channel_map
description: Maps raw recharge source codes to reporting channels.
contract: ref.telco.recharge_channel_map
key: [source_code]
effective_dating: {from_column: valid_from, to_column: valid_to}   # or null
source: manual
owner: telco-owner@example.com
steward: telco-steward@example.com
update_cadence: on_change
approval: {all_of: [data_steward]}
data_file: recharge_channel_map.csv
```

The folder is the domain of the id. A contract has one reference table, no transform writes to it, and no two tables share a `physicalName`; `harness lint` checks this. The files are real files, not links.

### Rules for the data

`harness standards check` reports every problem as RDM-001, with the line of the CSV.

- The CSV is UTF-8, with commas and double quotes. Its header has the columns of the contract, in the same order.
- An empty cell is null. The word `null` as a whole cell is refused (Q-100).
- Dates are `2026-01-31`, timestamps `2026-01-31T08:00:00Z` in UTC, booleans `true` or `false`. Numbers use plain digits and a point, and fit the precision and scale of the contract.
- Required columns and key columns are never empty.
- The key is unique. With `effective_dating`, the key is `key` plus `from_column`.
- Two ranges of one key never share a day. Both ends belong to a range, and an empty `to_column` means still valid (Q-101).

So a transform joins on `date >= valid_from and (valid_to is null or date <= valid_to)`. The [histories of transforms](#histories-and-the-run-time) are different: their `valid_to` is not part of the range.

### Loading

A staging or intermediate transform names the contract as an input; a mart reads the result, because marts read only `in.*` (TRF-002). `harness transform build` loads every reference table that the transforms read, before them, and replaces the whole table each time.

```yaml
inputs:
  recharges: in.telco.recharges
  channels: ref.telco.recharge_channel_map
```

The table is `<prefix><schema>.<name>`, such as `dev_ref.recharge_channel_map`. The schema comes from the DuckDB server of the contract, else it is `ref`. Each binding loads its own copy: `plain_sql` creates the table and inserts the rows, `dbt` uses a seed. The harness reads and checks the CSV once and gives both the same rows. Wrong data, or two tables of one name in a build, stops it before anything is written.

`harness verify` loads and checks the tables too, and a changed table makes the evidence of the migrations that read it out of date.

### What a change moves

```
uv run harness refdata impact ref.telco.recharge_channel_map
```

The command compares your working tree with the commit where your branch left `main`. Use `--base` or `HARNESS_BASE_REF` for another branch. It follows the table to transforms, marts, metrics, reports and control figures. Then it builds every affected mart twice, with the old rows and with the new ones, and reports for each mart:

- rows added, removed and changed, matched by the grain
- the total of every number column before and after
- the same per value of each text column of the grain, where it differs

The report is in `build/refdata/<id>/impact.md`, and in `impact.json` for tools. Both builds use your SQL and the landing tables of `dev`, so only the reference data makes a difference (Q-103). They go to sandbox schemas that are dropped at the end.

| Exit | When |
| --- | --- |
| 0 | The impact was computed, also when nothing uses the table yet |
| 1 | The data breaks a rule, or a mart no longer builds or breaks its contract with it |
| 2 | Unknown table, no base commit, or a landing table is missing. The message names the command that loads it |

### Approval

A new table and every change of the spec, the CSV or the contract need an approval. The label `oracle-change-approved` does not replace it.

```
uv run harness refdata request ref.telco.recharge_channel_map      # impact, then a draft record
uv run harness refdata approve ref.telco.recharge_channel_map --role data_steward --decision approve
uv run harness refdata status                                      # exit 1 when an approval is missing
```

1. Finish the files first. The record holds their hashes, so any later edit needs a new request.
2. `request` writes the record with the version before and after the change, and the totals that move. Agents may run it.
3. A human reads the report and runs `approve`. Agents are refused. In `solo` the command computes the impact again and refuses a draft with other numbers, so it needs the landing tables too; give it the `--base` of the request. An approval with conditions counts at once: the record keeps the conditions, but no command closes them, so reject the change when something must be fixed first.
4. Profile `solo`: commit the record with the sign-off key, as for a [gate](lifecycle.md#sign-offs). Profile `enterprise`: each approver reviews the pull request and passes `--pr`. The record holds totals and row counts per mart, not the values of each group, which could name customers: run `impact` to see them.

Who approves: the roles of `artifacts.reference_data` in `governance/approval_matrix.yaml` and those of the spec, together. When rows move in a mart that a control figure is compared with, the data owner approves too (Q-102).

`harness guard --base main` fails with RDM-001 when a changed table has no valid approval of exactly that change: from the version on the base to the version on the branch. When another change of the table was merged in between, request again. Deleting a table still needs the label.

CI has no landing data, so the guard cannot compute the totals again. It checks the hashes and the approval, that the record names exactly the marts that read the table now, and that it does not deny a move behind a control figure. When a new mart reads the table after the request, request again.

## Parameters

`:business_timezone` is the `harness.businessTimezone` of the output contract (D-047). `:unknown_member` is the `unknown_member` of the spec. Other parameters are written as literals from their `default`. A parameter without a default stops the build.

## The RET-001 reference

`transforms/staging/sales/` and `transforms/mart/retail/` hold the RET-001 transforms, with their contracts in `catalog/contracts/`. Copies for graders live in `evals/reference/RET-001/`. Built with either binding, the mart equals the RET-001 answer of the demo estate.

## Reports

One neutral spec per report, shown by several tools, with numbers that are checked against the old workbooks. Written while solving [`report-layer`](../problems/report-layer.md). Sending reports to people comes with [`deliveries`](../problems/deliveries.md), and a running Lightdash with [`lightdash-live`](../problems/lightdash-live.md).

### Quick start

```bash
uv run harness verify RET-001
uv run harness report render rpt.retail.monthly_net_revenue --sandbox
uv run harness report test --all --sandbox
```

- The files are in `build/reports/<report>/<binding>/`. Nobody edits them.
- `--sandbox` reads what `harness verify` built for the migration of the report. Without it, the marts of `--env` are read, and they must be built first.
- `--param quarter_start=2026-01-01` gives another value to a parameter.

### Report spec

A report is `reports/<domain>/<name>.report.yaml`. A complete example is [`docs/examples/report.yaml`](../examples/report.yaml).

| Block | Holds |
| --- | --- |
| `replaces` | The old workbooks. RPT-002 fails an implemented migration with a workbook that no report replaces. |
| `parameters` | What the reader can choose, each with a default. `allowed_values_from: <dataset>.<column>` gives a list. |
| `datasets` | Canonical SQL over one output port of a target product, or `from: metric` with a request. |
| `pages`, `blocks` | `text`, `kpi`, `table`, `pivot` and `chart`. Give a block a `name` when something else points at it. |
| `formatting` | `labels` in English and Vietnamese, number formats, units and conditional colours. |
| `refresh` | When the report is built. Without a schedule it is on demand. |

#### Totals and ratios

- A pivot and a chart say how rows are added up: `sum`, `avg`, `min`, `max`, `count`, `ratio` or `none`.
- `none` expects one row per cell. More than one row is an error, never a silent choice.
- A ratio needs `numerator` and `denominator`. It divides the two sums, so the total row is right too. Adding up the ARPU of each month would be wrong.
- `totals.rows` adds a total to every row (at the right), and `totals.columns` one to every column (at the bottom).

#### Metric datasets

`from: metric` reads the mart column whose contract names that metric (`harness.metricRef`), so the report shows a number that parity and V8 checked. The harness refuses what it cannot add up safely: a ratio or an average over fewer dimensions, and a period that the request leaves out.

### Report bindings

`harness plan rpt.retail.monthly_net_revenue` lists every report binding.

| Binding | Writes | Checked by |
| --- | --- | --- |
| `excel` | `<name>.vi.xlsx` and `<name>.en.xlsx`: a sheet per page, native charts, the data as Excel tables. No formula and no macro. | reading the cells and the references of the charts back |
| `evidence` | An Evidence project with pages in both languages. | running its queries through the connector, and with `--build` reading the numbers of the built site |
| `lightdash` | Charts and dashboards as code, dbt metadata and `lightdash.config.yml`. What does not fit is named in `unsupported.yaml`, and `harness report test` lists it as a note. | the JSON Schemas of Lightdash, and running the queries that the files describe |
| `superset`, `metabase` | nothing yet | |

#### Build an Evidence site

```bash
uv run harness report test --all --sandbox --binding evidence --build
```

- It needs Node 22 with npm. Put it on the `PATH`, or name its folder in `HARNESS_NODE`.
- It needs the network: npm installs the locked packages, and Evidence downloads the Parquet extension of DuckDB.
- Packages are installed from the lock file, without their install scripts, and telemetry is off.
- A machine without Node can still render and check the queries. CI always builds.

#### Risks of Evidence

- The binding is pinned to 40.1.8, the last npm release. New work goes into another product, Evidence Core. The problem [`evidence-successor`](../problems/evidence-successor.md) decides what follows.
- Node 22 gets security fixes until 2027-04-30.
- **Evidence sends its data to the browser.** Everybody who opens the site can read every row of the columns that the report uses. Do not publish a report on personal data this way.

#### Use the Lightdash files

Merge `dbt/*.yml` and `lightdash.config.yml` into the dbt project of the marts, then run `lightdash upload`. A dbt model may have one properties file only, so do not just copy the file next to the one you have. No server has read these files yet.

### Compare with the old workbooks

V14 of `harness verify` compares what people saw in the old workbook with the new report. `report_parity` in the manifest says what belongs together:

```yaml
report_parity:
  - name: pvt_revenue
    report: rpt.retail.monthly_net_revenue
    block: overview/by_region
    workbook: inventory/sources/workbooks/Doanh thu theo thang.xlsx
    pivot: pvtRevenue
    parameters: {from_month: "2026-01", to_month: "2026-06"}
    keys: {Region: region, ReportMonth: report_month}
    values: {NetRevenue: net_revenue, OrderCount: order_count}
```

- Without a pivot, `range: {sheet: Data, area: "A1:E3"}` names the cells. The first row holds the column names.
- When two sheets have a pivot of one name, `sheet` says which one.
- Every pivot, formula column, charted column and workbook of the migration needs an entry, and a range may not stop above more values. Anything missing fails.
- A sheet with a `range` must have every named column compared. Give the reason for any other one in `omitted: {StoreStatus: Always OPEN}`; the evidence shows it. A sheet of plain values that no entry, pivot or chart reads is not reported.
- Both ways count: a row that only the new report shows is a difference too.
- Values are compared at 15 digits, as Excel keeps them. One unit of the last digit is allowed, because two engines add in another order. The only tolerances are those of the signed `parity` block.
- A difference fails the step. The owner may set `gating: false` with a `reason` when the workbook was saved at another date; it is then a warning, and the evidence shows the reason.
- V14 is stricter than V9. V9 only warns when the target differs from the snapshot of a workbook; V14 fails, because readers will compare the two reports.
- V14 also reads every report back from both full bindings: the numbers, the column titles and the data sheets.
- The result is in `evidence/report-parity.md`.
- `.xls` files need LibreOffice.

`report_parity` is not part of the signed oracle, so adding it keeps G1 and G2 valid.
