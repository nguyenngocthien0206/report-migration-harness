#!/usr/bin/env bash
# PreToolUse hook for Bash: stop the agent from changing harness modes or its own configuration
# through the shell, and from editing protected files with shell redirects.
# Exit 2 blocks the command and shows stderr to Claude. Exit 0 allows it.
# This is defense in depth, not a sandbox: the real enforcement is `harness guard` in CI.
set -euo pipefail

python3 -c '
import json, re, sys

data = json.load(sys.stdin)
cmd = (data.get("tool_input") or {}).get("command") or ""

rules = [
    (r"settings(\.local)?\.json", "Agent settings are changed only by the human."),
    (r"\.claude/(hooks/|mode\.sh)", "Hooks and .claude/mode.sh are run and changed only by the human."),
    (r"HARNESS_MODE\s*=|HARNESS_ALLOW_SPEC_EDIT\s*=|export\s+HARNESS_", "Harness modes are set only by the human with .claude/mode.sh."),
    (r"(>|>>|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b)[^|;&]*docs/(SPEC|DECISIONS)\.md", "SPEC and DECISIONS change only through /change-request."),
]
for pattern, reason in rules:
    if re.search(pattern, cmd):
        sys.stderr.write("BLOCKED by guard-bash hook: " + reason + "\nAsk the human instead of working around this hook.\n")
        sys.exit(2)
sys.exit(0)
'
