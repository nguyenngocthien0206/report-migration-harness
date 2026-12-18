# CLI reference

All commands and options. This page will be generated.

## Status

Stub. This page is written while solving [`docs-and-ci`](../problems/docs-and-ci.md).

## harness demo

Runs `demo/generate.py` of the project, so it works in this repository only. All commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness demo setup [--no-docker] [--scale N] [--api-port P] [--sql-port P]` | Build the synthetic legacy estate, load it and start its sources. Running it again starts from scratch. |
| `harness demo mutate [--drift \| --gap]` | Add one more day of changes. `--drift` changes the schema of `SalesOrder` instead; `--gap` adds orders that an incremental load misses. |
| `harness demo reset` | Stop the API and SQL Server, and remove the files that `setup` and `mutate` wrote in `.local/`. Other files stay. |

Details: [Getting started](getting-started.md#set-up-the-demo).

## harness sql

| Command | Does |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Check one canonical SQL file against its transform spec and the function catalog. Exit 1 on findings. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | Print the SQL of platform P. A file that fails the check is not rendered; a platform without `typemap.yaml` or `functions.yaml` gives exit 2. |

Details: [Canonical SQL](canonical-sql.md).
