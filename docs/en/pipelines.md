# Pipelines

Neutral scheduling and dependencies, and the reconciliation of every hop.

## Status

Partly written. The scheduling part is written while solving [`orchestration`](../problems/orchestration.md).

## Reconciliation

Parity shows that the new report equals the old one. Reconciliation shows that no number gets lost on the way, during the migration and after it.

| Level | Compares | Comes from |
| --- | --- | --- |
| L0 | source with landing, per partition | generated for each ingestion spec |
| L1 | landing with staging and its quarantine | generated for each staging transform |
| L2 | staging input with mart, with a bridge | generated for each mart that names a metric (`harness.metricRef`) |
| L3 | legacy report with mart | [parity](lifecycle.md#parity) |
| L4 | mart with control figures | written by hand |

```bash
uv run harness recon generate
uv run harness recon run --migration RET-001
uv run harness recon report
```

`harness ingest run` runs L0 after every load, and V13 of `harness verify` runs L0, L1, L2 and L4 of a migration in its sandbox.

### Generated and hand-written specs

`harness recon generate` writes the generated specs to `build/recon/`, for reading only. The other commands generate them again by themselves.

- A generated L2 uses the definition of the metric, not the SQL of the mart. A mistake in the SQL would otherwise be in the check too.
- What cannot be derived is not guessed. The command lists it with the reason, and REC-001 is red until you write the spec in `reconciliations/`. Examples: a ratio, a missing `harness.columnMap`, a staging transform with two landing tables.
- A hand-written spec replaces the generated one with the same id. `harness guard` then asks the owner for the label `oracle-change-approved`.

### L0: partitions

- The partition is the first partition column of the landing contract, by day for dates and times. Without one it is the day of the cursor, and for files it is the file.
- Each partition compares the row count, the sum of each `harness.controlTotal` column, the deleted rows and a checksum per column. Checksums are left out when the row counts differ, because they would always differ too.
- Rows that changed in the source after the last load are not lost, they wait for the next one. L0 leaves them out on both sides and warns how many there are. A new file in a folder is different: `recon run` reports it as a break until it is loaded, because nothing in it tells whether a load missed it.
- When keys are missing in landing although their cursor value is below the highest landed one, no later load brings them. L0 then names the cause `ingestion_gap`.

### L2: the bridge

A bridge explains why a mart total is lower or higher than the total of its input:

```yaml
bridge:
  - name: cancelled_orders
    description: Cancelled orders are not revenue.
    predicate: order_status = 'cancelled'
    expected: reduces
```

- Items apply in order. An order that is both cancelled and deleted counts only for the first item that matches it.
- What no item explains must be within the tolerance. A tolerance above zero needs a `reason`.
- An item that moves the total against `expected` fails.
- `counts: true` compares how many partitions both sides have. Rows of an input and rows of a mart cannot be compared.
- When both sides are empty, L2 and L4 fail, because a filter with a typing error looks the same.

A total of doubles changes in its last digits when the rows come in another order. So a double keeps 12 digits, counted from the largest number of its line: a total of a billion is exact to the cent, one of ten billion to ten cents. What that rounding can move is allowed on top of the tolerance. Decimal columns stay exact.

`harness recon report` shows each bridge as a waterfall, from the left total to the right one.

### L4: control figures

The business gives the figures, in `reconciliations/control_figures/<source>/<period>.yaml`. The data owner signs them with G2 or a later gate, and `sign_off` names that record. When the record does not hold the current hash of the file, or the approval does not count, the figures are refused and nothing is compared. REC-003 finds a missing or old hash without running anything.

## Breaks

Every line that does not tie out in `harness recon run` or `harness ingest run` is a break. Breaks live in `.harness/breaks/<env>.jsonl`, outside Git. The file only grows.

```bash
uv run harness breaks list --open
uv run harness breaks show brk-0123456789ab
uv run harness breaks update brk-0123456789ab --status investigating --owner me@example.com
```

- The same reconciliation, environment, partition and measure is always the same break. Another run adds to `occurrences`.
- Only a run resolves a break, when both sides agree again. When the difference comes back, the break opens again and its deadline starts anew.
- `governance/policies/change.yaml` sets the hours for each severity in `break_sla_hours`. `breaks list` shows the deadline and what is overdue.
- `accepted` needs `--role`, `--resolution` and the roles that the approval matrix asks for an `accepted_difference`. An agent is refused. An accepted break has no deadline and blocks no gate. It opens again when the difference grows or changes its sign.
- An accepted break does not turn V13 green. For that, fix the data, or put a tolerance or a bridge item with its reason in the spec, where it is reviewed.
- A critical break that nobody settled keeps the migration out of `verified`, `approved` and `cut_over`. This works on the machine that has the break store, since CI does not see it.
- Accepting a break is weaker than a gate sign-off: nothing is signed, and the harness believes the name in `--by` when no agent variable is set. Outside build mode, the hook keeps agents from editing `.harness/`. What the business really accepts belongs in the spec, as a tolerance or a bridge item (Q-109).

What to do with a break: [Troubleshooting](troubleshooting.md#a-reconciliation-breaks).
