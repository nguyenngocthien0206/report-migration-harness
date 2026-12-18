# CLI reference

All commands and options. This page will be generated.

## Status

Stub. This page is written while solving [`docs-and-ci`](../problems/docs-and-ci.md).

## harness sql

| Command | Does |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Check one canonical SQL file against its transform spec and the function catalog. Exit 1 on findings. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | Print the SQL of platform P. A file that fails the check is not rendered; a platform without `typemap.yaml` or `functions.yaml` gives exit 2. |

Details: [Canonical SQL](canonical-sql.md).
