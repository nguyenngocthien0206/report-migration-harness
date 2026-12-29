---
name: author-report-spec
description: Write the neutral report spec that replaces the pivots and charts of a legacy workbook, and compare its numbers with the workbook. Use when a migration has presentation entries with disposition report.
---

# Author a report spec

The report shows numbers of the mart and calculates nothing new. Logic belongs to the mart or to a metric.

## Steps
1. Collect the entries of `presentation` in `migration.yaml` with `disposition: report`.
2. Read the target contract with `get_contract`, and the rules with `get_standards` for `report`.
3. Write `reports/<domain>/<name>.report.yaml`. `docs/en/transforms.md`, section "Reports", explains the
   fields; another file in `reports/` shows the form:
   - a dataset per question, in canonical SQL on an output port of the product
   - a block per pivot or chart: rows, columns, values, totals, number format
   - titles in English and Vietnamese, in the words of the glossary
   - a parameter where people used to change a filter
4. Point `target_ref` of each entry to `<report>#<section>`.
5. Add the file to `reports`, and an entry to `report_parity` for each pivot: workbook, pivot, block,
   parameters, keys and values.
6. Check which bindings can show it with `plan`, then run `harness report test <report> --sandbox`.
7. Run `verify`: V14 compares the report with the mart and with the workbook.

## Good to know
A total of an average or a ratio is not the sum of its rows. Say how the total is made; the harness refuses
a guess.

## Done when
V14 passes, and every pivot and chart of the workbook is in the report or has a reason in `presentation`.
