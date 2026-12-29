---
name: discover-and-enrich-sources
description: Draft system contracts for the source tables, files or endpoints that a report reads, and add their meaning. Use when a source of a migration has no sys contract yet.
---

# Discover the sources

## Steps
1. List what the report reads: `lineage`, or `lineage.reads` in the legacy bundle.
2. See what exists: `discover_schema` with the connection shows each table and whether a contract
   describes it.
3. Draft the missing contracts. The harness writes names, types and keys; you write no file by hand:
   - tables that the report reads: `harness discover <connection> --from-lineage <ID> --domain <domain>`
   - files: `harness discover <connection> --pattern <pattern> --name <name>`
   - an API: `harness discover <connection> --endpoint <endpoint> --name <name>`
4. Add the meaning in `catalog/contracts/system/`: a description of the table and of each column, units,
   status codes, the owner, and `classification`.
5. Mark personal data with `harness.personalData` and a purpose of `governance/policies/purposes.yaml`.
   When you are not sure whether a column is personal, treat it as personal and say so.
6. A column that you cannot explain gets the description "Unknown: ..." and a line in "Risks and open
   questions". Do not invent a meaning from the name.

## Good to know
You see the rows of a table only after a human approved its classification on the base branch. Until then
the data tools refuse the table, or leave out its columns. That is on purpose: ask for the approval.

## Done when
Every source of the lineage has a contract, every column has a description and a classification, and
`harness lint` and `harness standards check` pass.
