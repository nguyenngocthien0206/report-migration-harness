---
name: author-mart-transform
description: Write the transform spec and canonical SQL of the mart that replaces a legacy report. Use when a migration is specified and its mart transform is missing or has to change.
---

# Author the mart transform

The target contract and the parity block are approved. Your SQL has to fit them, not the other way round.

## Before you write
1. `get_migration_context`: target contract, inputs, parity cases.
2. `get_contract` for the target and for each input in `target.inputs`. Note grain, time zone, units, codes.
3. "Business rules" in `analysis.md`: each rule becomes a line of SQL that you can point at.
4. `get_metric` for each `harness.metricRef` of the target: your number has to follow its rule.
5. `get_standards` for `transform`, and a mart in `transforms/mart/` for the form.

## Write
1. `transforms/mart/<domain>/<name>.transform.yaml` with `id`, `layer: mart`, `pattern`, `description`,
   `output.contract`, `inputs` (alias to contract id), `sql`, `materialization`, `grain`, `owner`.
   `docs/en/transforms.md` lists the patterns. Read only what stands in `target.inputs`.
   One row per period and dimension is a `fact_periodic_snapshot` with `snapshot_period`, not a `select`:
   the reconciliation of the mart with its input is made from it.
2. The `.sql` file next to it. Canonical SQL only: functions of `platforms/_canonical/functions.yaml`, the
   aliases of `inputs` as tables, `:business_timezone` for the time zone, every column by name.
   End the `order by` of a `row_number()` with the primary key of its table, or the result depends on the
   engine and its columns may be masked for you.
3. Aggregate in the order of the legacy: round after the sum when it does so. Convert time to the business
   time zone before you cut it to a day or month.
4. In `migration.yaml`: add the spec to `transforms`, and set `target.transform` to its id.

## Check
1. `check_sql` with the path of the file, until it has no finding.
2. `harness verify <ID>` or the tool `verify`. Read the steps in order; the first red one is the cause of
   the later ones.
3. Red: use the skill `diagnose-parity-failure`. Log each hypothesis and its result in `analysis.md`.
4. After V1 to V7 passed: `harness state set <ID> implemented --by agent:<name>`.

## Do not
- Change the contract, the parity block, a tolerance or an input to get a green step.
- Copy a formula of a metric when the contract refers to it and you can read the rule.
- Edit anything in `build/`. Change the spec; the harness renders again.
- Write what the platform wants. Two bindings render your SQL, and V5b compares them.

## Done when
Every step from V1 to V14 passes, and each business rule of the analysis is visible in the SQL.
