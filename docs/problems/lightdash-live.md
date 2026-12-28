# `lightdash-live`: Nobody knows whether Lightdash accepts the files that the harness renders

- **Status:** open
- **Depends on:** [`report-layer`](report-layer.md)
- **SPEC:** 40.2, 22.1 (D-036)

## Problem
The `lightdash` report binding renders charts and dashboards as YAML and checks them against the official JSON Schemas. No Lightdash server has read them.

## Why it matters
A file can follow the schema and still name a field that the dbt project does not have, or show another number than the harness computed.

## Scope
- Opt-in `bi` profile in `demo/docker-compose.yml` (Lightdash with its Postgres), pinned in `demo/images.lock`
- The marts of the demo in a warehouse that Lightdash can read, with the dbt project of the `dbt` transform binding
- Upload and validation of the rendered charts and dashboards; results of the charts compared with the datasets that the harness computes
- Resource needs in the docs (EN and VI)

## Solved when
- With the `bi` profile up, the rendered content of all demo reports uploads without an error, and `lightdash validate` finds none
- The rows of every uploaded chart equal the dataset that the harness computes
- Without the profile the tests are skipped with a reason, and the default demo starts no new service

## Notes
- Split from `report-layer` on 2026-12-27 (owner): SPEC 24 criterion 27 asks for the YAML only.
- The binding writes the metadata of each mart as a properties file of its own (`dbt/<model>.yml`) and the parameters as `lightdash.config.yml`. A dbt model may have one properties file only, and the `dbt` transform binding writes one too, so the two must be merged here.
- To check on a server first: a chart filter on a hidden boolean dimension, parameters inside that dimension, and the totals of a ratio metric (Q-135).

## Log
<!-- newest first: date, what changed, what is left -->
