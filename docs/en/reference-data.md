# Reference data

Channel maps, test SIM lists, FX rates and category lists change the numbers of every report that uses them. Here they are files in Git with a contract, checks, a report of what a change moves, and the approval of a steward.

## Files of a table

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

## Rules for the data

`harness standards check` reports every problem as RDM-001, with the line of the CSV.

- The CSV is UTF-8, with commas and double quotes. Its header has the columns of the contract, in the same order.
- An empty cell is null. The word `null` as a whole cell is refused (Q-100).
- Dates are `2026-01-31`, timestamps `2026-01-31T08:00:00Z` in UTC, booleans `true` or `false`. Numbers use plain digits and a point, and fit the precision and scale of the contract.
- Required columns and key columns are never empty.
- The key is unique. With `effective_dating`, the key is `key` plus `from_column`.
- Two ranges of one key never share a day. Both ends belong to a range, and an empty `to_column` means still valid (Q-101).

So a transform joins on `date >= valid_from and (valid_to is null or date <= valid_to)`. The histories of [Transforms](transforms.md#histories-and-the-run-time) are different: their `valid_to` is not part of the range.

## Loading

A staging or intermediate transform names the contract as an input; a mart reads the result, because marts read only `in.*` (TRF-002). `harness transform build` loads every reference table that the transforms read, before them, and replaces the whole table each time.

```yaml
inputs:
  recharges: in.telco.recharges
  channels: ref.telco.recharge_channel_map
```

The table is `<prefix><schema>.<name>`, such as `dev_ref.recharge_channel_map`. The schema comes from the DuckDB server of the contract, else it is `ref`. Each binding loads its own copy: `plain_sql` creates the table and inserts the rows, `dbt` uses a seed. The harness reads and checks the CSV once and gives both the same rows. Wrong data stops the build before anything is written.

`harness verify` loads and checks the tables too, and a changed table makes the evidence of the migrations that read it out of date.

## What a change moves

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

## Approval

A new table and every change of the spec, the CSV or the contract need an approval. The label `oracle-change-approved` does not replace it.

```
uv run harness refdata request ref.telco.recharge_channel_map      # impact, then a draft record
uv run harness refdata approve ref.telco.recharge_channel_map --role data_steward --decision approve
uv run harness refdata status                                      # exit 1 when an approval is missing
```

1. Finish the files first. The record holds their hashes, so any later edit needs a new request.
2. `request` writes the record with the version before and after the change, and the totals that move. Agents may run it.
3. A human reads the report and runs `approve`. Agents are refused. An approval with conditions counts at once: the record keeps the conditions, but no command closes them, so reject the change when something must be fixed first.
4. Profile `solo`: commit the record with the sign-off key, as for a [gate](lifecycle.md#sign-offs). Profile `enterprise`: each approver reviews the pull request and passes `--pr`.

Who approves: the roles of `artifacts.reference_data` in `governance/approval_matrix.yaml` and those of the spec, together. When rows move in a mart that a control figure is compared with, the data owner approves too (Q-102).

`harness guard --base main` fails with RDM-001 when a changed table has no valid approval of exactly that change: from the version on the base to the version on the branch. When another change of the table was merged in between, request again. Deleting a table still needs the label.

CI has no landing data, so the guard checks the hashes and the approval, not the totals. The totals are those that `request` computed and the approver saw.
