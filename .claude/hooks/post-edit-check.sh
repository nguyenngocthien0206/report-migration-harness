#!/usr/bin/env bash
# PostToolUse hook: lint neutral artifacts right after they are edited.
# Exit 2 shows stderr to Claude (the edit already happened). Silent no-op until the harness CLI exists (after `artifact-validation` is solved).
set -uo pipefail

python3 -c '
import json, os, subprocess, sys

data = json.load(sys.stdin)
path = (data.get("tool_input") or {}).get("file_path") or ""
if not path:
    sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root)).replace(os.sep, "/")

WATCHED = ("catalog/", "ingestion/", "transforms/", "pipelines/", "migrations/", "packs/",
           "standards/", "platforms/", "reconciliations/", "monitors/", "governance/",
           "reference_data/", "deliveries/", "reports/", "infrastructure/", "waves/")
if not rel.startswith(WATCHED) or not rel.endswith((".yaml", ".yml", ".sql")):
    sys.exit(0)

try:
    res = subprocess.run(["uv", "run", "--quiet", "harness", "lint", rel],
                         cwd=root, capture_output=True, text=True, timeout=90)
except (FileNotFoundError, subprocess.TimeoutExpired):
    sys.exit(0)

if res.returncode == 1:
    sys.stderr.write("harness lint found problems in " + rel + ":\n" + res.stdout[-4000:] + res.stderr[-2000:] + "\n")
    sys.exit(2)
sys.exit(0)
'
