---
name: author-ingestion-spec
description: Write the neutral ingestion spec and the landing contract that bring a source table, file or API to the target. Use when a system contract exists but nothing loads it yet.
---

# Author an ingestion spec

You describe what to load and how it changes. A binding decides with which tool.

## Steps
1. Read the `sys.*` contract with `get_contract`, and the rules with `get_standards` for `ingest`.
2. Look at a spec of the same source type in `ingestion/`; `docs/en/ingestion.md` explains the fields.
3. Decide, and write the reason in `description`:
   - `load.mode`: `incremental` only when a column really moves forward on every change; else `full`
   - `load.strategy`: `merge` when rows change, `append` when they never do, `replace` for a full copy
   - `load.deletes`: how the source removes rows. Forgotten deletes are a common cause of wrong totals
   - `load.cursor`: check with `profile_table` that it has no nulls
4. Write `ingestion/<connection>/<table>.ingest.yaml` and `catalog/contracts/landing/land.<domain>.<table>.odcs.yaml`.
   Landing keeps the rows of the source: snake_case names, no filter, no calculation. Its
   classifications are at least those of the source.
5. Check the plan with `plan` for the spec: which binding takes it on each platform, and what is not
   supported. Do not change the spec to please one platform; note the gap.
6. Load it and compare: `harness ingest run <spec>`, then `harness recon run --level L0`.
7. Add the file to `ingestion` in `migration.yaml`.

## Do not
- Put an address, user or password in a file. Name a secret with a `*_secret_ref`.
- Write a job of a tool. Bindings render it to `build/`.

## Done when
The load passes its quality checks, L0 has no break, and a second run changes nothing.
