# Normative examples

These files show the intended shape of each artifact for the demo migration **RET-001 Monthly net revenue by region**. They are normative unless they conflict with `docs/SPEC.md`; then SPEC wins and the example is a bug to fix. `tests/fixtures/examples/` holds the same content as a small project in the layout of SPEC 4.1: `harness lint` checks it there, and a test fails when the two differ.

## Neutral artifacts (what agents and humans write)

| File | Artifact | SPEC |
| --- | --- | --- |
| `harness.yaml` | project config: bindings, environments, secrets | 5.9 |
| `products/*.odps.yaml` | legacy and target ODPS products | 5.2 |
| `contracts/sys.*`, `land.*`, `in.*`, `legacy.*`, `mart.*`, `ref.*` | ODCS contracts by kind | 5.1 |
| `ingest.yaml` | ingestion spec (database source) | 5.5, 30 |
| `transform.staging.orders.yaml` + `.sql` | staging transform spec + canonical SQL | 5.6, 7 |
| `transform.mart.monthly_net_revenue.yaml` + `.sql` | mart transform spec + canonical SQL | 5.6, 7, 32 |
| `canonical-functions.excerpt.yaml` | canonical SQL function catalog | 7.2 |
| `pipeline.yaml` | pipeline spec | 5.7 |
| `plan.yaml` | migration plan: what the harness proposes and what people fill in | 6.1 |
| `migration.yaml` | manifest: legacy object and workbooks, parity, UAT cases, presentation disposition, distribution | 5.3, 5.8, 34, 39 |
| `recon.l2.yaml`, `recon.l4.yaml` | reconciliation specs: with bridge, against control figures | 25 |
| `control-figure.yaml` | business control figures (oracle) | 25.3 |
| `signoff.G4.yaml` | sign-off record | 27 |
| `governance.yaml` | roles, principals, approval matrix and policies; one YAML document per file of `governance/` | 26 |
| `wave.yaml` | migration wave | 27.2 |
| `monitor.yaml` | extra monitor | 28 |
| `delivery.yaml` | delivery replacing a manual export routine | 34 |
| `report.yaml` | neutral report spec replacing the workbook | 40 |
| `refdata.yaml` | reference data spec | 33 |
| `refdata-approval.yaml` | approval of a change of reference data | 33.2 |
| `resources.dev.yaml` | platform resources as code | 35 |
| `metric.net_revenue.yaml` | canonical metric definition (pack) | 15.2 |
| `metric-fixture.net_revenue.pending_and_cancelled.yaml` | metric fixture | 15.3 |
| `pack.yaml` | pack manifest | 15.1 |
| `glossary.yaml` | bilingual pack glossary (format owned by the harness) | 15.1 |
| `pack-check.order_lines_sum_equals_order_total.yaml` | pack check: canonical SQL returning violations, with examples (format owned by the harness) | 15.1 |
| `parity-profile.retail_sales.yaml` | parity profile: defaults of a parity spec (format owned by the harness) | 15.1, 5.8 |
| `standards.yaml`, `standards-rules.yaml`, `waivers.yaml` | standards: the org rule set, its rule files (one YAML document per file) and waivers | 14 |
| `platform-profile.databricks.yaml`, `typemap.databricks.yaml` | platform binding data | 8 |

## Legacy and generated artifacts

| File | Artifact | SPEC |
| --- | --- | --- |
| `legacy/vw_ExportMonthlyRevenue.sql` | synthetic T-SQL export view | 6 |
| `inventory.yaml` | inventory of the legacy objects | 6.1 |
| `bundle.yaml` | sqlserver_object extractor output | 5.4 |
| `workbook-bundle.yaml` | excel_workbook extractor output | 5.4.1 |
| `analysis.md` | agent analysis | 9, DOC-001 |
| `evidence-summary.json` | verification evidence | 5.10 |
| `binding-template.metricflow.orders.yml` | template used by the metricflow binding (not neutral) | 15.2 |
