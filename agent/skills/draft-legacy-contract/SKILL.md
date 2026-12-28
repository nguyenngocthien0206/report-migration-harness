---
name: draft-legacy-contract
description: Describe the result of a legacy export as a data contract, with the postfilter that people apply in Excel. Use while a migration moves from extracted to analyzed.
---

# Draft the legacy contract

The legacy contract says what the old report returns. Together with the bundle it is the oracle that the
new mart is compared with, so it describes what is, not what should be.

## Steps
1. Read the bundle and `analysis.md`. Look at a contract of another migration in
   `catalog/contracts/legacy/` for the form.
2. Write `catalog/contracts/legacy/legacy.<domain>.<object>.odcs.yaml`:
   - one property per result column, with the names and types the legacy has
   - `description` for each column: its unit, currency, tax and rounding
   - `classification` for each column, from `governance/policies/classification.yaml`
   - the grain, as primary key
3. Put a filter that people apply in Excel after the export into `legacy.oracle` of the manifest as
   `postfilter`, with its place in the workbook. Only filters that decide the final numbers belong there.
4. Check that it runs: `harness oracle run <ID>`. The columns and types must agree with the contract.
5. Run `harness lint` and `harness standards check`.

## Do not
- Rename or retype a legacy column. The target contract does that.
- Write an emulation unless the harness asks for one. When it does, translate line by line and change no
  rule; a human reviews it.

## Done when
`harness oracle run <ID>` works and `get_migration_context` shows only the sign-off G1 as blocker. A human
signs it. From then on you may not edit these files.
