# `skeleton`: There is no codebase, and nothing stops core code from depending on a tool

- **Status:** solved
- **Depends on:** none
- **SPEC:** 4, 10, 22

## Problem
There is no package, CLI, test setup or CI to put work into. Without an enforced boundary, the first convenient `import dbt` inside core code silently breaks neutrality.

## Why it matters
Every other problem needs a place to live, and neutrality is cheapest to enforce on day one.

## Scope
- `pyproject.toml`: uv, Python 3.12, package `harness` under `src/`, CLI `harness`; minimal core dependencies; binding extras declared (empty modules) plus `dev-all`
- Package skeleton: `core/`, `interfaces/` (all Protocols from SPEC 10 and the Extractor, Connector and CatalogClient interfaces), `bindings/<layer>/` with entry-point registration, `extractors/`, `agent/`
- `harness --version`, `harness doctor`, `harness bindings list` (registered bindings, layer, status, installed or not)
- ruff, mypy strict (core + interfaces), pytest, import-linter contract (NEU-003), pre-commit with detect-secrets
- Folder layout from SPEC 4.1 with `.gitkeep`, `LICENSE` (MIT), README stubs (EN/VI), mirrored `docs/en` and `docs/vi` stubs
- CI `ci.yml`

## Solved when
- `uv sync --extra dev-all && uv run harness --version && uv run harness bindings list --json`
- `uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest`
- A test proves that importing a binding from `harness.core` fails `lint-imports`

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-17: marked solved by the owner.
- 2026-12-17: built the package, CLI (`--version`, `doctor`, `bindings list`), Protocols, binding registry with 86 empty bindings and extractors, import-linter contract, tests, pre-commit, CI, SPEC 4.1 layout, and EN/VI docs stubs. All "Solved when" commands pass in a clean clone. Left: the GitHub workflow runs after the first push. Follow-ups are in `PROGRESS.md`.
