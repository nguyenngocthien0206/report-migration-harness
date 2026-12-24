# Ingestion

Ingestion copies a source object into landing as it is. You write a neutral spec. A binding runs it, and two bindings must give the same rows.

## From a source to landing

1. `harness discover <connection>` drafts a `sys.*` contract for every object of the source.
2. Add descriptions and classification to the draft. Its owner approves it.
3. Write the `land.*` contract and the spec in `ingestion/<system>/<name>.ingest.yaml`.
4. `harness plan <spec>` shows which binding each platform would use, and what is not supported.
5. `harness ingest run <spec>` loads the new rows into `.local/target.duckdb` and compares both sides (L0).

With the demo:

```
uv run harness demo setup --no-docker
export WEB_ANALYTICS_TOKEN="$(cat .local/demo-api-token)"
uv run harness plan ing.salesdb.sales_order
uv run harness ingest run ing.salesdb.sales_order
uv run harness demo mutate
uv run harness ingest run ing.salesdb.sales_order      # 28 rows
```

## Discover

| Source | Options |
| --- | --- |
| Database | `--schema`, `--tables A,B`, `--from-lineage <migration ID>` for the tables that a report reads |
| Files | `--pattern 'orders_*.csv' --name order_file`. CSV, JSON, JSON lines and Parquet |
| API | `--endpoint /orders --name order --record-path data`. Reads the first page |

`--domain` sets the second part of the contract id. A draft holds facts only: names, types, keys, empty values. Types of files and APIs are guessed from a sample, so check them. A contract that exists is never changed. The command lists the differences instead.

## Bindings

| Source | Built in, for DuckDB | Second binding |
| --- | --- | --- |
| Database | `sql_copy` | `dlt` |
| Files | `file_copy` | `dlt` |
| API | `http_copy` | `dlt` |

`harness.yaml` names the bindings in order of preference, per source type and platform. The first one that supports every field of the spec is used. `harness plan` calls it `native` when the profile of the platform names it, and `fallback` otherwise. Native services such as Lakeflow Connect are planned here, but they cannot be rendered yet.

`--binding <name>` runs another binding to compare it. It lands in a schema of its own, such as `sbx_dlt_landing_salesdb`, so it never mixes with the first one. Rendered files are in `build/ingestion/`; nobody edits them.

## What every binding does

- **Columns** get the snake_case name of the source column and the type of the landing contract. A value that does not fit stops the run. The message names the column and the row, never the value. Columns of type `float`, `real` or `double` land with 6 decimals; when that would cut digits, the run stops. Set `load.type_overrides`, for example `decimal(38,12)`: then they are rounded to 12 decimals, with a warning.
- **Times** with an offset are stored in UTC. Times without one stay as they are; staging converts them.
- **Incremental runs** read from the highest cursor value in landing on, that value included, and skip the rows that did not change. Rows without a cursor value never load. L0 shows them. The start is read from landing itself, so after `drop table` everything loads again.
- **Files** are known by name and SHA-256. A file that did not change is not loaded again. A changed file with a known name replaces its old rows. `file_key: [checksum]` makes the content the identity. `file_key: [name, checksum]` keeps every version of a file, with a warning; the key check is red when a new version repeats keys.
- **Keys** that are empty or occur twice in the source stop the run.
- **A failed run** leaves landing as it was. Run it again after fixing the cause.
- **A landing table** belongs to the binding that made it, because each binding adds columns of its own. After another binding becomes the preferred one, drop the table and load it again. The run stops and says so.

## When the source changes its structure

`schema_evolution` in the spec has one policy per kind of change:

| | New column | Other type | Lost column |
| --- | --- | --- | --- |
| `allow` | Loaded, may be null | Goes on if landing can hold it | New rows are null |
| `ignore` | Left out, with a warning | Converted to the old type, with a warning | New rows are null, with a warning |
| `fail` | Stops | Stops | Stops |

A lost column that is required, or that is the key, the cursor or the delete flag, always stops the run. Types are compared where the source declares them: databases and Parquet. In CSV and JSON the values decide. A time that gains or loses its offset always stops the run, because the same clock time would mean another moment. For files and APIs, every value must fit the `physicalType` of the source contract: `timestamp with time zone` needs an offset, and `timestamp` must have none.

APIs, JSON and JSON lines leave out what is empty. A field that is missing there is null and not a lost column, whatever `drop_columns` says. When no new record has it, the run gives a warning. When the source has dropped it for good, L0 is red, because landing still has the old values.

A new column is only filled in rows that load from now on. Older rows stay null, and L0 is red if the source has values for them. Drop the table and load it again to fill them.

## L0: source against landing

After every run the harness reads both sides again and compares row count, money totals, a checksum per column, the highest cursor value, deleted rows and the checksum of every file, in total and per partition. A difference gives exit code 1, opens a [break](pipelines.md#breaks) that names the partition, and changes nothing in the data. For databases, the highest cursor value is read before the load, so rows that a binding missed show up even when nothing loaded.

Both sides are read whole, so on a large source this takes as long as a full load. An API is read once more before the load, to see every field. A source that changes during the run can make L0 red; the next run settles it.

## Secrets

Specs, contracts and rendered files hold names of environment variables, never values. `default_url` in `harness.yaml` works for local DuckDB files only. The `dlt` pipeline runs in a process that sees only the secrets of its job, and its telemetry is off.

## Not supported

| What | Instead |
| --- | --- |
| `load.mode: cdc` and `deletes: hard` | A native binding whose profile lists them |
| `load.strategy: scd2` | Keep the history in a transform |
| `format: xlsx` | Export the sheet as CSV |
| SFTP and object storage | A local folder |
| `archive_after_load` | The harness never moves files of the source |
| `stream` and `saas` sources | Nothing yet |

`harness plan` reports them with exit code 1, and `harness ingest run` refuses them with exit code 2. The command only writes to DuckDB and to the environment `dev`.
