"""AGENTS.md Part 2, the Agent Skills, the prompt and the Claude Code adapter (SPEC 16).

The texts are for any agent. What they tell it to run has to exist: a skill that names a command or
a tool that nobody built sends the agent looking for a way around.
"""

from __future__ import annotations

import json
import re
import shlex
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import typer
from mcp_support import TOOLS
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "agent" / "skills"
PROMPT = ROOT / "agent" / "prompts" / "migrate.md"
# SPEC 16.2.
NAMES = (
    *("migration-orient", "analyze-legacy-export", "classify-presentation"),
    *("draft-legacy-contract", "discover-and-enrich-sources", "author-ingestion-spec"),
    *("author-staging-transforms", "draft-target-contract-and-parity", "author-mart-transform"),
    *("diagnose-parity-failure", "author-report-spec", "prepare-migration-pr"),
)
VENDORS = re.compile(r"\b(claude|codex|gemini|copilot|windsurf|anthropic|openai)\b", re.IGNORECASE)
# A product, but `cursor` is a field of the ingestion spec too: only the name, outside of code.
CURSOR = re.compile(r"\bCursor\b")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
CODE = re.compile(r"```[^\n]*\n(.*?)```|`([^`\n]+)`", re.DOTALL)
# The first word of the tools: `get_x` in backticks is meant as a tool.
VERBS = sorted({name.partition("_")[0] for name in TOOLS if "_" in name})
TOOL = re.compile(rf"(?:{'|'.join(VERBS)})(?:_[a-z]+)+")


def skill(name: str) -> tuple[dict[str, Any], str]:
    """Frontmatter and body."""
    match = FRONTMATTER.match((SKILLS / name / "SKILL.md").read_text(encoding="utf-8"))
    assert match, f"{name}: no frontmatter"
    return YAML(typ="safe", pure=True).load(match[1]), match[2]


@cache
def text_named(name: str) -> str:
    """One text that an agent reads when it runs a migration."""
    if name == "migrate.md":
        return PROMPT.read_text(encoding="utf-8")
    if name != "AGENTS.md":
        return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    head, _, part_2 = (ROOT / name).read_text(encoding="utf-8").partition("\n## Part 2")
    assert head and part_2
    return part_2


def code(text: str) -> list[str]:
    """The lines of code blocks and the inline code."""
    lines: list[str] = []
    for block, inline in CODE.findall(text):
        lines += [inline] if inline else block.splitlines()
    return [line.strip().removeprefix("$ ") for line in lines if line.strip()]


SOURCES = (*NAMES, "migrate.md", "AGENTS.md")


# --- skills --------------------------------------------------------------------------------------


def test_the_skills_are_those_of_the_spec() -> None:
    assert sorted(path.name for path in SKILLS.iterdir() if path.is_dir()) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_a_skill_has_the_format_of_agent_skills(name: str) -> None:
    meta, body = skill(name)
    assert meta["name"] == name
    assert 40 <= len(meta["description"]) <= 1024, "an agent picks a skill by its description"
    assert len(body.split()) > 80, "a skill tells how to do the work"


def vendors_in(text: str) -> list[str]:
    """The products that a text names."""
    return VENDORS.findall(text) + CURSOR.findall(CODE.sub(" ", text))


def test_the_check_of_vendors_knows_a_product_from_a_field() -> None:
    assert vendors_in("Open it in Cursor, or in `claude`.") == ["claude", "Cursor"]
    assert vendors_in("Set `load.cursor`; the cursor is a column.") == []


@pytest.mark.parametrize("name", [*NAMES, "migrate.md"])
def test_no_text_is_for_one_vendor(name: str) -> None:
    assert vendors_in(text_named(name)) == []


@pytest.mark.parametrize("name", NAMES)
def test_the_adapter_shows_the_same_file(name: str) -> None:
    """`.claude/skills/<name>` is a link, not a copy that gets old."""
    shown = ROOT / ".claude" / "skills" / name / "SKILL.md"
    assert shown.is_file()
    assert shown.resolve() == (SKILLS / name / "SKILL.md").resolve()


# --- commands and tools --------------------------------------------------------------------------


def problem_with(line: str) -> str | None:
    """Why a `harness ...` line would fail to parse, or None."""
    from harness.cli import app

    words = shlex.split(line, comments=True)
    if words[:2] == ["uv", "run"]:  # `run` is also a command: `harness recon run`
        words = words[2:]
    assert words.pop(0) == "harness", line
    command: Any = typer.main.get_command(app)
    while hasattr(command, "commands") and words and not words[0].startswith("-"):
        name = words.pop(0)
        if name not in command.commands:
            return f"there is no command `{name}`"
        command = command.commands[name]
    options = {
        name: param
        for param in command.params
        if param.param_type_name == "option"
        for name in (*param.opts, *param.secondary_opts)
    }
    arguments = [param for param in command.params if param.param_type_name == "argument"]
    given = 0
    while words:
        name, _, value = words.pop(0).partition("=")
        if not name.startswith("-"):
            given += 1
        elif name not in {*options, "--help"}:
            return f"there is no option `{name}`"
        elif name in options and not value and not options[name].is_flag:
            words[:1] = []
    if given > len(arguments) and all(param.nargs != -1 for param in arguments):
        return f"it takes {len(arguments)} arguments, not {given}"
    return None


def test_the_check_of_commands_finds_a_wrong_one() -> None:
    assert problem_with("harness verify RET-001 --steps V1-V7") is None
    assert problem_with("harness state show RET-001") is None
    assert problem_with("uv run harness recon run --migration RET-001 --level L0") is None
    assert problem_with("harness oracle run RET-001") is None
    assert problem_with("harness recon run --depth L0")
    assert problem_with("harness recon run RET-001 --level L0"), "it takes no argument"
    assert problem_with("harness run RET-001")
    assert problem_with("harness state jump RET-001")
    assert problem_with("harness verify RET-001 --fast")


@pytest.mark.parametrize("name", SOURCES)
def test_every_harness_command_exists(name: str) -> None:
    lines = [line for line in code(text_named(name)) if re.match(r"(uv run )?harness\s", line)]
    problems = {line: found for line in lines if (found := problem_with(line))}
    assert problems == {}


@pytest.mark.parametrize("name", SOURCES)
def test_every_tool_that_is_named_exists(name: str) -> None:
    words = {re.split(r"[(\s]", item)[0] for item in code(text_named(name))}
    named = {word for word in words if TOOL.fullmatch(word)}
    assert named - TOOLS == set()


def test_the_skills_send_the_agent_to_the_tools_and_to_verify() -> None:
    everything = "\n".join(text_named(name) for name in NAMES)
    for tool in ("get_migration_context", "get_standards", "query_legacy", "request_state_change"):
        assert f"`{tool}" in everything, tool
    assert "harness verify" in everything


# --- AGENTS.md Part 2 and the prompt -------------------------------------------------------------


def test_part_2_is_complete() -> None:
    """SPEC 16.1: the protection matrix, what is done per state, Appendix D, and when to stop."""
    text = text_named("AGENTS.md")
    assert "This part is completed when" not in text
    states = ("extracted", "analyzed", "ingestion_ready", "specified", "implemented", "verified")
    assert [state for state in states if f"`{state}`" not in text] == []
    order = [
        *("grain", "filter", "time", "currency", "rounding", "null"),
        *("reference data", "ingestion", "legacy bug"),
    ]
    low = text.lower()
    start = low.index("diagnosis order")
    places = [low.find(word, start) for word in order]
    assert -1 not in places, dict(zip(order, places, strict=True))
    assert places == sorted(places)
    assert re.search(r"(two|2) failed verif", low)


def test_the_prompt_has_one_placeholder() -> None:
    text = PROMPT.read_text(encoding="utf-8")
    assert "{migration}" in text
    assert set(re.findall(r"\{[a-z_]+\}", text)) == {"{migration}"}
    assert "RET-001" not in text, "the prompt is for every migration"


# --- .mcp.json -----------------------------------------------------------------------------------


def test_the_project_starts_the_server_of_the_harness() -> None:
    data = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
    (server,) = data["mcpServers"].values()
    line = shlex.join([server["command"], *server["args"]])
    assert "harness mcp serve" in line
    assert problem_with(line[line.index("harness ") :]) is None
    assert "_URL" not in json.dumps(server.get("env", {})), "no address or secret in Git"


def test_the_policy_names_every_tool() -> None:
    """The owner wants names, no `*` (2026-12-29): a new tool is a decision, not a side effect."""
    policy = YAML(typ="safe").load(ROOT / "governance" / "policies" / "ai_usage.yaml")
    allowed = policy["mcp_tools_allowed_by_env"]
    assert set(allowed["dev"]) == TOOLS
    assert (allowed["uat"], allowed["prod"]) == ([], [])
