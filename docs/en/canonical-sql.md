# Canonical SQL

The one SQL dialect agents write. The harness checks it, then renders it for each enabled platform. Nobody writes Snowflake, Databricks or T-SQL by hand.

## What a file looks like

A transform has one `.sql` file next to its spec. The file holds one `SELECT`, which may start with CTEs. Tables are the input aliases of the spec, never physical names.

```sql
select
    format_year_month(to_local(ordered_at, :business_timezone)) as report_month,
    region_code as region,
    round(sum(gross_amount / 1.1), 0) as net_revenue,
    count(*) as order_count
from orders
where order_status <> 'cancelled'
    and not is_deleted
group by format_year_month(to_local(ordered_at, :business_timezone)), region_code
```

## Rules

`harness sql check` and `harness lint` report each broken rule as NEU-002 (severity error), with the line and a hint.

| Rule | Hint when broken |
| --- | --- |
| One `SELECT` per file; no DDL or DML | Use CTEs to combine steps. |
| Tables are input aliases or CTE names | The list of input aliases. |
| Functions come from the catalog | The canonical function to use instead, such as `coalesce` for `nvl`. |
| `cast` and typed literals use ODCS logical types (`string`, `date`, `timestamp`, `integer`, `number`, `boolean`); only `number(p, s)` takes a size | The list of types. `::` and `timestamp with time zone` are not allowed. |
| Identifiers are unquoted lowercase snake_case | The name to write. |
| No clock or randomness (`current_date`, `now`, `getdate`, `random`, ...) and no session names (`current_user`, `session_user`, `user`, `current_schema`, ...) | Pass the date as a `:parameter`; qualify a column with such a name. |
| `select *` only in staging; `order by` and `limit` only in the final select (windows order their own rows) | List the columns; use `row_number()`. |
| Only the syntax of an ANSI select: CTEs, joins, set operations, `case`, `cast`, `group by`/`having`, windows, `in`, `between`, `like`, `is`, `exists`, `any`/`all`, `+ - * /`. Everything else fails, such as `qualify`, `ilike`, `at time zone`, `\|\|`, `%`, `collate`, `interval`, `pivot`, `unnest`, `@variables`, table hints, `filter (where ...)`, `with recursive`, `rollup`, `cube`, `grouping sets`, `offset` and `fetch first` | The canonical way to write it. |
| No text compared with a date column, no `+` or `-` on a date column or literal | Write `cast('2026-01-01' as date)`; use `date_add` or `date_diff`. |
| No tool templating (`{{ }}`, `ref()`) | Use input aliases and `:parameters`. |
| Functions get the right number of arguments; a literal time zone is an IANA name | The signature in the catalog. |
| A function marked `unsupported_on` a platform enabled in `harness.yaml` | Use another function, or disable that platform. |

## Functions

The catalog is [`platforms/_canonical/functions.yaml`](../../platforms/_canonical/functions.yaml). Each function has a signature, its meaning, how it treats nulls, and test vectors that run on DuckDB.

| Group | Functions |
| --- | --- |
| Nulls | `coalesce`, `nullif` |
| Numbers | `round`, `round_half_even` (not on Fabric), `abs`, `greatest`, `least`, `safe_divide` |
| Dates | `date_trunc`, `date_trunc_week`, `week_of_year`, `format_year_month`, `date_add`, `date_diff`, `hour_start`, `timestamp_add` |
| Time zones | `to_local`, `to_utc` |
| Text | `trim`, `lower`, `upper`, `concat`, `substring`, `surrogate_key` |
| Aggregates | `sum`, `count`, `min`, `max`, `avg` |
| Windows | `row_number`, `rank`, `dense_rank`, `lag`, `lead` |

Meanings that differ from some platforms:

- `/` divides as doubles on every platform; integers are never truncated. A quotient is not exact: `round(1.65 / 1.1, 0)` is 1, because the quotient is 1.4999999999999998.
- `round` rounds half away from zero (D-038). `round_half_even` rounds half to even. Both are exact for decimals only: on a double, such as a quotient, a tie may round differently on each platform (Q-035). The example above rounds a sum of doubles, so it is one of these cases. To keep money exact, cast each quotient to a decimal before summing, such as `sum(cast(gross_amount / 1.1 as number(18, 6)))`; how a platform casts a double is itself part of Q-035.
- `greatest` and `least` ignore null arguments; they return null only when every argument is null.
- `date_trunc`, `date_add` and `date_trunc_week` return a date. Units are `day`, `week`, `month`, `quarter`, `year`. A `week` starts on Monday (ISO); `date_trunc_week(d, 'sunday')` starts it on Sunday.
- `date_diff(unit, start, end)` counts the boundaries crossed, so `date_diff('month', '2026-01-31', '2026-02-01')` is 1. It does not accept `week`.
- `to_local` reads a timestamp as UTC and returns the wall-clock time in a zone; `to_utc` does the reverse. At a clock change, a skipped time is read with the offset before the change, and a repeated time is read as the second one. BigQuery and Fabric document other choices, so such times may differ there until Q-035 is settled in `platform-rendering`.
- `hour_start` returns the start of the hour as a timestamp; `date_trunc` always returns a date, so it has no unit `hour`. It does not convert time zones.
- `timestamp_add(unit, n, ts)` adds elapsed time and returns a timestamp, for example `timestamp_add('day', -7, converted_at)`. Units are `second`, `minute`, `hour` and `day`; a day is 24 hours. Use `date_add` when only the date counts.
- `substring(text, start, length)` counts characters from 1. A start below 1 or a negative length fails the check when it is written as a number, because platforms disagree about them.
- `surrogate_key` hashes its arguments with SHA-256 into lowercase hex. A null argument is written as `\N`, and arguments are joined with `|`.

## The business timezone

A mart writes `:business_timezone` instead of a zone name. Its output contract declares the zone in the custom property `harness.businessTimezone` (D-047). The rendered SQL contains the zone as text, such as `'Asia/Ho_Chi_Minh'`.

- A mart that uses `:business_timezone` without that property fails the check.
- Only marts declare a business timezone. Staging and intermediate transforms write the zone as text.
- `business_timezone` is reserved: a transform spec may not declare a parameter with that name.

## Checking and rendering

```bash
harness sql check transforms/mart/retail/mart_monthly_net_revenue.sql
harness sql render transforms/mart/retail/mart_monthly_net_revenue.sql --platform databricks
```

`render` prints the SQL of one platform and refuses a file that fails the check. Both commands accept `--json` and `--root`. Exit codes: 0 pass, 1 findings, 2 bad input or missing platform data. `harness lint` runs the same check on every transform `.sql` file.

## Platform data

Each platform folder in `platforms/` holds three files:

| File | Content |
| --- | --- |
| `profile.yaml` | Name, SQL dialect and capabilities |
| `typemap.yaml` | Physical type of each ODCS logical type, such as `timestamp` → `TIMESTAMP_NTZ` |
| `functions.yaml` | Overrides where the generic translation is wrong, as templates over the rendered arguments: `{0}`, `{1}`, `{args}` |

Rendering refuses a platform whose `typemap.yaml` or `functions.yaml` is missing.

Known limits (Q-035):

- Translations to platforms other than DuckDB are compared with reviewed golden files; they have not yet run on the platform.
- Fabric needs Windows time zone names. The override maps common IANA names; any other name is passed on, and the warehouse rejects it when the query runs.
