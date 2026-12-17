# report-migration-harness

[Tiếng Việt](README.vi.md)

A tool-neutral toolbox that lets AI agents migrate legacy reports (SQL Server exports and the Excel workbooks built on them) to modern data platforms, with evidence that the new numbers match the old ones.

## How it works

Agents write neutral intent: contracts, specs and one SQL dialect. Bindings turn that into artifacts for a specific tool. The core never imports a tool, and CI enforces this.

## Quick start

```bash
uv sync --extra dev-all
uv run harness --version
uv run harness bindings list
```

## Status

Early development. Only the project skeleton exists: bindings are registered but not implemented. See [PROGRESS.md](PROGRESS.md).

## Documentation

- [Getting started](docs/en/getting-started.md)
- [Specification](docs/SPEC.md)
- [Problems being solved](docs/problems/README.md)

## License

[MIT](LICENSE)
