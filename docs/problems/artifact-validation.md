# `artifact-validation`: Neutral artifacts cannot be loaded or validated, so broken references and tool syntax slip through

- **Status:** in-progress
- **Depends on:** [`skeleton`](skeleton.md)
- **SPEC:** 5, 11 (V2), 14 (NEU-001)

## Problem
Contracts, products and every harness spec are just YAML files. Nothing checks them against ODCS 3.2.0, ODPS 1.1.0 or the harness schemas, resolves references between them, or catches tool syntax (Jinja, dbt refs) inside neutral files.

## Why it matters
Agents write these files. If validation is weak, every later check builds on sand.

## Scope
- Vendored ODCS 3.2.0 and ODPS 1.1.0 JSON Schemas (source, tag, sha256 recorded in `docs/REFERENCES.md`)
- Harness schemas: manifest, ingest, transform, pipeline, recon, control figure, monitor, bundle, workbook bundle, report spec, delivery, evidence, pack, metric, fixture, standards rule, waiver, platform profile, typemap, function catalog, harness.yaml (environments, bindings), roles, approval matrix, policies, sign-off, wave
- Pydantic models and loaders for all of them
- `harness lint` (V2 integrity, including NEU-001 tool-syntax detection)
- Copy `docs/examples/*` into `tests/fixtures/examples/` and make them lint-clean

## Solved when
- `uv run harness lint tests/fixtures/examples --json` passes
- Unit tests: broken references, wrong kind folder, tool syntax in canonical SQL
- An unknown `harness.*` property, manifest field or config key fails with a hint (D-044)

## Notes
- Verification checkpoint Q-003 (does ODCS accept `physicalType: query`) is answered here.

## Log
<!-- newest first: date, what changed, what is left -->
