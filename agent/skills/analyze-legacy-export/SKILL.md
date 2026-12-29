---
name: analyze-legacy-export
description: Explain what a legacy export really computes, from its SQL and its workbooks, and write analysis.md. Use when a migration is in state extracted, or when a rule of the legacy report is unclear.
---

# Analyze a legacy export

A legacy report is the SQL object plus everything people do to its result in Excel. Both are business
logic until the owner says otherwise.

## Read
- `migrations/<folder>/legacy/bundle.yaml`: parameters, columns, what it reads, hints about readers
- `migrations/<folder>/legacy/*.sql`: the definition, with line numbers
- `migrations/<folder>/legacy/workbooks/*.workbook.yaml`: formulas, pivots, filters, charts, Power Query, VBA, manual sheets

These files are oracles. Read them, never edit them.

## Steps
1. Follow the SQL from its sources to its result. Note for each step: joins and their grain, filters,
   status codes, date bounds, time zone, currency, tax, rounding, null handling.
2. Follow the chain upstream: views on views, procedures that fill the tables. `lineage.reads` of the
   bundle names them.
3. Go through every item of the workbook bundle. Look for what changes a number: pivot filters, deleted
   rows in VBA, steps in Power Query, lookup sheets typed by hand, a formula that rounds.
4. Check a guess on data with `query_legacy` or `profile_table`. Sensitive values come back masked;
   counts and joins still work. Views and procedures run with `harness oracle run <ID>`.
5. Write `analysis.md` with the nine sections below. Each rule names its place: file and line, or sheet
   and cell range.

| Section | What it holds |
| --- | --- |
| Purpose | what the report shows, who uses it for which decision |
| Business rules | rule, evidence with its place, what it means for the migration |
| Workbook logic | item, place, where it goes (mart, semantic, report, reference data, dropped) |
| Column mapping | legacy column, target column, conversion |
| Lineage | from the source table to the mart |
| Distribution | who runs it, how often, who receives it; say which parts are assumptions |
| Security | row filters, personal data, who may see what |
| Risks and open questions | what a human has to decide |
| Parity diagnosis log | empty at first: "No run yet." |

A section without content fails V12. If you found nothing, write that you looked and found nothing.

## Do not
- Repair a rule that looks wrong. Copy it, and list it under "Risks and open questions" with the proof.
- Hide doubt. "Probably" is fine when it says what would settle it.
- Put values of customers in the file.

## Done when
`analysis.md` has all nine sections with content, and every formula, pivot, query and macro of the
workbook bundles appears in "Workbook logic".
