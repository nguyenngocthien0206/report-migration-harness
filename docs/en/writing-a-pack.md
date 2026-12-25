# Writing a pack

A pack packages domain knowledge so that migrations reuse it instead of writing it again: a glossary, metrics with fixtures, reference entities, checks and parity profiles. `packs/core` holds what every industry shares; `retail-ecommerce`, `telco` and `marketing` build on it.

## Layout

```
packs/<name>/
  pack.yaml                         manifest: version, status, id_prefix, requires, depends_on, provides
  README.md, README.vi.md
  glossary/terms.yaml               bilingual terms
  metrics/<id>.yaml                 canonical metric definitions
  metrics/fixtures/<id>/<case>.yaml at least three per metric
  reference-contracts/<entity>.odcs.yaml
  checks/<id>.yaml                  canonical SQL that returns the rows breaking a rule
  parity-profiles/<name>.yaml       defaults of a parity spec
  source-systems/, skills/, evals/, seeds/, binding_templates/<binding>/
```

`provides` in `pack.yaml` lists what the folder ships, and lint compares it with the files both ways (PCK-001): every listed metric, check, parity profile and reference contract has its file, every file is listed, and `glossary_terms` is the number of terms. `source_systems`, `skills` and `evals` are not compared yet.

A pack with migrations (`provides.evals`) declares `id_prefix`, 2 to 5 capital letters that no other pack uses and that is no family of rule ids (`CON`, `PCK` or a family of the project's own rules): `RET` for `retail-ecommerce`. `harness inventory plan` numbers the migrations of the pack with it, as `RET-001` (D-053). Lint checks that every id in `provides.evals` and every migration of the pack starts with the prefix.

## Glossary

`glossary/terms.yaml` holds `terms`, each with `id`, `term_en`, `term_vi`, `definition_en`, `definition_vi`, and optional `synonyms_en`, `synonyms_vi` and `related`. Ids are unique, and `related` names other terms of the same file. Agents search the glossary before they name a column.

## Metrics and fixtures

A metric is a tool-neutral definition (SPEC 15.2): a measure in canonical SQL over a reference entity, filters, rounding, grain and edge cases. Bindings render it; nobody writes reference SQL by hand.

Each metric needs at least three distinct fixture files in its own folder `metrics/fixtures/<id>/`, listed once each in `fixtures`, and a non-empty `edge_cases` (PCK-002). A duplicate entry, or a fixture of another metric, does not count. SPEC 15.3 asks for a normal case, a boundary and an edge case, but a fixture has no field that says which one it is (Q-050), so name the files after what they cover.

A change to the formula of a metric needs a new major version (PCK-003). The formula is `type`, `entity`, `measure`, `filters`, `numerator`, `denominator`, `expression`, `window`, `rounding`, `time_dimension`, `grain`, `parameters` (their defaults feed the SQL), `unit` and a changed `currency`. `harness guard` compares them with the base branch; the label `oracle-change-approved` does not lift this rule.

A metric that adds money (`simple` or `cumulative` with `unit: currency`) names its currency (PCK-001, Q-112): the text column of the entity that holds it, or one fixed code.

```yaml
currency: {column: currency_code}   # or {const: VND}
```

Without a conversion the rows of one fixture have one currency; two currencies in one fixture fail. A metric that gets amounts in several currencies converts them (Q-121):

```yaml
currency:
  column: currency_code
  convert:
    to: VND
    entity: fx_rates          # a reference entity of the pack
    rate_type: FIRST_DAY      # the rates that count
    rate_date: month_start    # the first day of the month of the amount, or `day`
```

- The rate entity has the columns `rate_date` (date), `from_currency`, `to_currency`, `rate_type` (strings) and `rate` (number): the units of `to_currency` for one unit of `from_currency`.
- An amount that is in `to` already keeps its value and needs no rate.
- A period with an amount that has no rate is null, never the sum of the others. A ratio or derived metric on it is null too.
- Rounding comes after the sum. A fixture lists the rates that it uses under `inputs.fx_rates`.

A ratio or derived metric names no currency: it takes it from its parts, which may not end up in two different fixed codes (after their conversion), whatever the unit of the result. Write `unit: currency`, never a code such as `unit: VND`.

## Testing and rendering metrics

The harness generates the canonical SQL of a metric from its definition. Every query returns one row per period that has qualifying rows, with two columns: the period start, named after `time_dimension`, and the value, named after the metric. A period without qualifying rows gives no row, not a zero.

- `simple`: the aggregate of `measure.expr` over the rows that pass every filter, by period (`date_trunc` to `grain`; a `date` column at day grain is used as is).
- `ratio`: `safe_divide(numerator, denominator)` per period, over the periods of both parts; null when the denominator is 0 or has no row.
- `derived`: `expression` over the parts' ids per period, over the periods of every part; a part without a row for the period is null, so write `coalesce(part, 0)` where a missing part means zero.
- `cumulative`: for each period with rows, the aggregate of every row up to it, or within `window` when set.
- The parts of a `ratio` or `derived` metric are computed again from their rows at the metric's own `grain`. A quarterly turnover divides the quarter's cost by the quarter's stock value; it never adds or averages monthly results. A part with a coarser grain exits 2, and so does a cumulative part with another grain (Q-111).
- `rounding` applies after aggregation; parameters take their defaults.

Fixtures load into DuckDB, one table per reference entity, typed by its reference contract (`reference-contracts/<entity>.odcs.yaml`, validated as ODCS 3.2.0). A column a row leaves out is null. Expected rows must have exactly the time dimension (ISO date) and the metric's column.

`harness metrics test --all` runs every fixture through `sql_views` and `metricflow` and checks that both give the same rows (SPEC 24 criterion 7). `harness metrics render <pack>/<id> --binding <b>` writes what a binding makes of a metric: views for `sql_views`, a small dbt project for `metricflow` in which MetricFlow filters and aggregates itself, with one semantic model per reference entity (Q-089; files under `binding_templates/metricflow/` are not read), or an Apache Ossie 0.1.1 export for `ossie`. Ossie 0.1.1 has no metric references, windows, filters, parameters, rounding, grains or units, so each metric becomes one aggregate expression: filters and rounding are folded into it, the rest is lost, and `unsupported.yaml` lists every construct that is lost or folded (Q-090).

A mart column with `harness.metricRef: <pack>/<id>@<major>` is checked against the metric's fixtures in V8 of `harness verify` ([Lifecycle](lifecycle.md#verify)).

`packs/retail-ecommerce` is the pack to copy from: 18 metrics over 8 reference entities, with fixtures whose expected values are worked out in comments.

## Checks

A check is canonical SQL that returns the rows breaking a rule. `checks/<id>.yaml` holds:

| Field | Meaning |
| --- | --- |
| `id` | the file name |
| `title_en`, `title_vi`, `description_en`, `description_vi` | what the rule is and when to use it |
| `severity` | `error` or `warning` |
| `inputs` | input aliases and their columns with logical types: `{checked: {value: number}}` |
| `params` | parameters with `type`, `default` and `description`, used as `:name` in the SQL |
| `sql` | canonical SQL over the aliases; only functions of the catalog |
| `examples` | at least two: one with `violations: 0` and one with more, each with `inputs` rows and optional `params` |

The tests run every example on DuckDB and compare the number of rows with `violations`.

A contract runs a check through a quality rule of type `custom` with engine `harness` (Q-059), on the schema object or on one of its properties. `columns` maps every column the check reads to a column of the same object; `params` sets parameters the check declares. `harness verify` runs it in V7, and any row it returns is a finding with the rule's severity:

```yaml
quality:
  - id: mart_rev_not_negative
    type: custom
    engine: harness
    implementation:
      check: core/non_negative
      columns: {value: net_revenue}
    severity: error
```

`harness lint` reports a check that does not exist, a `columns` map that differs from the check's inputs, a column of another object, and a parameter the check does not declare. A check used this way reads one input.

`packs/core` ships `non_negative`, `expected_currency`, `expected_timezone` and `date_continuity`.

## Parity profiles

A profile holds defaults for the parity spec of a manifest, which names it in `parity.profile` as `<pack>/<name>`:

| Field | Meaning |
| --- | --- |
| `name` | the file name |
| `description_en`, `description_vi` | which reports it suits |
| `normalize` | `trim_strings`, `case_insensitive_keys`, `null_equals_empty` |
| `measures` | `abs_tolerance`, `rel_tolerance`, and `reason`, required when a tolerance is above 0 |
| `max_key_mismatch` | keys allowed on one side only |
| `fail_on_total` | whether a difference of the totals fails parity |

`packs/core` ships `default`, `counts` and `financial_amounts`.

## Versions, pins and the lock

A pack version is SemVer 2.0.0. `harness.yaml` pins packs, and `depends_on` pins the packs a pack needs, with a range:

| Pin | Means |
| --- | --- |
| `^1.2` | `>=1.2.0, <2.0.0` |
| `^0.2` | `>=0.2.0, <0.3.0` |
| `~1.2` | `>=1.2.0, <1.3.0` |
| `=1.2.3` | exactly 1.2.3 |
| `>=1.2, <2` | both; a comma means and |

A bare version such as `1.2.3` is refused, because npm reads it as exact and Cargo as `^1.2.3` (Q-052). A pre-release matches only a pin that names a pre-release of the same version.

`harness packs lock` resolves the pins, follows `depends_on`, checks `requires.harness`, and writes `packs.lock` with the name, version and sha256 of every pack. The hash covers the files of the pack folder, sorted by path, with line endings normalized; hidden files and files Git ignores, such as `__pycache__/`, are left out. `harness packs lock --check` fails when the lock is missing or out of date, and CI runs it.

## Writing a new pack

1. Create `packs/<name>/pack.yaml` with `status: skeleton`, an empty `provides`, and an `id_prefix` if the pack will have migrations.
2. Add content, and list each file in `provides`.
3. `uv run harness lint packs/<name>` until it reports 0 findings.
4. Pin it in `harness.yaml`, then `uv run harness packs lock`.
5. Raise `status` to `beta` or `stable` once SMEs have reviewed the content.
