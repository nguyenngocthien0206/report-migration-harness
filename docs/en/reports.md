# Reports

One neutral spec per report, shown by several tools, with numbers that are checked against the old workbooks.

## Status

Written while solving [`report-layer`](../problems/report-layer.md). Sending reports to people comes with [`deliveries`](../problems/deliveries.md), and a running Lightdash with [`lightdash-live`](../problems/lightdash-live.md).

## Quick start

```bash
uv run harness verify RET-001
uv run harness report render rpt.retail.monthly_net_revenue --sandbox
uv run harness report test --all --sandbox
```

- The files are in `build/reports/<report>/<binding>/`. Nobody edits them.
- `--sandbox` reads what `harness verify` built for the migration of the report. Without it, the marts of `--env` are read, and they must be built first.
- `--param quarter_start=2026-01-01` gives another value to a parameter.

## Report spec

A report is `reports/<domain>/<name>.report.yaml`. A complete example is [`docs/examples/report.yaml`](../examples/report.yaml).

| Block | Holds |
| --- | --- |
| `replaces` | The old workbooks. RPT-002 fails an implemented migration with a workbook that no report replaces. |
| `parameters` | What the reader can choose, each with a default. `allowed_values_from: <dataset>.<column>` gives a list. |
| `datasets` | Canonical SQL over one output port of a target product, or `from: metric` with a request. |
| `pages`, `blocks` | `text`, `kpi`, `table`, `pivot` and `chart`. Give a block a `name` when something else points at it. |
| `formatting` | `labels` in English and Vietnamese, number formats, units and conditional colours. |
| `refresh` | When the report is built. Without a schedule it is on demand. |

### Totals and ratios

- A pivot and a chart say how rows are added up: `sum`, `avg`, `min`, `max`, `count`, `ratio` or `none`.
- `none` expects one row per cell. More than one row is an error, never a silent choice.
- A ratio needs `numerator` and `denominator`. It divides the two sums, so the total row is right too. Adding up the ARPU of each month would be wrong.
- `totals.rows` adds a total to every row (at the right), and `totals.columns` one to every column (at the bottom).

### Metric datasets

`from: metric` reads the mart column whose contract names that metric (`harness.metricRef`), so the report shows a number that parity and V8 checked. The harness refuses what it cannot add up safely: a ratio or an average over fewer dimensions, and a period that the request leaves out.

## Bindings

`harness plan rpt.retail.monthly_net_revenue` lists every report binding.

| Binding | Writes | Checked by |
| --- | --- | --- |
| `excel` | `<name>.vi.xlsx` and `<name>.en.xlsx`: a sheet per page, native charts, the data as Excel tables. No formula and no macro. | reading the cells and the references of the charts back |
| `evidence` | An Evidence project with pages in both languages. | running its queries through the connector, and with `--build` reading the numbers of the built site |
| `lightdash` | Charts and dashboards as code, dbt metadata and `lightdash.config.yml`. What does not fit is named in `unsupported.yaml`. | the JSON Schemas of Lightdash, and running the queries that the files describe |
| `superset`, `metabase` | nothing yet | |

### Build an Evidence site

```bash
uv run harness report test --all --sandbox --binding evidence --build
```

- It needs Node 22 with npm. Put it on the `PATH`, or name its folder in `HARNESS_NODE`.
- It needs the network: npm installs the locked packages, and Evidence downloads the Parquet extension of DuckDB.
- Packages are installed from the lock file, without their install scripts, and telemetry is off.
- A machine without Node can still render and check the queries. CI always builds.

### Risks of Evidence

- The binding is pinned to 40.1.8, the last npm release. New work goes into another product, Evidence Core. The problem [`evidence-successor`](../problems/evidence-successor.md) decides what follows.
- Node 22 gets security fixes until 2027-04-30.
- **Evidence sends its data to the browser.** Everybody who opens the site can read every row of the columns that the report uses. Do not publish a report on personal data this way.

### Use the Lightdash files

Merge `dbt/*.yml` and `lightdash.config.yml` into the dbt project of the marts, then run `lightdash upload`. A dbt model may have one properties file only, so do not just copy the file next to the one you have. No server has read these files yet.

## Compare with the old workbooks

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
- Both ways count: a row that only the new report shows is a difference too.
- Values are compared at 15 digits, as Excel keeps them. One unit of the last digit is allowed, because two engines add in another order. The only tolerances are those of the signed `parity` block.
- A difference fails the step. The owner may set `gating: false` with a `reason` when the workbook was saved at another date; it is then a warning, and the evidence shows the reason.
- V14 also reads every report back from both full bindings: the numbers, the column titles and the data sheets.
- The result is in `evidence/report-parity.md`.
- `.xls` files need LibreOffice.

`report_parity` is not part of the signed oracle, so adding it keeps G1 and G2 valid.
