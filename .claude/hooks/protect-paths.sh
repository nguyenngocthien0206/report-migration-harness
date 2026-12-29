#!/usr/bin/env bash
# PreToolUse hook: block edits to protected paths (SPEC Appendix C, D-014).
# Exit 2 blocks the tool call and shows stderr to Claude. Exit 0 allows it.
#
# Modes (set with .claude/mode.sh, which writes the "env" block of .claude/settings.local.json;
# the hook reads the process environment first, then that file, so it works the same in the
# terminal CLI and in the VS Code extension):
#   HARNESS_MODE=build       building the harness: demo oracles and fixtures may be created and edited.
#   unset / any other value  runtime: oracle files already approved on the base branch are read-only.
# Always protected: docs/SPEC.md and docs/DECISIONS.md (unless HARNESS_ALLOW_SPEC_EDIT=1),
# and the agent configuration itself (.claude/settings*.json, .claude/hooks/, .claude/mode.sh).
# Once the harness CLI exists (after `oracle-protection` is solved), the state-aware policy comes from `harness guard --hook`,
# so the same rules serve every agent vendor; the static list below is only a fallback.
set -euo pipefail

python3 -c '
import fnmatch, json, os, subprocess, sys

data = json.load(sys.stdin)
tool_input = data.get("tool_input") or {}
path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
if not path:
    sys.exit(0)

root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root)).replace(os.sep, "/")
if rel.startswith(".."):
    # A link outside the project may point to a file inside it: judge the real target.
    real = os.path.relpath(os.path.realpath(path), os.path.realpath(root)).replace(os.sep, "/")
    if real.startswith(".."):
        sys.exit(0)
    rel = real

def setting(name):
    value = os.environ.get(name)
    if value is not None:
        return value
    try:
        with open(os.path.join(root, ".claude", "settings.local.json"), encoding="utf-8") as fh:
            return str((json.load(fh).get("env") or {}).get(name, ""))
    except (OSError, ValueError):
        return ""

def block(reason):
    sys.stderr.write(
        "BLOCKED by protect-paths hook: " + rel + "\n" + reason + "\n"
        "Do not work around this hook (no shell redirects, no sed on protected paths). "
        "Explain why the change is needed and ask the human.\n"
    )
    sys.exit(2)

if rel.startswith(".claude/settings") or rel.startswith(".claude/hooks/") or rel == ".claude/mode.sh":
    block("Agent configuration and harness modes are changed only by the human (.claude/mode.sh).")

if rel in ("docs/SPEC.md", "docs/DECISIONS.md") and setting("HARNESS_ALLOW_SPEC_EDIT") != "1":
    block("SPEC and DECISIONS change only on explicit human request. Propose the change in your summary.")

if setting("HARNESS_MODE") == "build":
    sys.exit(0)

# Written only by harness commands, never through an agent file tool (MOD-005, SPEC 27).
if rel.startswith("build/"):
    block("build/ holds rendered artifacts. Change the neutral spec and re-render instead.")
if fnmatch.fnmatch(rel, "migrations/*/evidence/*") or fnmatch.fnmatch(rel, "migrations/*/evidence/**"):
    block("Evidence is written only by `harness verify`.")
if fnmatch.fnmatch(rel, "migrations/*/signoffs/*"):
    block("Sign-off records are written only by `harness signoff` and count only with a forge approval by the named principal.")

# State-aware policy from the harness (preferred).
try:
    res = subprocess.run(
        ["uv", "run", "--quiet", "harness", "guard", "--hook", "--path", rel],
        cwd=root, capture_output=True, text=True, timeout=60,
    )
    # Protocol (SPEC 16.4): allow = exit 0 + "guard-hook-ok" on stdout;
    # block = exit 2 + "guard-hook-block" on stderr. Anything else means the CLI is unavailable.
    if res.returncode == 2 and "guard-hook-block" in res.stderr:
        block(res.stderr.replace("guard-hook-block", "").strip() or "harness guard rejected this path for the current state.")
    if res.returncode == 0 and "guard-hook-ok" in res.stdout:
        sys.exit(0)
except (FileNotFoundError, subprocess.TimeoutExpired):
    pass

# Static fallback: oracle files that already exist on the base branch are approved, hence read-only.
# The state is unknown here, so files that only some states protect are blocked as well.
ORACLES = [
    "migrations/*/legacy/*", "migrations/*/legacy/**",
    "migrations/*/evidence/*", "migrations/*/evidence/**",
    "migrations/*/signoffs/*",
    "catalog/contracts/**",
    "ingestion/**", "transforms/staging/**",
    "inventory/sources/*", "inventory/sources/**",
    "reconciliations/**",
    "packs/*/metrics/fixtures/**",
    "evals/reference/**",
    "standards/waivers.yaml",
    "governance/legal_holds.yaml",
    "governance/policies/purposes.yaml",
]
if any(fnmatch.fnmatch(rel, pat) for pat in ORACLES):
    base = os.environ.get("HARNESS_BASE_REF", "main")
    on_base = subprocess.run(["git", "cat-file", "-e", base + ":" + rel], cwd=root, capture_output=True).returncode == 0
    if on_base:
        block("Protected oracle already approved on " + base + ". Changes need owner approval and label oracle-change-approved.")
sys.exit(0)
'
