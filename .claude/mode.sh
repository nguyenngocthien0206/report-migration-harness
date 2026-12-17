#!/usr/bin/env bash
# Switch harness modes for Claude Code (terminal CLI or VS Code extension).
# Run it yourself in a terminal at the repository root; the agent is blocked from running it.
#
#   .claude/mode.sh build      building the harness (solving problems): demo oracles and fixtures editable
#   .claude/mode.sh runtime    running a migration as an agent would: approved oracles read-only
#   .claude/mode.sh spec-on    allow edits to docs/SPEC.md and docs/DECISIONS.md (after /change-request is approved)
#   .claude/mode.sh spec-off   lock SPEC and DECISIONS again
#   .claude/mode.sh show       print the current mode
#
# The values live in the "env" block of .claude/settings.local.json (git-ignored, per worktree).
# The protect-paths hook reads that file directly, so a change applies to the next tool call.
# Start a new Claude Code conversation afterwards so `echo $HARNESS_MODE` also shows the new value.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
action="${1:-show}"

python3 - "$action" <<'PY'
import json, os, sys

action = sys.argv[1]
path = os.path.join(".claude", "settings.local.json")
try:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
except (OSError, ValueError):
    data = {}
env = data.setdefault("env", {})

if action == "build":
    env["HARNESS_MODE"] = "build"
elif action == "runtime":
    env.pop("HARNESS_MODE", None)
elif action == "spec-on":
    env["HARNESS_ALLOW_SPEC_EDIT"] = "1"
elif action == "spec-off":
    env.pop("HARNESS_ALLOW_SPEC_EDIT", None)
elif action != "show":
    sys.exit("usage: .claude/mode.sh build|runtime|spec-on|spec-off|show")

if action != "show":
    if not env:
        data.pop("env")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")

mode = env.get("HARNESS_MODE") or "runtime"
spec = "unlocked" if env.get("HARNESS_ALLOW_SPEC_EDIT") == "1" else "locked"
print(f"HARNESS_MODE={mode}  SPEC/DECISIONS={spec}  ({os.path.abspath(path)})")
PY
