"""Builds the demo estate. People use `harness demo`; `artifacts` refreshes the committed files."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from estate import run
from estate.data import SEED
from estate.load_sqlserver import PORT as SQL_PORT
from estate.mock_api import PORT as API_PORT
from harness.errors import HarnessError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    artifacts = commands.add_parser("artifacts", help="write the committed generated files")
    artifacts.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1])
    artifacts.add_argument("--prune", action="store_true", help="remove other files there")
    setup = commands.add_parser("setup", help="build, load and start everything")
    setup.add_argument("--no-docker", action="store_true")
    setup.add_argument("--scale", type=int, default=1)
    setup.add_argument("--seed", type=int, default=SEED)
    setup.add_argument("--api-port", type=int, default=API_PORT)
    setup.add_argument("--sql-port", type=int, default=SQL_PORT)
    reset = commands.add_parser("reset", help="remove what setup made")
    mutate = commands.add_parser("mutate", help="change the legacy sources")
    kind = mutate.add_mutually_exclusive_group()
    kind.add_argument("--drift", action="store_true")
    kind.add_argument("--gap", action="store_true")
    serve = commands.add_parser("serve", help="run the touchpoint API in the foreground")
    serve.add_argument("--api-port", type=int, default=API_PORT)
    for command in (setup, reset, mutate, serve):
        command.add_argument("--root", type=Path, default=Path.cwd())
        command.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    """Run one command and return its exit code."""
    options = _parser().parse_args()
    try:
        if options.command == "artifacts":
            print("\n".join(run.artifacts(options.out, options.prune).lines))
            return 0
        root = Path(os.path.realpath(options.root))
        if options.command == "serve":
            run.serve(root, options.api_port)
            return 0
        if options.command == "setup":
            result = run.setup(
                root,
                docker=not options.no_docker,
                scale=options.scale,
                seed=options.seed,
                api_port=options.api_port,
                sql_port=options.sql_port,
            )
        elif options.command == "reset":
            result = run.reset(root)
        else:
            result = run.change(root, drift=options.drift, gap=options.gap)
    except HarnessError as error:
        if getattr(options, "json", False):
            body = {"error": {"message": str(error), "type": type(error).__name__}}
            print(json.dumps(body, indent=2, sort_keys=True))
        print(f"Error: {error}", file=sys.stderr)
        return error.exit_code
    if options.json:
        print(json.dumps(result.data, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        for line in result.lines:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
