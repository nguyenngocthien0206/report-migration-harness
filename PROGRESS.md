# PROGRESS

Memory between sessions. Update whenever a problem changes status and before long breaks (use `/checkpoint`). The source of truth for each problem is its file in `docs/problems/`; this table mirrors it.

## Problems

| Problem | Status | Date | Notes |
| --- | --- | --- | --- |
| `skeleton` | solved | 2026-12-17 | merged in PR #1 |
| `artifact-validation` | solved | 2026-12-17 | merged in PR #2 |
| `oracle-protection` | solved | 2026-12-17 | merged in PR #3 |
| `signoff` | solved | 2026-12-22 | merged in PR #14 |
| `standards` | solved | 2026-12-22 | marked solved by the owner before the PR was merged |
| `pack-framework` | solved | 2026-12-22 | marked solved by the owner before the PR was merged |
| `legacy-estate` | solved | 2026-12-18 | merged in PR #8 |
| `legacy-sql-extraction` | solved | 2026-12-20 | merged in PR #10 |
| `excel-logic-extraction` | solved | 2026-12-22 | marked solved by the owner before the PR was merged |
| `legacy-oracle` | solved | 2026-12-22 | marked solved by the owner before the PR was merged |
| `canonical-sql` | solved | 2026-12-18 | merged in PR #4 |
| `ingestion` | solved | 2026-12-20 | merged in PR #12 |
| `transforms` | solved | 2026-12-21 | merged in PR #13 |
| `modeling-patterns` | solved | 2026-12-23 | merged in PR #22 |
| `reference-data` | solved | 2026-12-23 | merged in PR #23 |
| `verify-pipeline` | solved | 2026-12-22 | marked solved by the owner before the PR was merged |
| `reconciliation` | solved | 2026-12-24 | merged in PR #24 |
| `parity` | solved | 2026-12-23 | merged in PR #20 |
| `semantic-layer` | solved | 2026-12-23 | merged in PR #21 |
| `industry-packs` | solved | 2026-12-24 | merged in PR #25; retail only since the split |
| `telco-pack` | solved | 2026-12-25 | merged in PR #26 |
| `marketing-pack` | in-progress | 2026-12-25 | branch `problem/marketing-pack` |
| `functional-packs` | open | 2026-12-22 | new, D-053 |
| `financial-services-packs` | open | 2026-12-22 | new, D-053 |
| `healthcare-packs` | open | 2026-12-22 | new, D-053 |
| `mining-utilities-packs` | open | 2026-12-22 | new, D-053 |
| `transport-accommodation-packs` | open | 2026-12-22 | new, D-053 |
| `manufacturing-packs` | open | 2026-12-22 | new, D-053 |
| `public-sector-packs` | open | 2026-12-22 | new, D-053 |
| `consumer-media-packs` | open | 2026-12-22 | new, D-053 |
| `agent-runtime` | open | | |
| `report-layer` | open | | |
| `deliveries` | open | | |
| `uat-and-environments` | open | | |
| `monitoring-and-alerting` | open | | |
| `access-and-privacy` | open | | |
| `orchestration` | open | | |
| `platform-rendering` | open | | |
| `catalog-and-lineage` | open | | |
| `operations` | open | | |
| `evals` | open | | |
| `docs-and-ci` | open | | |
| `postgres-mysql-sources` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `oracle-db-source` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `sap-hana-source` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `oracle-otbi-source` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `teradata-source` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `etl-tool-sources` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `bi-tool-sources` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `doris-starrocks-targets` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `open-lakehouse-targets` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |
| `redshift-target` | open | 2026-12-22 | new, owner's request during `legacy-oracle` |

## Current focus
- `marketing-pack` is in progress; the other main-path problems follow.
- Order (owner, 2026-12-22): finish the main path to the SPEC 24 demo first. The new source and target problems and the eight D-053 pack problems wait until `docs-and-ci` and the other main-path problems are solved.

## Decisions taken within the spec's freedom
- 2026-12-25 (owner, `telco-pack`): all 18 telco metric definitions and the rest of the pack are approved. Active means not ported out and a recharge in the last 90 days, for postpaid too; churn starts from the end of the first day of the month and net additions from the end of the month before; ARPU, MOU and data usage divide by the average daily users of the network, over all calendar days. `governance/policies/purposes.yaml` is new, with the one purpose `service_reporting` for the phone number in landing; `access-and-privacy` extends it.
- 2026-12-25 (`telco-pack`): two canonical functions, `hour_start` (TEL-003 has hours, and `date_trunc` gives a date) and `substring` (the number prefix). A literal start below 1 or a negative length fails the check, because platforms disagree about them. Their golden files for five platforms were reviewed against the docs in `docs/REFERENCES.md`; what only a live engine settles is in Q-035.
- 2026-12-25 (`telco-pack`): V4 accepts a table without an ingestion spec when `legacy.upstream` names what replaces it: the transform for an ETL procedure, whose sources are then checked in turn, or reference data for a lookup table (Q-120).
- 2026-12-25 (`telco-pack`): `in.telco.subscriber_daily` starts on 2025-12-31, one day before the legacy table, so that January has a previous month end; it ends on the last day with a recharge. A month without one of its three days gives no row.
- 2026-12-25 (`telco-pack`): both parity cases of TEL-003 filter the legacy rows by UTC hour and the mart by local date, so a wrong business date shows as missing and extra hours. The harness cannot generate the L2 of the three marts (ratios, derived metrics, a UTC hour), so all eight L2 recons are written by hand.
- 2026-12-25 (owner, `telco-pack`): the shared transform that replaces `usp_LoadSubscriberDaily` holds one row per subscriber and day, built from the dates of the sources, because a `dimension_scd2` knows no day before its first run (Q-119). The three telco migrations stop at `implemented` and are signed in one go at the end.
- 2026-12-24 (owner, `industry-packs`): the problem is split into retail (here), `telco-pack` and `marketing-pack`; the goal is the state `implemented`, because `verified` waits for V10 to V12 and V14; the owner signs G1 and G2 of the three retail migrations at the end; `evals/reference/RET-001` may get declarations only.
- 2026-12-24 (owner, `industry-packs`): all 18 retail metric definitions are approved, and so are the glossary, checks, parity profiles, source-system notes and READMEs of the retail pack. `return_rate` and `inventory_turnover` give 0, not null, when only the numerator has no row. RET-003 stays in mode `snapshot` with one case, with a PAR-003 waiver.
- 2026-12-24 (`industry-packs`): RET-002 has two marts. `top_products` holds one ranking per period type (month, quarter), period and product, which is what the procedure answers; `product_sales_monthly` holds the additive amounts and names the metrics, because adding a month row and a quarter row would count sales twice in V8. Ranks are made before gift products are hidden, as in the legacy.
- 2026-12-24 (`industry-packs`): in RET-003 the stock count at the end of a quarter is the closing stock of that quarter and the opening stock of the next, so `in.inventory.quarterly_stock` holds one row per store, product and quarter with both. The report filters closed stores after the mart.
- 2026-12-24 (`industry-packs`): hints of the new wrong transforms: `return_date` gives `filters`, because the parity key of RET-002 holds no period, so parity cannot see that rows moved between periods; `all_month_ends` gives `filters`, because the closing stock adds up every month end of the quarter; `tie_by_id` gives `filters` with a text about ties (Q-115).
- 2026-12-24 (`industry-packs`): `docs/examples/metric.net_revenue.yaml` got the field `currency`, because the examples must stay valid.
- 2026-12-24 (`industry-packs`, spec-guardian): hand-written L2 recons cover the step from staging to the joined lines, returns and quarterly stock, and every period of `top_products`. Without them a mart that lost a quarter outside the parity cases was green. `product_sales_monthly` got `category_code`, so the bridge can name the hidden gifts.
- 2026-12-24 (`industry-packs`): control figures count only with a valid G2, and an unsigned one fails V1 and V13. So the order for a migration with an L4 is G1, G2, then verify and the states up to `implemented`.
- 2026-12-24 (`reconciliation`): a generated L2 comes from the metric definition, never from the SQL of the mart; what cannot be derived is listed with the reason and REC-001 asks for a hand-written spec. Replacing a generated spec is `guard/override` in every state and needs the owner's label (SPEC 25.2).
- 2026-12-24 (`reconciliation`): L0 leaves out rows that changed after the last load on both sides, so waiting rows are no break; `ingestion_gap` is only named when the lost rows explain the whole difference. A break exists per partition and measure, so the 5 orders of `--gap` give two breaks (row count and amount) in one partition.
- 2026-12-24 (`reconciliation`): nothing compared is never green: an L2 or L4 with two empty sides fails, a spec has to compare something, `recon run` without a comparison exits 2. A recon that cannot run does not take the breaks of the others with it.
- 2026-12-24 (`reconciliation`): V13 never reads or writes the break store; `ingestion_ready` needs V4 and every L0 and L1 passed in current evidence. The verify inputs hash now covers the hand-written recons that a migration uses without listing them, and their control figures.
- 2026-12-24 (owner, `reconciliation`): the root gets a hand-written L2 for RET-001 until `industry-packs` binds the mart to a metric; L4 is proven in a test project and the root gets a signed control figure with G2; an accepted break stops the SLA clock and the gate block, but V13 stays red until the data, a tolerance or a bridge changes.
- 2026-12-23 (owner, `reference-data`): a steward approves a change with the record `reference_data/<domain>/<name>.approval.yaml`, which counts like a gate sign-off; the label `oracle-change-approved` does not replace it. A new table needs one too. The four demo tables live at the root. The impact shows totals, changed rows and the difference per grouping column.
- 2026-12-23 (`reference-data`): the core reads and checks a CSV once and gives both bindings the same rows, as a job with `rows` instead of SQL; `plain_sql` inserts them, `dbt` loads a seed with every value in quotes, because DuckDB guesses the quote and comment characters. An empty cell is null and the word null is refused (Q-100); ranges hold both ends (Q-101).
- 2026-12-23 (`reference-data`): an impact builds every affected mart twice with the SQL of the working tree, and only the reference data differs (Q-103). In `harness guard` a changed table is reported at its record as RDM-001 instead of `guard/oracle` per file. One human is enough in `enterprise` when one role is needed (Q-102).
- 2026-12-23 (`reference-data`): `inputs` of the verify evidence covers the spec, CSV and contract of every reference table that a migration reads. A migration that reads none keeps its hash.
- 2026-12-23 (owner, `modeling-patterns`): versions of a history start and end at one run time per build, `--run-at` (default now, UTC); dbt gets it through an overridden `duckdb__snapshot_get_time` (Q-097). The goldens of TEL-002 and RET-003 live in test projects (`tests/fixtures/modeling`, `tests/golden/modeling`); the root reference solutions stay with `industry-packs`.
- 2026-12-23 (`modeling-patterns`): the patterns that keep rows come down to two shapes in the core, an upsert and a history, and take `materialization: table` without an `incremental` block (Q-091). Keys and required columns are checked before anything is written, because such a relation cannot be built again.
- 2026-12-23 (`modeling-patterns`): with dbt a history is an ephemeral source, a dbt snapshot `<name>__history` and a table with the contract's columns. A key of several columns becomes one JSON column, because dbt joins the parts with `|` and two keys could share an id. The table is the only record of the history: the snapshot is made again from it before every run, so changing the preferred binding or a run that stopped halfway loses nothing.
- 2026-12-23 (`modeling-patterns`): the harness generates the canonical SQL of a `calendar`; its columns are those of `ref.core.calendar` (Q-098). `:unknown_member` is a reserved SQL parameter (Q-095).
- 2026-12-23 (`semantic-layer`): V8 compares a mart column with a metric fixture at fixture-total level; non-additive metrics only when the mart has one row; rounding widens the tolerance by half a unit per row on both sides (Q-088). V8 needs no build and runs after V1 to V3, also when V4 or V5 failed.
- 2026-12-23 (owner, `semantic-layer`): the `metricflow` binding is native: one semantic model per reference entity, every column a dimension, measures and filters from the canonical metric, MetricFlow aggregates; it runs `dbt parse` and `explain` without dbt-metricflow, and the SQL runs in the sandbox (Q-089). Pack `binding_templates/metricflow/` files are not read.
- 2026-12-23 (`semantic-layer`): the Ossie 0.1.1 export folds filters and rounding into one aggregate expression per metric and lists lost and folded constructs in `unsupported.yaml` (Q-090). A binding that is not installed exits 2 in `harness metrics` and gives a V8 warning.
- 2026-12-23 (`parity`): both sides of a case are collected (bounded by `max_rows`) and compared in memory, so the oracle and the target may live in different engines. With `fail_on_total` a total gets the tolerance of one value of its measure (Q-082).
- 2026-12-23 (`parity`): hints name an Appendix D category, detected from the most specific pattern to the catch-all (grain, binding, time, units_currency, rounding, nulls, reference_data, filters); a legacy bug is never guessed. Appendix D's order stays the order of human checks (Q-083).
- 2026-12-23 (`parity`): `parity.md`, `diffs/*.csv` and finding messages mask classified and personal columns; `summary.json` leaves out the totals of a masked measure (Q-084).
- 2026-12-23 (`parity`): wrong-transform goldens are harness YAML (`replaces`, `expect`), run by `harness.core.parity.wrong` from the tests; no CLI command (Q-085). PAR-004 warns above `max_per_case: 10` accepted differences (Q-086).
- 2026-12-23 (`parity`): a `workbook_snapshot` next to another oracle mode is compared as a separate, non-gating entry per case (Q-087). `legacy_filter` now applies in mode `workbook_snapshot` too, as Q-075 says; mode `emulated` uses the environment's address when it is a DuckDB file.
- 2026-12-22 (`legacy-oracle`): `legacy_filter`, `postfilter` and `legacy_expr` are canonical SQL over the oracle's result columns and run on the reference engine after the answer is collected, in every mode (Q-075). `parity.max_rows` counts before them.
- 2026-12-22 (`legacy-oracle`): the oracle answer is typed by the result set of the bundle and sorted by every column; `oracle run` writes CSV in the golden text format, without a generated header (Q-077).
- 2026-12-22 (`legacy-oracle`): the emulation keeps the T-SQL meanings listed in Q-076 and refuses the rest with exit 2 and the hint to write `emulation.sql`. A procedure without one is emulated only when it is DECLARE/SET plus one SELECT; variables are inlined as casts.
- 2026-12-22 (`legacy-oracle`): a procedure's snapshot answers the first case (Q-078); `live` calls a procedure through the optional connector method `call()` and reads the first result set only (Q-079); LGC-001 does not apply in snapshot modes (Q-081).
- 2026-12-22 (owner, `legacy-oracle`): the oracle layer takes its dialect from `harness.yaml` (`DIALECTS` registry); only T-SQL has corrections, other dialects run `live` and `snapshot` only. The T-SQL corrections live under `harness.core.sql`, the only place SPEC 4.2 allows sqlglot.
- 2026-12-22 (`excel-logic-extraction`): pivot recompute compares at 15 significant digits, the precision Excel keeps for a number; nothing else is tolerated. A pivot that is skipped or compares nothing is exit 1.
- 2026-12-22 (`excel-logic-extraction`): `retire` counts the 180 days back from the newest `last_executed_on` of the usage (Q-074). An unused export stays `migrate` when a linked workbook was saved in that time or does not say when it was saved.
- 2026-12-22 (`excel-logic-extraction`): `column_set_match` compares the columns of the pasted data only, not the formula columns added next to it; the share must be above 0.8, rounded to 2 decimals, and only the best match links.
- 2026-12-22 (`excel-logic-extraction`): the save date of `.xlsx`/`.xlsm` is `dcterms:modified` of `docProps/core.xml` (openpyxl would put today for a missing one); of `.xls`, the summary information of the original. File system times are never read.
- 2026-12-22 (`excel-logic-extraction`): a part that does not parse is listed in the review and the rest of the bundle is kept; a workbook that openpyxl cannot open is bad input (exit 2). VBA detection treats any read error as VBA.
- 2026-12-22 (`excel-logic-extraction`): `harness workbook extract FILE` writes to `build/workbooks` by default; `harness extract` loads the workbook reader (the `excel` extra) only when a scanned workbook reads the object.
- 2026-12-22 (owner, `verify-pipeline`): verify works in a sandbox per migration (`sbx_<id>_*`, from `sandbox` in `harness.yaml`), dropped before each run; `dev_*` is never touched. Pack checks run as ODCS quality rules `{type: custom, engine: harness, implementation: {check, columns, params}}` (Q-059). RET-001 at the root lists `ingestion`, `transforms` and `target` while it stays `inventoried`.
- 2026-12-22 (`verify-pipeline`): V1 to V5 fail fast; V5 fails for every transform not built, with the engine's message when it refuses the SQL (no exit 3); V6 and V7 run on whatever was built (Q-061); a V4 or V5 that runs without being selected passes its failures to the first selected step that needs it. One full binding is a warning in V4 and V5b. Only `error` findings fail V7; a rule without severity is an error (Q-063); `text` rules are noted. V8 to V14 are `skipped` with the owners the problem files give.
- 2026-12-22 (`verify-pipeline`): `implemented` needs `summary.json` with the current inputs hash and V1 to V7 plus V5b passing (Q-060). The inputs hash leaves out sign-off records and the manifest's `status` and `history`. `git_sha` is `0000000` outside Git; a missing version is an error, never made up. G3 reviews `summary.json` and the files its steps list, read from the project being judged; G4, G5 and G6 review `evidence/uat/`, `evidence/shadow/` and `evidence/decommission/` (Q-062). Docs live in `lifecycle.md` (SPEC 23 fixes the page list).
- 2026-12-22 (`standards`): the core catalog lives in the package (`src/harness/core/standards/catalog/`), layer `core`; a project rule file overrides a rule by id in layer `org` or `pack:<name>` (org > pack > core). A project rule with no plugin and no core entry is a configuration error. Rules checked elsewhere (guard, `signoff check`, `lint-imports`, pytest) or owned by a later problem are listed with `checked_by`; NAM-002 is reserved (Q-054). An approved manifest override is not supported; use a waiver (Q-055).
- 2026-12-22 (`standards`): a waiver covers its rule on the same target (artifact id, or `<contract id>#<column>`; a waiver without `#` covers the whole artifact) through its `expires` day. An expired waiver is an error at its line in `waivers.yaml` and hides nothing; an unused one is a warning when the whole project is checked. A finding in a file that is no artifact is waived by its path; DOC-001 by the migration id. A `pack:<name>` layer needs the pack pinned. Waived findings stay in the output with `waived_by`, and in SARIF as level `note` with an accepted external suppression, because GitHub ignores suppressions.
- 2026-12-22 (`standards`): CON-004 asks for a description on every property, not on schema objects. CON-007 asks for `rowCount` plus a key check that allows no duplicate (`mustBe: 0`, `mustBeLessOrEqualTo: 0` or `mustBeLessThan: 1`): `duplicateValues` on the object (`arguments.properties` naming exactly the key) or on the property of a one-column key, or a `type: sql` check that groups by exactly the key columns with `having count(*) > 1`, as in the SPEC 5.1 example. CON-006 asks every mart property for `semanticType`. CON-003 compares roles without case. DOC-001 applies from state `analyzed`. GOV-003 warns after `review_date` and fails 30 days later. NAM-003 accepts a three-letter currency code or the word "currency" in the description.
- 2026-12-22 (`standards`): SQL-001 runs the `sqlfluff` CLI in a subprocess (extra `sqlfluff`, in `dev-all`) with `standards/sql/.sqlfluff`; core never imports it, and a missing CLI exits 3. CON-012 runs in `harness guard` after the label downgrade, like PCK-003; `required` changed either way and `unique` dropped are breaking, and a breaking change with a version that is not `MAJOR.MINOR.PATCH` fails (spec-guardian finding). `standards.yml` checks the example project on a fixed day (2026-12-22) and the whole repository on the real day, and uploads SARIF only for pushes and same-repository pull requests.
- 2026-12-22 (`pack-framework`): glossary (`glossary/terms.yaml`), checks (`checks/<id>.yaml`) and parity profiles (`parity-profiles/<name>.yaml`) use formats owned by the harness, because SPEC 15.1 names only the folders; they are described in `docs/en/writing-a-pack.md` and shown in `docs/examples`. A check is canonical SQL over declared input aliases that returns the violating rows, with at least one passing and one failing example; the tests run every example on DuckDB. A profile holds the defaults of a parity spec; applying it is `parity`'s work.
- 2026-12-22 (`pack-framework`): pins use the caret and tilde ranges that npm and Cargo share, with partial versions and comma-joined comparators; a bare version is refused (Q-052). `packs.lock` holds name, version and sha256 per pack, sorted by name; the hash covers the non-hidden project files of the pack folder, sorted by path, with LF-normalized content.
- 2026-12-22 (`pack-framework`): PCK-001 compares `provides` with the files for metrics, checks, parity profiles and reference contracts, both ways, and `glossary_terms` with the number of terms; `source_systems`, `skills` and `evals` are not compared, because their files have no format yet. PCK-002 counts listed fixtures that exist and asks for a non-empty `edge_cases` (Q-050).
- 2026-12-22 (`pack-framework`): PCK-003 is a guard rule, not a lint rule, because it compares with the base. It runs after the label downgrade, like the sign-off rules, so `oracle-change-approved` cannot lift it. The formula is `type`, `entity`, `measure`, `filters`, `numerator`, `denominator`, `expression`, `window`, `rounding`, `time_dimension`, `grain`, `parameters` (defaults feed the SQL) and `unit` (spec-guardian finding). It runs in `guard.yml` and, as SPEC 19 lists it, in `packs.yml` too (owner's choice, 2026-12-22): there the guard always gets the label, so oracle findings fail only `guard.yml`, which re-runs when the label changes.
- 2026-12-22 (`pack-framework`): `packs/core` is `1.0.0` `stable` with 24 glossary terms, 4 checks and 3 parity profiles drafted by `pack-sme`; the root `harness.yaml` pins `core ^1.0`. The example project's `retail-ecommerce` lists only the slice it ships, and `docs/examples` gains a glossary, a check and a parity profile.
- 2026-12-22 (`signoff`): a solo sign-off counts only when the last commit of the record is signed by a key in `governance/allowed_signers`, checked with `git -c gpg.ssh.allowedSignersFile=`, whatever the local git configuration. The file is judged as committed on the base; changes to it need commits signed by a base-trusted key and the label `oracle-change-approved`, and agents can never edit it.
- 2026-12-22 (`signoff`): SGN-004 judges "synthetic" by location: every connection must resolve, with its secret variables, to `.local/` or loopback, and every environment must use local DuckDB (Q-044).
- 2026-12-22 (`signoff`): one sign-off, `signoffs/G2.yaml`, covers both `ingestion_ready` and `specified`; `ingestion_ready` needs no record of its own (Q-048). G6 for a dropped report uses the lite record.
- 2026-12-22 (`signoff`): when evidence changes, `harness signoff check --apply` marks the record invalidated and moves the migration back to the state before the gate, written `by: harness` with an audit line. The CI guard fails while that step is missing; on a branch it judges records against the base: a record kept from the base may only close conditions and must still count, and a gate cannot be signed again without the step back.
- 2026-12-22 (`signoff`): in `enterprise` a review counts only on a pull request that changes the record, is open or merged, and was approved after the request, and only if the commit it saw holds the same request and the approved evidence (Q-047); break-glass uses GitHub's review times, not the record's `at`. The harness never opens or pushes the pull request; a human does (Q-049).
- 2026-12-22 (`signoff`): this problem covers CODEOWNERS (generated from `roles.yaml`, GOV-004) of criterion 17; GOV-001 went to `access-and-privacy`, GOV-002 and GOV-003 to `standards`, OpenLineage to `catalog-and-lineage`, the MCP ceiling to `agent-runtime`. `governance audit` asks for at least two members per team.
- 2026-12-21 (`transforms`): `harness transform build [<id>...] [--binding B] [--env dev] [--full-refresh]` builds transforms and the ones they read; `harness plan` accepts a transform id. The SPEC names no command; a sentence is proposed. Build writes only to `.local/target.duckdb` and refuses every environment but `dev` and every platform but DuckDB.
- 2026-12-21 (`transforms`): the first transform binding of `harness.yaml` writes to `dev_<schema>`; another binding writes to `sbx_<binding>_<schema>` and reads the same landing, as `ingestion` does. Schemas come from the server of the output contract, else the layer name.
- 2026-12-21 (`transforms`): every transform names its output contract, so its result can be checked (columns, types, required, grain). The schema allows staging and intermediate without one.
- 2026-12-21 (`transforms`): the cursor is an output column of type date or timestamp, and the window filters the result of the whole query (Q-041). Every incremental transform declares `unique_key` (TRF-005); its columns must be required. `merge` keys equal the grain. `append` adds only missing keys from the highest cursor or the start of the lookback (Q-042). `insert_overwrite` deletes by `unique_key` and inserts the window; dbt uses `delete+insert` (Q-040).
- 2026-12-21 (`transforms`): `fact_transaction` keys are required output columns; a `fact_periodic_snapshot` is never appended, and its single date grain column is the period, checked on the built rows (Q-043).
- 2026-12-21 (`transforms`): a binding gets compiled jobs (`core/transform/models.py`) and decides nothing itself. The cast of every column and the incremental window are written once in `bindings/transform/sql_text.py`, shared by both DuckDB bindings, so the conformance suite proves them equal on rendering, not on semantics.
- 2026-12-21 (`transforms`): types are checked before each build level (DESCRIBE of the query); a column outside the typemap's `accept` list stops the build. Builds run one dependency level per binding run, because dbt takes about 8 s to start.
- 2026-12-21 (`transforms`): `harness plan` for a cloud platform chooses the binding with `ready: false` and a `platform-rendering` warning, and exits 0, as the ingestion planner does.
- 2026-12-21 (`transforms`): dbt runs in a subprocess with a filtered environment, an empty temporary HOME, `PYTHON_DOTENV_DISABLED`, `DO_NOT_TRACK` and no usage statistics; its target and logs stay under `build/`.
- 2026-12-21 (`transforms`): the RET-001 contracts drop `harness.metricRef`, `harness.migratedFrom`, `harness.accessPolicy`, `implementsReference` and `columnMap`, whose targets do not exist yet. `in.sales.orders` gives `gross_amount` the physical type `decimal(18,2)`, also in `docs/examples`.
- 2026-12-20 (`ingestion`, owner approved): `harness ingest run <spec> [--binding B]` runs a binding. See D-052. It only writes to `.local/target.duckdb` and refuses every environment but `dev`.
- 2026-12-20 (`ingestion`, owner approved): the L0 comparison of one run lives in `core/ingestion/l0.py`, because criterion 18 needs it and `reconciliation` depends on `ingestion`. Recon specs, partitions, breaks and diagnosis stay in `reconciliation`.
- 2026-12-20 (`ingestion`, owner approved): a platform profile has a key `physical`, which says what `harness.physical` can ask for. See D-052.
- 2026-12-20 (`ingestion`): a binding gets a compiled job (`core/ingestion/models.py`) and decides nothing itself. Names, types, conversion of values, schema evolution and the rows at the watermark follow one rule for all bindings. `dlt` gets copies of `values.py` and `readers.py` next to its pipeline, so the pipeline runs without the harness.
- 2026-12-20 (`ingestion`): meaning of `allow`, `ignore` and `fail` in `schema_evolution` (D-052): see `docs/en/ingestion.md`. A lost column that is required, a key, the cursor or the delete flag always stops the run.
- 2026-12-20 (`ingestion`): the first binding of `harness.yaml` lands in `<schema_prefix><schema>`. Another one, chosen with `--binding`, lands in `sbx_<binding>_<schema>`, so a comparison never touches the real landing.
- 2026-12-20 (`ingestion`): an incremental run reads from the highest landed cursor value on, inclusive, and drops rows that equal landing. A column that the source lost does not count in that comparison. Rows without a cursor value never load from a database, and L0 shows them.
- 2026-12-20 (`ingestion`): landing is the only memory. The `dlt` binding does not use dlt's own cursor and file state, so a dropped table loads again and the two can never disagree.
- 2026-12-20 (`ingestion`): a field that JSON records lack is null, not a lost column, and L0 always compares it. The harness reads all new pages of an API before the load, so a new field on any page follows the policy.
- 2026-12-20 (`ingestion`): L0 takes the highest cursor value of a database before the load, so rows that a binding missed are seen. A time that gains or loses its offset always stops the run. Floats are only rounded by their own inexactness, or to the scale of a `type_overrides` with a warning.
- 2026-12-20 (`ingestion`): `dlt` reads a DuckDB source directly. `duckdb-engine` turns decimals into floats with SQLAlchemy 2.1 (`docs/REFERENCES.md`). Other databases go through `sql_table` and SQLAlchemy.
- 2026-12-20 (`ingestion`): `harness discover` writes facts only, with no description and no team, and never changes a contract. Types of files and APIs are guesses from a sample. `--name` is needed for both.
- 2026-12-20 (`ingestion`): the `deletes` of a profile say what a service can follow: `soft` is a flag in the source, `hard` a row that is gone. So Openflow has `hard`, although it keeps the row with a flag.
- 2026-12-20 (`legacy-sql-extraction`, owner approved): the repository root is a harness project: `harness.yaml`, four `packs/*/pack.yaml` with `status: skeleton` (`core` too, because `harness.yaml` pins it), `inventory/inventory.yaml`, a completed `inventory/plan.yaml` and 8 manifests in state `inventoried`. The bundles are not committed there, because a bundle on `main` is locked; the golden ones are in `tests/golden/bundles/<ID>/`.
- 2026-12-20 (`legacy-sql-extraction`): sqlglot reads procedures wrongly without an error (everything after `IF ... DROP TABLE` became part of the branch). Our own code splits a definition into statements by tokens, and sqlglot only reads single SELECT, INSERT, UPDATE, DELETE and MERGE statements.
- 2026-12-20 (`legacy-sql-extraction`): column types and nullability are inferred by rules that were compared with about 300 answers of SQL Server 2019 (`tests/extraction/server_answers.json`). What has no rule is `unknown` and needs a person.
- 2026-12-20 (`legacy-sql-extraction`): `legacy.upstream` lists the ETL chain and the helpers (SPEC 5.3), at any depth, with the decision `transform` until a person changes it. So RET-003 has `fn_QuarterStart` there.
- 2026-12-20 (`legacy-sql-extraction`): `harness extract` adds `legacy.bundle` to the manifest but changes no state, and refuses any state but `inventoried`. It also copies the SQL of the ETL chain and of the helpers.
- 2026-12-20 (`legacy-sql-extraction`): `inventory.yaml` has `result_sets` (a count), because one result set is one migration. `merge-with:` names an object, because an export has no id yet. Reasons for a review are in `inventory.yaml` and in the command output; the bundle only has the flag.
- 2026-12-20 (`legacy-sql-extraction`): a live scan reads all databases of the server with one connection. `BindingInfo.factory` names the class of a binding, and `core/registry.load` imports it when needed.
- 2026-12-20 (`legacy-sql-extraction`): definitions are stored with LF and without empty lines at both ends, so a script and the server give the same hash.
- 2026-12-20 (`legacy-sql-extraction`): `inventory/plan.yaml` keeps the answers about an object that is not planned any more under `parked`. `plan` refuses to run while a manifest cannot be read, because it could create a second migration for the same object.
- 2026-12-20 (`legacy-sql-extraction`): rows that a CATCH block returns are no result set, and a branch that ends with RETURN excludes the rest. A write through a view counts as a write to its table, or the bundle is `partial` when there are several.
- 2026-12-20 (`legacy-sql-extraction`): golden bundles are written by `HARNESS_WRITE_GOLDEN=1` when missing and never overwritten, like the golden SQL of `canonical-sql`. Hand-written tables in `tests/extraction/estate_table.py` and `estate_shapes.py` check them.
- 2026-12-20 (`legacy-sql-extraction`): `docs/examples/bundle.yaml` said that three columns of RET-001 cannot be null. SQL Server 2019 says they can, so the example changed, with the hashes that depend on it (manifest, evidence, and the sign-offs G3 and G4 of the synthetic example project).
- 2026-12-18 (`legacy-estate`, owner approved): the compose file has only the `legacy` profile; `catalog`, `bi` and `alerts` moved to the problems that use them. Starting SQL Server accepts the EULA of the Developer edition, as the user docs say.
- 2026-12-18 (`legacy-estate`): the generator lives in `demo/`, and `harness demo` runs it as a subprocess, so no tool import enters `src/harness`. Generated workbooks, snapshot, usage and golden files are committed, and a test regenerates and compares them.
- 2026-12-18 (`legacy-estate`): our own code writes the VBA project and the `.xls` file from the Microsoft specifications. `xlwt` is rejected (licence, archived, no saved results). `olefile` is a dev dependency for tests.
- 2026-12-18 (`legacy-estate`): golden answers are in `tests/golden/legacy/<ID>/<case>.{oracle,report}.csv`: what the SQL object returns, and what people read after the workbook logic. The RET-003 snapshot is in `inventory/sources/snapshots/`.
- 2026-12-18 (`legacy-estate`): generated CSV files and workbooks have no `generated by` header (AGENTS.md rule 7), because it would be data. `demo/README.md` lists them, and a test compares them with the generator.
- 2026-12-18 (`legacy-estate`): SQL Server 2019 on Linux cannot load UTF-8 in bulk, so tables with `nvarchar` are loaded with INSERT.
- 2026-12-18 (D-049, owner approved): `vba` in a workbook bundle is an object with a required `detected`. `detected: false` with exports or modules fails, and so do modules without exports. Whether the export files exist and match their hash is checked by PRS-001 since `excel-logic-extraction`.
- 2026-12-18 (`canonical-sql`, catalog for the owner's review): date functions return dates and treat a timestamp as its date; `date_diff` counts day, month, quarter or year boundaries (no week); weeks start on Monday. `/` divides doubles on every platform (the renderer casts the dividend; `round(1.65 / 1.1, 0)` is 1); `greatest`/`least` ignore nulls; `concat` is null when any input is null; `round` is exact for decimals, and on a double a tie may differ between platforms (Q-035).
- 2026-12-18 (`canonical-sql`): the catalog has a `kind` field (`scalar`, `aggregate`, `window`) and typed vector values (`{date: ...}`, `{timestamp: ...}`, `{number: ...}`); SPEC 7.2 lists only the minimum fields.
- 2026-12-18 (`canonical-sql`): canonical SQL syntax is an allowlist of ANSI select nodes; any other node fails NEU-002, so syntax a newer sqlglot reads is refused until reviewed. `any`/`all` subqueries are allowed as ANSI; `||`, `%`, `filter (where)` and `with recursive` are not.
- 2026-12-18 (`canonical-sql`): every canonical SQL rule is NEU-002. Function and type names are read from tokens, because sqlglot rewrites `ifnull`, `iif` and `decimal`. A NEU-002 finding on a line that NEU-001 already reports is dropped.
- 2026-12-18 (`canonical-sql`): overrides are templates kept verbatim (`{0}`, `{1}`, `{args}`); harness steps `sha256_hex` and `monday_of` can be overridden but not called. Casts to logical types use the platform typemap; a canonical `timestamp` is zone-free.
- 2026-12-18 (`canonical-sql`): Fabric maps IANA zone names to Windows names (CLDR 49) inside its override; an unmapped name reaches the warehouse, which rejects it.
- 2026-12-18 (`canonical-sql`): an input without a server for the platform keeps its alias when rendered; `transforms` resolves it.
- 2026-12-18 (`canonical-sql`): shared CLI options live in `harness/cli_common.py`, the SQL commands in `harness/cli_sql.py`.
- 2026-12-17 (`oracle-protection`): gates and entry criteria that nothing can check yet are refused, with the name of the problem that adds the check. Today only `inventoried` to `extracted`, `blocked` and moving back work.
- 2026-12-17 (`oracle-protection`): `ingestion_ready` is behind G2 like `specified`, because SPEC 27.1 names both. `signoff` decides whether one sign-off covers both.
- 2026-12-17 (`oracle-protection`): `harness guard --base` decides from the merge base and ignores build mode. Moving a migration back, a file that takes an approved id, and other approved inputs in the manifest need the label too.
- 2026-12-17 (`oracle-protection`): metric fixtures count as oracles for the guard (principle P4), although Appendix C names only the hook.
- 2026-12-17 (`oracle-protection`): moving back records no `oracle_hash`. Only entering a state from an earlier one approves the oracle, and only if the oracle is still the one approved before.
- 2026-12-17 (`oracle-protection`): `definition_sha256` of a bundle ignores line endings, like `oracle_hash`. `legacy-sql-extraction` must write it that way. `.DS_Store` is not part of the hash, because Git ignores it.
- 2026-12-17 (`oracle-protection`): the CLI treats the caller as an agent when `CLAUDE_CODE_CHILD_SESSION` or `HARNESS_AGENT` is set. This is defense in depth; `signoff` adds a real identity.
- 2026-12-17 (`oracle-protection`): the guard runs in its own workflow `guard.yml`, because it must start again when a label changes. SPEC 19 names `migration-pr.yml`, which a later problem adds.
- 2026-12-17 (`artifact-validation`): the Pydantic models are the source of the harness schemas; `harness schemas write` generates the JSON files and a test fails when they are outdated. ODCS and ODPS use the official schemas as published at their release tags.
- 2026-12-17 (`artifact-validation`): rule ids from the SPEC are used where they exist. Everything else is `V2/syntax`, `V2/schema`, `V2/reference` or `V2/layout`.
- 2026-12-17 (`artifact-validation`): `harness lint <file>` reports on that file but resolves references in the whole project, because the hook after an edit checks one file.
- 2026-12-17 (`artifact-validation`): a file in a managed folder that fits no known place is an error, so a misnamed file is never skipped in silence. Files whose schema belongs to a later problem (also `ops/` and `inventory/`) are listed as `not_checked`.
- 2026-12-17 (`artifact-validation`): `legacy.system` in a manifest must be a connection of `harness.yaml`.
- 2026-12-17 (`artifact-validation`): values of `harness.yaml` are not repeated in messages, because a rejected value may be a password.
- 2026-12-17 (`artifact-validation`): generated recons (`rec.l0.*`, `rec.l1.*`, `rec.l2.*`) have no file. Lint accepts their id when the ingestion spec, staging transform or mart they come from exists.
- 2026-12-17 (owner approved, for `artifact-validation`): `tests/fixtures/examples` becomes a small project in the SPEC 4.1 layout, with merged files split and missing files added. Wrong content in `docs/examples` is fixed too, so both stay in step.
- 2026-12-17 (owner approved, for `artifact-validation`): the landing contract example drops `_dlt_load_id` and `_dlt_id`. Each binding declares its own metadata columns, and V6 ignores exactly the declared ones.
- 2026-12-17 (owner approved, `skeleton`): cap DuckDB at the 1.5 line and keep the `soda` extra declared but outside `dev-all` until `monitoring-and-alerting`. Resolver test on Python 3.12: Soda 3 (`soda-core-duckdb` 3.5.6) forces DuckDB 1.0.0, Soda 4 (`soda-duckdb` 4.35.0) gives 1.5.6, without Soda 2.0.1. Whether Soda 4 still accepts SodaCL is part of Q-017.
- 2026-12-17 (owner approved, `skeleton`): `harness bindings list` shows the target status from SPEC 10 plus `implemented: false` while a binding module is empty.
- 2026-12-17 (`skeleton`): `installed` is null when a binding declares no packages. `require()` refuses a binding that is not implemented.
- 2026-12-17 (`skeleton`): `execute` and `deploy` are separate Protocols (`ExecutableBinding`, `DeployableBinding`), because SPEC 10 calls them optional.
- 2026-12-17 (`skeleton`): extractors register in their own entry-point group `harness.extractors`, because SPEC 4.1 keeps them outside `bindings/`.
- 2026-12-17 (`skeleton`): SPEC 10 entries without a binding name are not registered: platform auto-loaders, platform schedulers, platform API bindings, erasure executors, the privacy scanner and the docs site generator.
- 2026-12-17 (`skeleton`): core and interfaces may not import `harness.agent` or `harness.cli` either, so a tool cannot reach them indirectly.

## Open questions added
- Q-119 (the pattern of the shared transform of TEL-002), Q-120 (what covers a table in V4), from `telco-pack`, each with a default in use; Q-035 (timestamps and `substring` on Databricks) and Q-083 (the hint `time` for a moved period) got additions. SPEC changes to propose: 32 rule 4 (TEL-002 uses `fact_periodic_snapshot`), 5.3 (a decision for a lookup table that reference data replaces).
- Q-111 (parts of a ratio at another grain), Q-112 (the currency field of a metric, answers Q-051), Q-113 (`expect.first`), Q-114 (PAR-003 against a procedure snapshot, with Q-078), Q-115 (hints for ranks and whole numbers), Q-116 (switched-off filters in a bridge), Q-117 (one target product per legacy product), Q-118 (when a mart reads the calendar), from `industry-packs`, each with a default in use. SPEC changes to propose: 15.2 (`currency`, grain of the parts), 5.3 (one snapshot per case), 32 rule 4 (which marts read the calendar).
- Q-104 (`counts` on L2 and L4), Q-105 (overlapping bridge items), Q-106 (who accepts a break), Q-107 (partitions of L0), Q-108 (when a deadline starts again), Q-110 (rounding of doubles), from `reconciliation`, each with a default in use. Q-109 (an acceptance of a break is not signed) is for the owner, before `operations`.
- Q-100 (null in a CSV), Q-101 (both ends of a range), Q-102 (who approves, and when the data owner is added), Q-103 (what "before" means and the check against consumers), from `reference-data`, each with a default in use.
- Q-091 (materialization of patterns that keep rows), Q-092 (validity columns of `snapshot`, version keys), Q-093 (null milestones), Q-094 (bridge weights), Q-095 (`:unknown_member`), Q-096 (detection of TRF-006 and TRF-007), Q-097 (run time of a history), Q-098 (calendar and holidays columns, fiscal year name), Q-099 (histories in V8), from `modeling-patterns`, each with a default in use. Q-043 is answered for weeks (`week_start` of the calendar); Q-080 moves to `industry-packs`.
- Q-088 (V8 at fixture-total level), Q-089 (MetricFlow adaptations, native design), Q-090 (Ossie folding and unsupported constructs), from `semantic-layer`, each with a default in use. Q-004, Q-005 and Q-015 are resolved.
- Q-082 (compare in memory, totals tolerance), Q-083 (hint detection and order), Q-084 (masking), Q-085 (wrong-transform format, V7 goldens judged by rule), Q-086 (PAR-004 cap), Q-087 (workbook snapshot as a separate entry), from `parity`, each with a default in use and a proposed SPEC wording where SPEC is silent.
- Q-075 (where the oracle filters run), Q-076 (T-SQL meanings the emulation keeps), Q-077 (value types and CSV text), Q-078 (which case a procedure snapshot answers), Q-079 (`call()` for procedures, first result set only), Q-080 (criterion 26 "shared transform", for `modeling-patterns`), Q-081 (LGC-001 in snapshot modes), from `legacy-oracle`, each with a default in use. Q-074 is left to a `/change-request` of SPEC 6.1.
- Q-064 (`.xlsb`, owner: reject per D-040; SPEC 5.4.1 wording for a change request), Q-065 (LGC-003 `covers`, owner), Q-066 (presentation refs), Q-067 (manual sheets and `reference_data`), Q-068 (file block of a converted `.xls`), Q-069 (macros off and the sandbox reading), Q-070 (Power Query marker), Q-071 (object-bundle items of PRS-001, `report-layer`), Q-072 (example `link` and logic-item count, answered: the example follows the code), Q-073 (encoding of exported VBA), Q-074 (the day `retire` counts from), from `excel-logic-extraction`, each with a default in use.
- Q-056 (SQL placeholders), Q-057 (Between bounds, answered: exclusive), Q-058 (how library metrics count), Q-059 (pack checks as `custom` rules), Q-060 (what `implemented` needs, answered: a green V1 to V7 run; SPEC 9 wording for the next `/change-request`), Q-061 (V6 and V7 after a failure), Q-062 (evidence folders of G4 to G6), Q-063 (severity default), from `verify-pipeline`, each with a default in use.
- Q-050 (which fixture is the edge case), Q-051 (mixed-currency sums need a metric currency field, for `industry-packs`), Q-052 (bare version pins refused), Q-053 (NAICS titles and UN terms not read at the source), from `pack-framework`, each with a default in use.
- Q-044 (SGN-004 "synthetic" by location), Q-045 (merge with a merge commit so solo signatures survive), Q-046 (how `allowed_signers` is protected), Q-047 (which REST review states count), Q-048 (one G2 for `ingestion_ready` and `specified`), Q-049 (a human opens the sign-off pull request), from `signoff`, each with a default in use.
- Q-040 (meaning of `insert_overwrite` without partitions), Q-041 (cursor on the output, against the SPEC 5.6 example), Q-042 (`append` with `lookback` and `unique_key`), from `transforms`; Q-043 (the period column of a periodic snapshot), to answer in `modeling-patterns`. Each has a default in use and a proposed SPEC sentence.
- Q-037 (what proves that nothing ran for 180 days), Q-038 (permissions of the live scan) and Q-039 (is `inventory/plan.yaml` protected from agents), all from `legacy-sql-extraction` with a default in use. They could become a small change of SPEC 6.1.
- Q-036 (SQL Server on ARM machines): the default stays. The live tests skip on ARM with a reason, and the `legacy-live` CI job runs them on x86-64.
- Q-035 (canonical translations only a live engine settles: Fabric time zones, ClickHouse date_add, date_diff, greatest and round, ClickHouse Float64 to Decimal casts, Databricks month end, BigQuery FORMAT_DATETIME, Snowflake WEEK_START, `to_utc` at clock changes on BigQuery and Fabric, `round` of a double at a tie), to check in `platform-rendering`.
- Q-034 (which mode applies in a Git worktree), to answer in `agent-runtime`.
- Q-032 (Soda Core 4 licence) and Q-033 (oletools licence), both answered by the owner on 2026-12-17. Q-033 is applied (D-049). Q-032 still needs a `/change-request`:
  - before `monitoring-and-alerting`: D-030 and SPEC 10 say SodaCL, but Soda 4 uses contract YAML.

## New problems discovered
- 2026-12-24 (owner, plan of `industry-packs`): `telco-pack` and `marketing-pack`, split from `industry-packs`. `report-layer` and `evals` now depend on both, because they need the marts of all 8 migrations.
- 2026-12-22 (owner's request during `legacy-oracle`): new sources `postgres-mysql-sources`, `oracle-db-source`, `sap-hana-source`, `oracle-otbi-source`, `teradata-source`, `etl-tool-sources`, `bi-tool-sources`; new targets `doris-starrocks-targets`, `open-lakehouse-targets`, `redshift-target`. The source problems need one `/change-request` first ("legacy sources beyond SQL Server": the `legacy.tool` enum of SPEC 5.3, `tsql` in SPEC 6.6, the registry of SPEC 10); the target problems need the platform list of SPEC 10 opened. `legacy-oracle` makes the oracle layer dialect-neutral (owner) so the new sources plug in.
- 2026-12-22 (owner's change request during `pack-framework`, D-053): `functional-packs`, `financial-services-packs`, `healthcare-packs`, `mining-utilities-packs`, `transport-accommodation-packs`, `manufacturing-packs`, `public-sector-packs`, `consumer-media-packs`, each depending on `industry-packs`.

## Known gaps and follow-ups
From `telco-pack`:
- The type `TIMESTAMP_NTZ`, which every canonical `timestamp` becomes on Databricks, is Public Preview in its docs (2026-12-25, Q-035); `platform-rendering` should say so in the platform profile.
- The telco source has only the subscription type of today, so a change of type moves a subscriber in past months of churn too, which the legacy report does not do (Q-119, risk in the analysis of TEL-002).
- The newest day of the daily status, and so the newest month of churn, is provisional until the next load. `orchestration` should run the load after the day is complete.
- `rec.l2.telco.subscriber_daily` does not see the last day missing for a whole subscription type, and no reconciliation compares the last recharge date per day. Parity covers February and June, the control figures April, and a test compares the whole table with the legacy one on the demo data.
From `industry-packs`:
- SPEC 24 criterion 12 for all demo migrations is complete only when MKT has its recons and signed control figures (`marketing-pack`); the three retail and the three telco migrations have L0 to L2 and one L4 each.
- The control figures of RET-002 and RET-003 cover 2026Q1, which no parity case compares. They are synthetic, from the demo estate in Python. No test compares the retail figures with the demo estate; the telco ones have such a test.
- `stock` metrics such as `closing_inventory_units` must not be added up over time, and nothing in a metric says so (Q-111). No metric of the packs does it.
- The bridges of `rec.l2.retail.top_products_months` and `_quarters` name the category GIFT, while the mart reads `ref.retail.gift_category`. When the steward changes that list, both recons need the same change, or they open a break.
- V8 compares totals per fixture (Q-088). Three fixtures of `inventory_turnover` are not compared because their rows do not fit the mart, and RET-001 leaves out the fixture `mixed_tax_rates`. The metric itself runs on every fixture in `harness metrics test`.
- `include_pending` is a parameter of `net_revenue` only. A project that turns it off gets an `average_order_value` whose two parts count different orders.
- `inventory_turnover` of a quarter that is not closed yet takes the missing closing count as 0, as the legacy report does, so its average stock is half of what it will be.
- The retail source has no currency column, so `in.sales.orders` maps the currency of the metrics to the constant VND. The conversion of amounts comes with `marketing-pack` (Q-112).
- The three target outputs share one data product because `harness.replacedBy` holds one id (Q-117).
From `reconciliation`:
- The break store is outside Git, so CI does not see it. A critical break blocks a gate only on the machine that has the store.
- `orchestration`: recon nodes in pipelines and `schedule` of a recon spec are not run. `monitoring-and-alerting`: nobody is told about an overdue break; `breaks list` shows it.
- An acceptance of a break is neither signed nor in Git (Q-109). The store also keeps an unkeyed hash of masked values, so somebody who can read the file could guess small ones.
- L1 reads a quarantine table when there is one; no staging transform writes one yet.
- L0 reads the source whole, twice when rows are missing. Page counts of APIs are not compared (from `ingestion`).
- `ingest run` keeps the rows it landed when L0 fails.
- `governance/policies/change.yaml` has no freeze windows; the owner adds them, and `operations` will read them.

From `reference-data`:
- The `valid_from` dates of the four demo tables come from no legacy source; the owner accepted them because they cover all demo data.
- CI has no landing data, so the guard cannot compute the totals of an approval again. It checks the hashes, the signature or review, the list of marts, and that the record does not deny a move behind a control figure. In `solo`, `approve` computes the impact again; in `enterprise` nothing does, so reviewers run `harness refdata impact` themselves.
- An approval record holds no values of groups, because they could name customers. Only `build/refdata/<id>/impact.md` has them.
- Conditions of a reference data approval stay in the record, but no command closes or enforces them.
- When the old data no longer fit the current SQL, the before side is built from the whole base project, so other changes of the branch are in the difference. The report says so.
- The `dbt` binding does not quote column names in a model contract, so a column named by a reserved word such as `at` fails there and builds with `plain_sql`. Found here, there since `transforms`.

From `modeling-patterns`:
- 2026-12-23: the owner reviewed the reference tables `ref.telco.recharge_channel_map`, `ref.telco.test_sim_prefix`, `ref.marketing.fx_rate_monthly` and `ref.retail.gift_category` and accepted them as they are: the `valid_from` dates; one USD rate per month with `rate_type` as a note outside the key; `KIOSK9` and `GW-TEST` without a row, so reports count them as OTHER. The draft markers are removed.
- 2026-12-23: the owner reviewed the `calendar` and `holidays` reference contracts (core 1.2.0) and accepted the four choices: a fiscal year is named by the year in which it ends; Saturday and Sunday are the weekend, and there is no working-day column; twelve whole fiscal months only (no 4-4-5 weeks); one holiday list per calendar. The draft markers are removed, `packs.lock` and the root RET-001 evidence are regenerated.
- New goldens `tests/golden/modeling/tel002_subscriber_status_history.csv` (6 loads) and `ret003_inventory_snapshot.csv` (stores 3, 6 and 9; the test compares every store), computed by `modeling_goldens.py` from the estate.
- Histories run on DuckDB only; `platform-rendering` brings other platforms.
- A run that changes nothing leaves no time in the history, so an earlier `--run-at` after it is accepted; `strategy: timestamp` does not check the order of runs (Q-097).
- TRF-006 does not see a dimension that is derived inside the SQL of a fact (Q-096).
- A value that overflows the contract's type in a pattern that keeps rows stops the run with exit 3, not 1, because the connector cannot tell bad data from a broken engine. Nothing is written.
- Incremental transforms do not check required columns before they write; the check after the build reports them.

From `semantic-layer`:
- 2026-12-23: the owner reviewed the six `packs/core` metrics, the `transactions` reference contract and the 19 fixtures and kept all six (the plan said four); the draft markers are removed and `packs.lock` is regenerated.
- No test runs V8 and V9 together with V8 active; the example project has no V9 oracle.
- MetricFlow runs on DuckDB only (`platform-rendering`); the example template `binding_templates/metricflow/orders.yml` (a copy of `docs/examples`) is not read and its header still says the syntax is unverified.
- V8 findings carry no Appendix D category (Q-085); an error that cancels out across mart dimensions goes unseen (Q-088).
- The `columnMap` keys are still not checked against the reference entity's columns (D-054); `cube` stays a stub.

From `parity`:
- The aggregate/bucket-hash mode for large reports (stretch) is not built; `max_rows` bounds every case.
- RET-001's untrimmed-region quirk is caught by V7 (`mart_rev_region_valid`), because the profile's `trim_strings` hides it from parity (Q-085).
- The root RET-001 evidence is committed while RET-001 stays `inventoried`; its `legacy.oracle` and `parity` block wait for the owner's review. Re-run `harness verify RET-001` when tool versions change.
- Pushing `legacy_filter` into the legacy SQL is still not done (Q-075).

From `legacy-oracle`:
- `live` = `emulated` ran green once on this machine (x86-64); the `legacy-live` CI job has not run yet (first push).
- The case-insensitive collation and the trailing-space comparison of SQL Server are not emulated, and division by zero gives null instead of error 8134 (Q-076).
- `parity.max_rows` bounds the answer before `legacy_filter` runs, so a view larger than that cannot be filtered down; pushing the filter into the legacy SQL is left to `parity` (Q-075). (Still open after `parity`.)
- A procedure's snapshot answers only its first case (Q-078), and `live`/`emulated` read only the first result set (Q-079).
- The 8 migrations at the root stay `inventoried` with no `legacy.oracle` or `parity.cases`; the tests build their own project. WVR-0002 (CON-010 on the root mart) and the dropped `evals` references are still open.
- The TEL-002 upstream transform itself is built by `modeling-patterns` (Q-080).

From `excel-logic-extraction`:
- The example fixture `evidence/summary.json` of RET-001 keeps the `specified` oracle hash it was verified with; the manifest records the new one after the owner's Q-072 change. G3 binds the summary by hash, so it is not rewritten.
- PRS-001 enumerates workbook items only; result-set columns, sorting and totals of the object bundle wait for `report-layer` (Q-071).
- The goldens were written with LibreOffice 26.2; CI installs 24.2. The MKT-001 golden must be confirmed by the first CI run (`HARNESS_REQUIRE_SOFFICE=1` makes a missing LibreOffice fail there).
- Wrong transforms named in `covers` are not run yet (`parity`). (Done by `parity` for RET-001.)
- SPEC 5.4.1 still says `.xlsb` is converted (Q-064, change request).

From `verify-pipeline`:
- No shipped contract uses a pack-check rule: the fixture and `evals/reference` mart contracts are oracle-hashed, and the root contracts must equal them. The format is shown in the docs and the tests.
- `hashes.rendered` covers the transform renders only; ingestion renders are not hashed yet.
- No step lists `artifacts` yet, so G3 reviews `summary.json` only; `parity` and `reconciliation` must list their `evidence/...` files. (Solved: V9 lists `parity.md` and the diffs, V13 lists `recon.md`.)
- The root `migrations/RET-001-…/evidence/summary.json` is not committed: it changes with every run and RET-001 is still `inventoried`. (Committed by `parity`, owner's decision 2026-12-23.)
- SPEC ties persona tests (V10) to access policies, but the problem files give V10 to V12 to `agent-runtime`; verify follows the problem files. Worth a look at the next `/change-request`. V13 now belongs to `reconciliation`, as SPEC says (owner, 2026-12-23).
- The full verify of RET-001 takes about 30 s (plain_sql) and the heavy verify tests about 4 minutes; they run in their own CI part.

From `pack-framework`:
- 2026-12-22: the owner reviewed the 10 files of `packs/core` (README EN/VI, glossary, 4 checks, 3 profiles); the draft headers are removed and `packs.lock` is regenerated.
- `semantic-layer`: reference contracts of packs are listed as `not_checked`; they need a format and a check that metric fixtures and `harness.columnMap` match their columns. Running fixtures through both semantic bindings in `packs.yml` also comes there. (Done by `semantic-layer`: reference contracts are checked as ODCS 3.2.0 and `packs.yml` runs `harness metrics test --all`; checking fixtures and `columnMap` against their columns is still open.)
- `parity`: applying parity profiles to the parity spec of a manifest. (V7 runs pack checks since `verify-pipeline`; profiles are applied since `parity`.)
- PCK-003 follows a metric by its path; moving a metric file and changing its formula in one branch is not caught.
- PCK-003 counts `parameters` as formula, so adding an optional parameter whose default keeps the result also needs a major version.
- `semantic-layer`: the keys of `harness.columnMap` are not checked against the columns of the reference entity (D-054); this needs the reference-contract format.
- For the next `/change-request` (owner, 2026-12-22): SPEC 15.4.1 says group names come from ISIC and NAICS section titles, but "consumer goods" is no section title and "information" is one only in ISIC Rev. 4 and NAICS (Rev. 5 splits it); D-053 repeats the claim. The slugs `financial-services-packs`, `healthcare-packs`, `public-sector-packs` and `consumer-media-packs` no longer match the group names; decide whether to rename them before they are started.
- `packs.lock`: in a pack that is a Git repository of its own, files that only its own `.gitignore` ignores still count, because the project's Git does not look inside it. When Git cannot run, every non-hidden file counts, without a warning.

From `standards`:
- The repository root passes `harness standards check .` with two owner-approved waivers that expire on 2027-03-31: WVR-0002 for CON-010 on the root mart (`legacy-oracle` adds `harness.migratedFrom`) and WVR-0001 for NAM-003 on `land.sales.sales_order.order_date`. `standards.yml` checks the root on the real day, so CI fails from 2027-04-01 unless they are fixed or renewed.
- `agent-runtime` adds the MCP tools `get_standards` and `check_standards`. (V1 calls `check_standards` since `verify-pipeline`.)
- Rules assigned to later problems (catalog `checked_by`): REC-001, REC-003, SEC-001, NEU-004, PHY-001, GOV-001, PRV-001, TRF-006, TRF-007, RDM-001, DLV-001, PRS-001, LGC-001..003, RPT-002, PAR-004. NAM-002 waits for Q-054.
- SQL-001 needs the `sqlfluff` extra; the canonical SQL style allows implicit indents and excludes ST06.
- The SARIF test checks the structure verified in `docs/REFERENCES.md`, not the OASIS JSON Schema, which is not vendored.
- The "Solved when" check of the example project passes through 2027-03-31, when WVR-0001 expires; CI pins `--today 2026-12-22`.

From `signoff`:
- The owner must add a static rule for `governance/allowed_signers` to the project's shell hooks, before their build-mode exit (Q-046). Agents cannot edit hooks; until then `harness guard --hook` and the CI guard block it.
- `monitoring-and-alerting`: notify owners of `signoff_invalidated` and `state_regressed`. `access-and-privacy`: assign retention classes to evidence, records and the audit log.
- G3 to G6 records are written and judged, but those gates still stop at `PENDING` (`parity` and the other owners of V8 to V14, `uat-and-environments`, `operations`). Each gate has its own evidence subset since `verify-pipeline` (Q-062); whether a new file in a passed gate's folder steps back is still open.
- `enterprise` needs `GITHUB_TOKEN` and the full history in the guard job; closing a condition is not tied to a forge review (`close` checks only the name).
- Signatures: only SSH sign-off keys count; every Git verifier is pinned and the commit object must carry an SSH signature. Local verdicts still find `ssh-keygen` through the user's `PATH`; CI, whose `PATH` does not come from the branch, is the authority.

From `transforms`:
- `platform-rendering`: only DuckDB is rendered. Neither binding reads `physical`, so the conformance proof that it keeps the rows is trivial on DuckDB. Landing contracts have no server for Snowflake, BigQuery and ClickHouse.
- `harness plan <transform>` plans that transform only, not the transforms it reads; a mart can plan on a platform where its staging cannot.
- `core/transform/run.py` checks types and outputs with DuckDB SQL (`describe`, `filter`, `date_trunc`) through the connector, because the build runs only on the reference engine. Another engine needs these checks behind the connector.
- `harness transform build` still writes the preferred binding to `dev_*`; `harness verify` uses `sbx_<id>_*` through job prefixes and drops them itself. `ExecContext.sandbox` is not used by the bindings, and the profile's `cleanup: drop schema sbx_{id_lower}` does not remove `sbx_<id>_<binding>_*` schemas.
- `evals`: the RET-001 reference has identical copies at the project root until worktrees hide `evals/`; `semantic-layer`, `legacy-oracle` and `access-and-privacy` must add the dropped references to both copies through a human-approved change.
- `harness export --layer transform`, `sqlmesh` and `mode: streaming` are not built.
- dbt needs about 8 s per run; the transform conformance suite takes about 90 s on 16 cores, and runs in two CI parts.

From `ingestion`:
- `platform-rendering`: native bindings are chosen by `harness plan`, but none can be rendered. Their `maturity` is `unknown` in the profiles where no page gave a status (Q-006). `harness.physical` is checked and not rendered. The Fabric profile describes the Warehouse, not the Lakehouse.
- L0 reads both sides whole after every run, and a run that fails L0 has already landed its rows. (Partitions and breaks solved by `reconciliation`; page counts of APIs are still missing.)
- An API whose filter means "later than" never returns a record that arrives late with exactly the last time. The demo API works like this. L0 shows the gap.
- Not supported by any binding that runs here: `cdc`, `deletes: hard`, `scd2`, `xlsx`, SFTP, object storage, `archive_after_load`, and `stream` and `saas` sources. `harness plan` says so.
- `dlt` only runs against DuckDB here. Its other destinations are accepted by `harness plan`, but nobody has run them.
- CI has no SQL Server, so the SQLAlchemy way is tested with SQLite there. PostgreSQL, Oracle and MySQL were never tried.
- `docs-and-ci`: the ingestion tests start about 400 processes and take minutes. CI splits them over jobs.

From `legacy-sql-extraction`:
- `excel-logic-extraction`: `retire` does not look at workbooks yet, so its reason says so. `--workbooks`, the link from a workbook to its object, and `workbook_logic_items` in the complexity are missing. (Solved by `excel-logic-extraction`.)
- `legacy-oracle`: CI has no SQL Server, so `tests/extraction/test_live_scan.py` is skipped there. It uses the `sqlcmd` of the container. (`legacy-oracle` runs it in the `legacy-live` job, where it fails instead of skipping.) The `sqlalchemy` connector itself ran once by hand against SQL Server 2019 with ODBC driver 18.5 (see the problem log).
- `pack-framework`: the id prefixes RET, TEL and MKT are in `core/inventory/plan.py`; they belong to the packs. (D-053 adds `id_prefix` to `pack.yaml`; implemented in `pack-framework`.)
- `legacy-oracle`: `core/connect.py` always opens a legacy server with the `sqlalchemy` connector. `harness.yaml` chooses connectors per target platform only, so there is no setting for the legacy side yet. (Still so: `harness oracle run --connection` picks another connection, not another connector.)
- SQL Server 2017 was not tried, only 2019.
- Triggers and synonyms are only warned about. A synonym is not resolved to its table, and the effects of a trigger are not part of the lineage.
- `harness extract` removes only files that the last bundle names. A helper that only an ETL procedure used may stay in `legacy/` after a change, and so may the copy of an object that was dropped from the source.
- `INSERT ... SELECT ... FROM (MERGE ... OUTPUT)`, `OPENROWSET(BULK ...)`, `WITH XMLNAMESPACES` and `CHANGETABLE` are not followed, so the bundle is `partial`.
- The approaches that the stub extractors print are plans. Nobody checked them against the documentation of those tools.

From `legacy-estate`:
- `legacy-oracle`: no CI job runs SQL Server yet. `tests/estate/test_sqlserver.py` is skipped, with a reason, when the image is not there. So a green CI does not prove what the T-SQL computes; the static tests only check its structure. (`legacy-oracle` adds the `legacy-live` job; it has not run in CI yet, but the same tests passed locally.)
- No test opens a workbook in LibreOffice or Excel. LibreOffice was used by hand.

From `canonical-sql`:
- `platform-rendering`: golden files only show that each platform's SQL compiles as reviewed; none has run on a live engine yet (Q-035).
- Fabric: an IANA zone missing from the override's map reaches the warehouse, which rejects it when the query runs, not at `harness sql check`.
- `transforms`: an input without a server for the platform keeps its alias when rendered; the binding resolves it. Parameters other than `:business_timezone` are not substituted yet.
- `surrogate_key` prints integers and text the same on every platform; other types may print differently, so the catalog advises against them.

From `oracle-protection`, still open:
- On GitHub, the ruleset `protect-main` requires the `guard` and `checks` status checks on an up-to-date branch and blocks force pushes and deletion; it is enforced since the repository became public (D-048). A pull request can still change the guard or its workflow itself, so only a review of `.github/` and `src/harness/core/` stops that.
- Appendix C lists "hash" for `inventory/sources/**`, but `oracle_hash` (SPEC 9, D-046) does not cover it. The guard and the hook do. Proposed: remove "hash" from that row with the next `/change-request`.

From `oracle-protection`, for later problems:
- `signoff`: a step forward that was written by hand, without a sign-off, is not detected. Evidence is protected only by the hook until sign-offs bind it by hash. (Solved by `signoff`.)
- `docs-and-ci`: no workflow runs `harness lint` on the project yet, so in CI only the guard protects oracles. A scaffolded migration passes lint since D-050.
- `legacy-sql-extraction`: "lineage computed" for `extracted` is not checked. Extracting a merged legacy object again needs the label.
- Pull requests that change `governance/`, `reference_data/` or metric fixtures already on `main` need the label.

From `artifact-validation`, SPEC texts that need a decision (`/change-request`):
- SPEC 5.4.1 converts `.xlsb` files if found, but D-040 rejects them. Owner decision (2026-12-22): follow D-040 and reject them; the SPEC text waits for a change request (Q-064).
- `harness.columnMap` holds a column name or a constant, and nothing tells them apart, so lint cannot find a misspelled column. Decided by D-054 (2026-12-22): a constant is `{const: <value>}`, a plain string is always a column of the contract; lint checks the columns (implemented in `pack-framework`).
- `group:...` names are declared nowhere, so lint only checks their format. Decide before `access-and-privacy`.
- The SPEC describes the classification, access, residency, purposes, change and retention policies only briefly, so their schemas are minimal. `standards/standards.yaml` holds only `version` and `name` (the org rule-set version for evidence, SPEC 5.10).

From `artifact-validation`, for later problems:
- `report-layer`: `replaces` in a report spec is not resolved to a workbook.
- `pack-framework`: `provides` in `pack.yaml` is not compared with the files of the pack. References to reference entities and parity profiles resolve through `provides` only. (Solved by `pack-framework`: PCK-001 compares them both ways.)
- `provided_at` in the control figure example has the offset +07:00, against D-038. It is an oracle that the business writes, and nothing computes with the time, so `reconciliation` left it. A change of the example needs the owner.
- `monitoring-and-alerting`: argument names of ODCS `library` checks are not validated, and custom quality engines in a contract could carry tool syntax.
- `${VAR}` in `harness.yaml` only works in free text values, not in fields with a fixed list or a number.

From `skeleton`:
- Protocols for run-time layers (monitoring, alerting, approvals, break store) only have the common methods. Their own problems add the rest.
- The `dbt` binding counts as installed when `dbt-core` is present, even without `dbt-duckdb`.
- `detect-secrets` reports names such as `secret_ref` in the examples; they are in `.secrets.baseline` and are not secrets.

From the kickoff review (2026-12-17), still open:
- Before `signoff`: commits are SSH-signed by default on this machine, so agent commits may carry the owner's signature; a solo sign-off needs a separate key. Evidence hashes need normalized content.
- Before `legacy-oracle`: a postfilter predicate cannot express TEL-003 (time shift before grouping), MKT-002 (dedupe) or MKT-001 (FX lookup). RET-003 is snapshot-only, yet `live` = `emulated` is required for all 8. DuckDB returns DOUBLE for decimal division. (Settled by the owner: the oracle tests filter rows only and leave the rest to `parity` and `report-layer`; RET-003 also has an emulation; values are typed by the bundle.)
- Problem graph: cycles `industry-packs` / `agent-runtime` (V10 to V12) and `signoff` / `agent-runtime` (criterion 17); `ingestion` and everything after it do not reach `artifact-validation`; connectors and their conformance suite have no owner.

## Session log
<!-- newest first: date, problem, what changed, what is next -->
- 2026-12-25, `telco-pack`: `telco` 1.0.0 with 18 metrics, TEL-001 to TEL-003 `implemented` with signed G1 and G2, V8 active, L0 to L2 and L4 for all three, eight wrong transforms, the daily status that replaces `usp_LoadSubscriberDaily`, V4 for replaced tables, Q-119 and Q-120. spec-guardian passed with follow-ups; all fixed with tests or recorded. Full suite after the signatures: 10001 passed, 2 skipped, live SQL Server tests included. The last CI part is split in five after it ran into its time limit. The owner approved the pack, signed and marked it solved. Next: `/next-problem`.
- 2026-12-24, `industry-packs`: `retail-ecommerce` 1.0.0 with 18 metrics, RET-001 to RET-003 `implemented` with signed G1 and G2, V8 active, L0 to L2 and L4 for all three, five new wrong transforms, Q-111 to Q-118. spec-guardian blocked once, then passed with follow-ups; all fixed with tests or recorded. Full suite after the signatures: 9375 passed, 2 skipped and 3 failed; the 3 compared the run time of V8 and pass since that is left out. The live SQL Server tests are part of it. The owner approved the pack, signed and marked it solved. Next: `/next-problem`.
- 2026-12-24, `reconciliation`: recon engine for L0, L1, L2 and L4 with generated specs, bridges and signed control figures, `file` break store, `harness recon` and `harness breaks`, V13, `ingestion_ready`, gate block by critical breaks, `guard/override`, REC-001 and REC-003, root L2 of RET-001, Q-104 to Q-110. spec-guardian blocked once (dates and empty sides were green, one bad recon lost the breaks of the run), then passed with follow-ups; all fixed with tests or recorded (Q-109). Full suite 8981 passed, 2 skipped, live tests included. The owner marked it solved. Next: `/next-problem`.
- 2026-12-23, `reference-data`: loading in both bindings, RDM-001, `harness refdata impact|request|approve|status`, the steward's approval in `harness guard`, four draft demo tables, Q-100 to Q-103. spec-guardian blocked once (two tables of one name, a table moved to another domain, a draft edited before the approval, group numbers above 100,000 values, a transform in place of a reference table); all nine findings are fixed with a test each. The owner reviewed the four tables, signed their approvals and marked the problem solved.
- 2026-12-23, `modeling-patterns`: every SPEC 32 pattern in `plain_sql` and `dbt`, `--run-at`, `:unknown_member`, TRF-006 and TRF-007, core pack 1.2.0 with draft calendar and holidays contracts, TEL-002 and RET-003 goldens, Q-091 to Q-099. spec-guardian blocked once (a change of the preferred binding lost a history; keys checked before the cast; a run that stopped halfway), then passed with follow-ups; all fixed with tests or recorded. Full suite 8404 passed, 2 skipped; after the last small dbt fix the transform, verify and related unit tests ran again, all green. The owner reviewed the calendar and holidays contracts and marked it solved. Next: `/next-problem`.
- 2026-12-23, `semantic-layer`: metric compiler and fixture runner in `harness.core.semantic`, `harness metrics test|render`, bindings `sql_views`, native `metricflow` and render-only `ossie` 0.1.1, V8 in `harness verify`, `packs/core` 1.1.0 with six draft metrics, reference contracts checked as ODCS 3.2.0, semantic bindings in the profiles. spec-guardian passed with follow-ups; the owner chose native MetricFlow; the findings are fixed with tests or recorded (Q-088 to Q-090). The owner reviewed the core metrics, kept all six and marked it solved. Next: `/next-problem`.
- 2026-12-23, `parity`: parity engine in `harness.core.parity`, V9 in `harness verify` (also against a non-gating workbook snapshot), PAR-004, 7 RET-001 wrong-transform goldens with a runner, root RET-001 extracted with `legacy.oracle`, `parity` and committed evidence (still `inventoried`). spec-guardian blocked once (`--steps V9` false green, exit 2 without a `parity` block, no workbook snapshot comparison) plus minors; all fixed with tests and Q-082 to Q-087. Coverage of `harness.core.parity` 93%. Full suite 7525 passed, 2 skipped (live tests not run). The owner reviewed the root oracle data and parity block and marked it solved. Next: `/next-problem`.
- 2026-12-22, `legacy-oracle`: oracle runner with four modes, canonical SQL filters on the reference engine, T-SQL emulation under `harness.core.sql`, `harness oracle run`, connector `call()`, LGC-001 and LGC-002, CI job `legacy-live`, emulations of RET-002, RET-003 and TEL-002; root plan regenerated. spec-guardian blocked on the live test not having run; majors and minors fixed with tests or recorded as Q-075 to Q-081. Live tests green on this machine (53 passed, `live` = `emulated` for all 16 cases); full suite 7289 passed, 54 skipped. The owner accepted the emulations and marked it solved. Next: `/next-problem`.
- 2026-12-22, `excel-logic-extraction`: `excel_workbook` extractor, workbook linking in `inventory scan --workbooks`, workbook bundles in `harness extract`, `harness workbook extract|recompute`, PRS-001 and LGC-003; goldens for the 8 workbooks; CI part `tests/workbooks` with LibreOffice. spec-guardian passed with follow-ups; majors and minors fixed with tests or recorded as Q-067 to Q-074. Full suite 7087 passed, 37 skipped. The owner had the example aligned with the code (Q-072, new `oracle_hash` in the example manifests) and marked it solved. Next: `/next-problem`.
- 2026-12-22, `verify-pipeline`: `harness verify` V1 to V7 and V5b in a sandbox per migration, with `summary.json` evidence; pack checks as ODCS `custom` rules with lint; `implemented` needs a green V1 to V7 run on the current inputs; G3 to G6 review their own evidence. spec-guardian blocked once (unbuilt mart passed V5, SQL errors ended in exit 3) plus majors (what `implemented` needs, the inputs hash, G3 at an older commit, `text` rules, null keys); all fixed with tests and Q-056 to Q-063. The re-review passed with follow-ups (a crash on a hidden landing failure, engine errors versus infrastructure, versions checked first), fixed. The owner kept exclusive Between bounds (Q-057) and a green V1 to V7 run for `implemented` (Q-060), and marked it solved. Next: `/next-problem`.
- 2026-12-22, `pack-framework`: resolver, `packs.lock` and `harness packs list|lock`; harness formats for glossary, checks and parity profiles; PCK-001 and PCK-002 in lint, PCK-003 in the guard and `packs.yml`; `packs/core` 1.0.0 stable, reviewed by the owner; the example project trimmed to the slice it ships. Owner's change request: D-053 (25 functional and industry packs in 8 groups, clean-room sources, `id_prefix`, eight new problems) and D-054 (`columnMap` constants), implemented. spec-guardian passed with follow-ups twice; all code findings fixed with tests, Q-050 to Q-053. Full suite 6238 passed, 37 skipped. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-22, `signoff`: sign-off records, the `solo` sign-off key and the `enterprise` GitHub binding; `state set` opens G1 and G2 with a valid record; the CI guard judges records against the base; CODEOWNERS generated from `roles.yaml`; root governance declared `solo` with the owner's sign-off key. spec-guardian blocked four times (records not judged in CI, reviews not tied to the record's pull request and commit, edits to kept records, faked verifiers, dropped or deleted evidence) and then passed with follow-ups (a solo record brought back by a merge, fixed; per-gate evidence handed to `verify-pipeline` and `uat-and-environments`); all fixed with tests and Q-044 to Q-049. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-21, `transforms`: problem split (new `modeling-patterns` and `reference-data`); `harness transform build` and `harness plan <transform>`; `plain_sql` and `dbt` bindings on DuckDB with contract checks, three incremental strategies and level-by-level builds; RET-001 contracts, transforms and the reference in `evals/reference/RET-001/`; 224 transform tests. spec-guardian blocked on missing records, the cursor, `append` and pattern semantics; fixed with tests, Q-041 to Q-043 and the entries above; the fixes were not reviewed again. Marked solved by the owner. Next: `/coverage-check`, then `/next-problem`.
- 2026-12-20, `ingestion`: `harness discover`, `harness plan` and `harness ingest run`; `sql_copy`, `file_copy`, `http_copy` and `dlt` with equal results; L0 of one run; contracts and specs for the three demo sources. spec-guardian: blocked, then pass with follow-ups; findings fixed with a test or recorded above, but the fixes of the second review were not reviewed again. D-052 adds `physical` to the platform profiles and the meaning of `schema_evolution` to SPEC 5.5. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-20, change request: D-051 puts the physical design of a landing contract into the custom property `harness.physical` (SPEC 31, Appendix A), because ODCS allows no other keys. `harness lint` checks its columns and refuses the ODCS partition fields there. Next: `/solve ingestion`.
- 2026-12-20, `legacy-sql-extraction`: `harness inventory scan|plan` and `harness extract`, from scripts and from a running server; golden bundles for all 8 reports; the repository root is a harness project. spec-guardian: blocked twice, then pass with follow-ups; all findings fixed with a test or recorded above. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-20, change request: D-050 names the state from which each manifest field is required (SPEC 5.3, 6.1, 9), so a new migration passes `harness lint`. `harness state set` refuses a state while a field is missing. `legacy-sql-extraction` now also covers `inventory/plan.yaml` and its schema. Next: `/solve legacy-sql-extraction`.
- 2026-12-18, `legacy-estate`: synthetic estate in `demo/` (three databases, 14 T-SQL objects, 8 workbooks, file drops, API, golden answers) and `harness demo setup|reset|mutate`. spec-guardian: pass with follow-ups; all 11 findings fixed with a test or recorded above. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-18, hook hardening (follow-up from `oracle-protection`): the owner changed `protect-paths.sh` to judge a link outside the project by its real target, and set `"onFailure": "block"` on both PreToolUse hooks (needs Claude Code 2.1.295 or later). Tests in `tests/hooks`. Next: `/next-problem`.
- 2026-12-18, change request: D-048 makes the repository public, so that the ruleset `protect-main` on `main` is enforced (amends D-037 and D-041; SPEC 22). Q-011 updated. Next: `/next-problem`.
- 2026-12-18, `canonical-sql`: `harness.core.sql` checks canonical SQL (NEU-002, also in `harness lint`) and renders it for six platforms; `harness sql check|render`; catalog of 31 functions with vectors on DuckDB; golden SQL per vector for five platforms; user docs. spec-guardian blocked twice: first on unchecked syntax, `/` semantics, golden coverage, silent rendering and missing docs; then on `timestamp with time zone` casts and `at time zone`; the third review passed with four minor follow-ups. All fixed with tests; `round` of doubles and `to_utc` at clock changes are documented as platform-dependent (Q-035). Catalog reviewed and marked solved by the owner. Next: `/next-problem`.
- 2026-12-18, change request: D-047 declares the business timezone on the mart contract (`harness.businessTimezone`), adds `business.timezone` to `harness.yaml` and `to_utc` to the catalog. The RET-001 example now stores UTC and converts with `to_utc` and `to_local`; its `specified` hash and the dependent evidence and sign-off hashes were refreshed. Next: `/solve canonical-sql`.
- 2026-12-17, `oracle-protection`: D-046 defines `oracle_hash`; `harness guard`, `harness state`, rule `V2/oracle`, the guard workflow and hook protocol tests. spec-guardian: first blocked on two ways around the guard; every finding of both reviews is fixed with a test or recorded above. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-17, `artifact-validation`: models and schemas of all artifacts, corrected examples, `harness lint`. spec-guardian: pass with follow-ups; findings fixed or recorded above. Marked solved by the owner. Next: `/next-problem`.
- 2026-12-17, change request: D-044 aligns contract, manifest and config fields with the examples. Next: `/solve artifact-validation`.
- 2026-12-17, `skeleton`: package, CLI, registry of 86 bindings and extractors, neutrality contract, CI, layout and docs stubs. spec-guardian: pass with follow-ups, all ten findings fixed or recorded above. Marked solved by the owner. Next: the `/change-request` and questions listed for `artifact-validation`.
- 2026-12-17, kickoff: kit reviewed, `skeleton` plan approved. Next: `/solve skeleton`.
