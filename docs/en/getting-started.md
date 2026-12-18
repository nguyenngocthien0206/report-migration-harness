# Getting started

Install the harness and check that it works.

## Requirements

- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 if you do not have it.
- Git.
- Optional: Docker with Compose, about 2 GB of free memory and an x86-64 processor, for the SQL Server of the demo.

## Install

```bash
uv sync --extra dev-all
uv run harness --version
```

## Check the installation

```bash
uv run harness doctor
uv run harness bindings list
```

`doctor` checks your environment. `bindings list` shows every binding, its target status, whether it is implemented yet, and whether its packages are installed.

## Set up the demo

The demo is a synthetic legacy estate: three databases, 8 Excel workbooks, a folder with daily files and an API. Nothing in it comes from a real company.

```bash
uv run harness demo setup
```

It takes under 30 seconds. The first run also downloads the SQL Server image, which takes almost 2 GB on disk.

| What | Where |
| --- | --- |
| Databases as DuckDB files | `.local/legacy/` |
| SQL Server 2019 | `127.0.0.1:14330`, user `sa`, password in `.local/demo-sa-password` |
| Daily ad spend files | `.local/drops/adspend/` |
| Touchpoint API | `http://127.0.0.1:8765/touchpoints`, token in `.local/demo-api-token` (or your own in `WEB_ANALYTICS_TOKEN`) |
| Workbooks and T-SQL | `inventory/sources/` |

- **Licence:** starting SQL Server accepts the [Microsoft licence terms](https://go.microsoft.com/fwlink/?linkid=857698) of the Developer edition, which is for development and tests only.
- **Without Docker:** use `--no-docker`. The same happens, with a warning, when Docker does not answer. Everything else works, and legacy results come from the DuckDB copy (`emulated`).
- **On ARM**, such as Apple Silicon, SQL Server is skipped: Microsoft publishes the image for x86-64 only and does not support emulation.
- **Port in use:** pass `--api-port` or `--sql-port`.

Change the sources as a running system would, or remove everything:

```bash
uv run harness demo mutate
uv run harness demo reset
```

## Status

Migrating the demo reports comes with later [problems](../problems/README.md).
