---
name: diagnose-parity-failure
description: Find out why a mart does not give the numbers of the legacy report, in a fixed order, and log every hypothesis. Use when V9, V13 or another step of verify is red.
---

# Diagnose a parity failure

Work from evidence, one hypothesis at a time. Random changes that make a number fit are worse than a red
step, because nobody can explain them later.

## Read first
- The result of `verify`: rule, message and hint of the first red step.
- `migrations/<folder>/evidence/`: totals per case, and the rows that differ. Sensitive values are masked.
- "Parity diagnosis log" in `analysis.md`: what was tried.

Which rows differ says most. Rows on one side only point to grain, filters or time. The same rows with
other numbers point to units, rounding or nulls. One region or one day points to reference data or loading.

## Check in this order
1. **Grain.** Duplicate keys, a join that multiplies rows. `profile_table` on the inputs: distinct keys
   against rows.
2. **Filters.** Status codes, bounds, filters applied in Excel (pivot filters, rows deleted by VBA, Power
   Query steps), the postfilter, parameters for row-level security.
3. **Time.** Time zone of the source against the business day, cut dates, edges of a period, fiscal
   calendar.
4. **Units and currency.** Thousands, cents, the rule for the exchange rate, VAT.
5. **Rounding.** Rounded before or after the sum, scale, half up or half even.
6. **Nulls.** NULL, empty or zero; `count(col)` or `count(*)`; outer joins.
7. **Reference data.** Mappings, OTHER buckets, test records, late dimension rows.
8. **Ingestion.** Missed incremental rows, soft deletes, types changed in landing. L0 and L1 of V13 tell.
9. **Binding divergence.** V5b is red: a renderer is wrong, not your SQL. Report it, do not work around it.
10. **Legacy bug.** The old report is wrong. Stop and prove it.

## Test a hypothesis
1. Say what you expect to see if it is true, before you query.
2. Compare both sides with `query_legacy` and `query_target` for the smallest case that differs. Give
   `migration` to `query_target`: it then reads the sandbox of the last run.
3. Change one thing. Run `verify` again.
4. Add a line at the end of "Parity diagnosis log": date, step, hypothesis, what you saw, result. Never
   change a line that is there, or any other section: a human approved them at G1. Write plain text there:
   no HTML, no headings of level 1 or 2, no `[name]: link`. Put a space after `<`, and never write `]:`.

## Stop
- Two runs with the same symptom: stop changing. Summarize what is ruled out, what is left and the options.
- A legacy bug: write the proof in `analysis.md` (rule, rows, the right number, the effect). Propose the
  accepted difference in words. A human decides; you never add it and never touch a tolerance.
- The data needed is masked or refused: say what you would need to know. Do not look for a way around.
