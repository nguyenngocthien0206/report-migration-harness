# Getting started

Install the harness and check that it works.

## Requirements

- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 if you do not have it.
- Git.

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

## Status

The demo is not available yet. It is written while solving [`legacy-estate`](../problems/legacy-estate.md).
