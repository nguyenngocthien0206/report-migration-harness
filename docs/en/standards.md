# Standards

Organization rules as code, and waivers (SPEC 14).

## What a check does

`harness standards check` runs every rule of SPEC 14 that it can check on the files of a project, and reports each finding with its rule id, severity, location, fix hint and layer. It also runs `harness lint`, so a broken contract shows up here as CON-001 and a missing reference as `V2/reference`. The command exits 1 when an error is left that no waiver hides.

```bash
uv run harness standards check --today 2026-12-22
uv run harness standards check catalog/contracts --format sarif --output standards.sarif
uv run harness standards list
```

Some rules compare a branch with its base and run in `harness guard`: PCK-003 (metric formula) and CON-012 (breaking contract change). Sign-off rules SGN-001 to SGN-004 run in `harness signoff check`. NEU-003 is `lint-imports`, and SEC-003 is a test suite. Rules that need an engine of a later problem keep their definition in the catalog and name that problem; `harness standards list` shows which.

## Files

| File | Holds |
| --- | --- |
| `standards/standards.yaml` | `version` and `name` of the organization's rule set |
| `standards/rules/<topic>.yaml` | Rule definitions of the organization or of a pack, with `layer: org` or `layer: pack:<name>` |
| `standards/waivers.yaml` | Dated exceptions to one rule for one artifact or column |
| `standards/sql/.sqlfluff` | sqlfluff settings for SQL-001 |

A rule has `id`, `title`, `severity`, `applies_to`, `params`, `message`, `fix_hint`, `rationale` and `layer`. Examples: `docs/examples/standards.yaml`, `docs/examples/standards-rules.yaml` and `docs/examples/waivers.yaml`.

## Layers

Every rule of SPEC 14 is defined once in the `core` layer, which ships with the harness. A rule file of the project may define the same id again to change its severity, parameters or wording:

| Layer | Wins over |
| --- | --- |
| `org` | every other layer |
| `pack:<name>` | `core` |
| `core` | nothing |

A finding reports the layer of the definition that won. A rule id that neither the core catalog nor an installed plugin knows stops the check with exit 2. Plugins of an organization are Python functions registered under the entry point group `harness.standards`, named by rule id.

## Waivers

A waiver names one rule and one target: an artifact id, a file, or a column as `<contract id>#<column>`. Example:

```yaml
waivers:
  - id: WVR-0001
    rule: NAM-003
    target: "land.sales.sales_order#order_date"
    reason: Landing keeps the source column name; staging renames it.
    approved_by: governance@example.com
    expires: "2027-03-31"
```

A waiver holds through its `expires` day. While it holds, the finding is still reported, marked with the waiver id, and it does not fail the check. After that day the waiver is an error at its line in `waivers.yaml`, and the finding counts again. A waiver that matches no finding is a warning.

## SARIF and code scanning

`--format sarif` writes a SARIF 2.1.0 log. Paths are relative to the top of the Git repository. GitHub code scanning ignores `suppressions`, so a waived finding is written as a `note`. The workflow `standards.yml` checks the example project on a fixed day, checks the waivers of this repository on the real day, and uploads the SARIF file.

## Rules and their meaning

The meaning of each rule is written in its catalog entry (`src/harness/core/standards/catalog/`). A few readings worth knowing:

- **CON-007:** a primary key counts as checked with `duplicateValues` on the key (`arguments.properties` at object level), or with a `sql` rule that groups by every key column, keeps groups with `count(*) > 1`, and must be 0.
- **DOC-001:** asks for `analysis.md` once the migration has reached `analyzed`.
- **GOV-003:** a policy past its `review_date` is a warning, and an error after 30 days.
- **NAM-002:** reserved. SPEC 14 counts four ids for three naming checks (Q-054).
- **SQL-001:** runs sqlfluff with `standards/sql/.sqlfluff` as a separate program. Install it with `uv sync --extra sqlfluff`.
