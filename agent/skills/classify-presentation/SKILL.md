---
name: classify-presentation
description: Decide where each part of a legacy workbook goes (mart, semantic layer, report, reference data or dropped) and fill the presentation block of the manifest. Use while a migration moves from extracted to analyzed.
---

# Classify the presentation

Every formula, pivot, chart, filter, macro and lookup sheet of the workbook needs a home in the target.
Nothing may disappear silently.

## Dispositions

| Disposition | For | Example |
| --- | --- | --- |
| `mart` | logic that changes rows or numbers | a formula that rounds a sum, a filter that removes tests |
| `semantic` | a KPI that a pack metric already defines | net revenue, active subscribers |
| `parameter` | a value that people change before they read | the first day of a quarter in a cell |
| `report` | layout | pivot rows and columns, a chart, a number format |
| `refdata` | a table typed by hand | region names, exchange rates |
| `drop` | what nobody needs; a human confirms it | a button that prints |

## Steps
1. List the items of every `*.workbook.yaml` bundle.
2. For a number, look for a metric first: `search_glossary`, then `get_metric`. Use the metric only when
   its rule is the same, tax, filters and dates included. If one of them differs, say so in `note`.
3. For a lookup sheet, compare it with the tables in `reference_data/`. Propose a new one only when no
   table fits; its steward approves the data.
4. Write one entry per item in the block `presentation` of `migration.yaml`:

```yaml
presentation:
- ref: workbook:<bundle>/pivots/<pivot>/values[0]
  disposition: semantic
  target_ref: <pack>/<metric>@<major>
  note: <only when something is not obvious>
```

## Done when
Every item of the bundles has an entry, every `drop` has a reason, and `harness lint` passes.
