---
name: author-staging-transforms
description: Write staging transforms in canonical SQL and the input contracts they fill, so that marts read clean, typed and well named data. Use after landing tables exist and before the target contract.
---

# Author staging transforms

Staging cleans one landing table and changes no business number. Marts read only `in.*` contracts.

## Steps
1. Read the `land.*` contract, and the rules with `get_standards` for `transform`.
2. Name the columns: `search_glossary` first, then the naming rules. The same thing has the same name
   everywhere.
3. Write the contract `catalog/contracts/input/in.<domain>.<entity>.odcs.yaml` with description,
   classification, grain and time zone.
4. Write `transforms/staging/<domain>/stg_<connection>__<table>.transform.yaml` and the `.sql` next to it:
   - trim and type; map codes to words; turn local time into timestamps with a zone
   - keep every row. A row that cannot be used goes to quarantine with a reason, it is never dropped
   - no joins to other sources, no totals, no business filter
5. Check the file with `check_sql`, build it with `harness transform build <transform>`, and compare it
   with landing: `harness recon run --level L1`.
6. Add the spec to `transforms`, and the contract to `target.inputs`, in `migration.yaml`.

## Canonical SQL in short
- Only functions of `platforms/_canonical/functions.yaml`; `docs/en/canonical-sql.md` explains them.
- Tables are the aliases of `inputs`. No schema names, no templates of a tool.
- `:business_timezone` instead of a time zone in the text.
- End the `order by` of a `row_number()` with the primary key of its table.

## Done when
`check_sql` has no finding, L1 has no break, and both transform bindings build the same rows
(`harness verify <ID> --steps V1-V7`).
