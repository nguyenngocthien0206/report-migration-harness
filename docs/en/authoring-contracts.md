# Authoring contracts

How to write ODCS contracts of each kind, and how to check them.

## Kinds

A contract describes one table or one query result. Its kind appears three times, and all three must agree: in the folder, at the start of the id, and in the custom property `harness.kind`.

| Kind | Folder | Describes |
| --- | --- | --- |
| `sys` | `catalog/contracts/system/` | operational table as it is |
| `land` | `catalog/contracts/landing/` | table as ingested on the platform |
| `in` | `catalog/contracts/input/` | curated input that marts may read |
| `legacy` | `catalog/contracts/legacy/` | output of one legacy dataset |
| `mart` | `catalog/contracts/target/` | migrated output |
| `ref` | `catalog/contracts/reference/` | reference data table |

The file is called `<id>.odcs.yaml`, and the id is `<kind>.<domain>.<name>`.

## A small contract

```yaml
apiVersion: v3.2.0
kind: DataContract
id: ref.telco.recharge_channel_map
version: 1.0.0
status: active
domain: telco
schema:
  - name: recharge_channel_map
    physicalType: table
    properties:
      - name: source_code
        logicalType: string
        required: true
        primaryKey: true
        classification: internal
        description: Raw code from the billing system.
customProperties:
  - property: harness.kind
    value: ref
```

Complete examples of every kind are in [`docs/examples/contracts/`](../examples/contracts/).

## Rules that are easy to miss

- Quote text that contains a comma, a colon or a quote when it stands inside `{}` or `[]`. Without quotes, YAML cuts it and the rest becomes an unknown key.
- `synonyms` is a list of objects: `{synonym: Doanh thu thuần, locale: vi}`. Plain text is invalid.
- A legacy contract describes a query result, so its `physicalType` is `query`.
- ODCS has no server type for Fabric. Use `type: custom` and add the custom property `harness.platform` with value `fabric`.
- `harness.*` properties come from a fixed list (SPEC, Appendix A). Each one has its own place and type, and an unknown one is an error.
- The physical layout of a landing contract (partitions, clustering, file format) goes into the custom property `harness.physical`. Do not use the ODCS fields `partitioned` and `partitionKeyPosition` there. Example: [`land.sales.sales_order`](../examples/contracts/land.sales.sales_order.odcs.yaml).
- No tool syntax: no `{{ }}`, no `ref()`, no tool names as keys.
- `harness verify` runs `quality` rules in V7. A `sql` rule names its relation `${table}` (also `{table}` or `{object}`) and its column `${column}` (also `{column}` or `{property}`) (Q-056). Other names in braces are errors; braces inside string literals, such as `'^[A-Z]{2}$'`, are left alone.
- Library metrics: `nullValues`, `missingValues`, `invalidValues`, `duplicateValues` and `rowCount`. `mustBeBetween: [a, b]` excludes both bounds, and `mustNotBeBetween` is its opposite (Q-057). `unit: percent` is 100 × count / rows of the object; `duplicateValues` counts every row of a value or key that occurs more than once, and skips rows with a null in any key part; nulls count only for `nullValues`, and for `missingValues` when `null` is listed (Q-058).
- A failing rule fails V7 only with `severity: error`; a rule without `severity` counts as `error` (Q-063). A `text` rule is for humans and is not measured. A rule whose SQL the engine refuses is a V7 error. A `custom` rule of engine `harness` runs a pack check ([Writing a pack](writing-a-pack.md#checks)); other engines are reported as not run.

## Check your work

```bash
uv run harness lint                                        # the whole project
uv run harness lint catalog/contracts/target               # one folder
uv run harness lint path/to/contract.odcs.yaml --json      # one file, for scripts and agents
```

References are always resolved against the whole project, also when you check one file. The exit code is 0 when everything passes, 1 when there are errors, and 2 when the command was used wrongly.

Each finding names the file, the line and the rule, and most have a hint:

```text
catalog/contracts/landing/land.sales.sales_order.odcs.yaml:68: error V2/reference: There is no retention class `landing_09d`.
    Did you mean `landing_90d`?
```

| Rule | Meaning |
| --- | --- |
| `CON-001`, `PRD-001`, `ING-001`, `TRF-001`, `PCK-001`, `SGN-001` | the artifact does not fit its schema |
| `CON-009`, `CON-011`, `TRF-003` | kind, id or layer disagrees with the folder |
| `NEU-001` | tool syntax in a neutral file |
| `V2/syntax` | the file is not valid YAML or JSON |
| `V2/schema` | schema failure of an artifact without its own rule |
| `V2/reference` | a name that points to nothing, or an id used twice |
| `V2/layout` | the file is in the wrong place |

`harness lint` does not judge quality yet, such as missing descriptions. That comes with [`standards`](../problems/standards.md).
