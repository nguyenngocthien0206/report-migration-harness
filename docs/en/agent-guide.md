# Agent guide

How any coding agent works with the harness.

## Who decides what

An agent writes neutral files: analysis, contracts, specs and canonical SQL. The harness renders them, runs them and compares the result with the old report. Humans approve. No agent, whatever its vendor, can approve, sign or accept a difference.

| Part | File | Does |
| --- | --- | --- |
| Rules | `AGENTS.md`, Part 2 | What an agent may change, what done means in each state, the order of a parity diagnosis |
| Skills | `agent/skills/*/SKILL.md` | One recipe for each kind of work, in the open Agent Skills format |
| Tools | `harness mcp serve` | Context, masked data, checks and verify, for any client that speaks MCP |
| Refusals | `harness guard`, hooks, CI | Approved files stay as they are |
| Runner | `harness agent run` | Works without a person until verify is green or a human is needed |

## Work with an agent in a session

1. Install once: `uv sync --extra dev-all`, then `uv run harness demo setup`.
2. Check the policy in `governance/policies/ai_usage.yaml`. Without this file the data tools do not run.
3. Start your agent in the root of the project and ask for a migration, for example "Continue RET-001". The skill `migration-orient` finds out where it stands.
4. Read the result: `analysis.md`, the diff and `harness verify <ID>`. Then decide at the gate with `harness signoff`.

Claude Code needs no setup: `.claude/skills` links to `agent/skills`, `.mcp.json` starts the MCP server, and the hooks are in the project settings. Use `/run-migration <ID>`.

## The MCP server

`harness mcp serve` talks over stdio. It never writes to the repository and never deploys.

| Tools | For |
| --- | --- |
| `list_migrations`, `get_migration_context` | Where each migration stands and what blocks it |
| `get_contract`, `get_product`, `search_glossary`, `get_metric`, `get_reference_contract` | What the data means |
| `get_standards`, `get_platform_profile`, `list_bindings` | Which rules and tools apply |
| `discover_schema`, `query_legacy`, `query_target`, `profile_table`, `lineage` | Data, masked, and where it comes from |
| `check_sql`, `render_sql`, `plan`, `render` | A spec before it runs. `render` writes to `build/` only |
| `check_standards`, `verify` | The checks. `verify` works in the sandbox of the migration |
| `request_state_change` | Asks a human for the next state. It writes a request to `.harness/requests/` and changes nothing |

### Data that an agent sees

`max_unmasked_classification` in `ai_usage.yaml` is the ceiling. A column above it is masked in the table, before the query runs, so an alias, a function, a join or a `WHERE` sees only the masked value.

| Column | An agent gets |
| --- | --- |
| up to the ceiling | the value |
| `confidential`, above the ceiling | a hash. The same value has the same hash within one session, so joins and counts work |
| `restricted`, above the ceiling | `[redacted]` |
| without a classification, or in no contract | nothing: the column is left out, and a query that names it is refused |

- The classification comes from the contract on the base branch: `HARNESS_BASE_REF`, else `origin/main`, else `main`. It is read once per session. A draft can make a column stricter, not more open.
- A transform that is not approved yet opens nothing. Every column it writes is as sensitive as the columns it reads and the columns in its conditions, whatever its contract says. A rank counts as the column that orders it, and a row number as every column behind it. End the `order by` of a row number with the primary key of the table: when the table is built as approved, the number then counts as its order only, and the result is the same on every engine. A plain count, or grouping by a plain column, carries nothing. Two tables may be joined on the same sensitive key. Once the transform is on the base branch, its contract counts.
- `query_target` refuses a table that was built from other SQL than the project has now, by a build that failed, or by a transform that is gone. The tables it was built from count too. `.harness/builds/` keeps the record. Build the table again, or run `verify`.
- The evidence and the output of `verify` write `***` for the same columns.
- A query is one `SELECT` on known tables. It returns at most `agent.limits.max_rows` rows and stops after `timeout_seconds`.
- Error messages of the engine come back without values, here and in the commands of the CLI.

### What the masking does not cover

- It protects what goes through the MCP server. An agent with a shell can open files on the same machine. `AGENTS.md` forbids it, but nothing stops it technically, so keep only synthetic or approved data there.
- An agent sees which rows exist, how many there are and which masked values are equal. SQL Server returns rows in the order of their key when a query names no order; DuckDB tables are read in a random order. Review the SQL of an agent like any other code.
- It stops copies, renames and the usual ways to spell a value. It is no proof against somebody who builds SQL to infer values: real data also needs access policies in the database.
- An approved contract is believed. If a reviewed transform copies a confidential column and its contract calls the copy `internal`, the value is shown from then on. Review classifications together with the SQL.

### Policy and audit

| Field of `ai_usage.yaml` | Does |
| --- | --- |
| `environments_allowed_for_agents` | Other environments are refused |
| `mcp_tools_allowed_by_env` | Tools per environment, by name. A new tool stays closed until it is listed; `"*"` would open all |
| `llm_providers_allowed` | Which `provider` a runner may have |
| `logging` | Whether the prompts and responses of a run are kept |

`logging.tool_calls` switches nothing off: tool calls are always logged. Each one is one line in the audit log (`.harness/audit/`): tool, arguments, result, number of rows, masked columns. It holds no returned data and no secrets.

## Try an agent on a solved migration

`harness agent prepare RET-001` writes a copy of the last commit to a new folder next to the project. There the migration is `specified` again: the mart, the evidence, later sign-offs, the tests, the reference solutions and the Git history are left out. The copy is on the branch `rehearsal/ret-001`, so its `main` stays what was approved. Only a human can run the command.

```bash
uv run harness agent prepare RET-001
cd ../report-migration-harness-ret-001
uv sync --extra dev-all
```

The one commit of the copy is made and signed with your own Git settings, because a sign-off counts only in a commit that its approver signed. The command warns when G2 does not count there.

It warns when you keep a key only for sign-offs, as [lifecycle](lifecycle.md) proposes, because Git signs with your everyday key. Sign the commit again with the sign-off key, in the copy and before the agent starts:

```bash
git -c gpg.format=ssh -c user.signingKey="$HOME/.ssh/harness_signoff" commit --amend --no-edit -S
git branch -f main HEAD
uv run harness signoff status RET-001
```

Open the copy in a new window, start the agent there and ask for RET-001. The original does not change. Delete the copy when you are done. If the project is public, an agent with web access can still find the old solution online.

## Run without a person

```bash
uv run harness agent run RET-001 --runner claude
uv run harness agent batch RET-001 RET-002 --runner claude --jobs 2
```

Each run has a Git worktree in `.harness/worktrees/` and a branch `agent/<id>/<run>`, both from the last commit. After every answer of the agent, the harness of the main checkout judges the work and sends the open findings back as the next prompt.

The judge trusts nothing in the worktree, nor the Git settings that it shares with the main checkout. It stops what the agent left running, puts the files of the agent into a fresh clone, takes the source data from the main checkout, and runs the guard and verify there. Files that Git ignores do not count. When a file changes while it is judged, the run ends. Verify runs inside the budget too.

The agent still runs as your user. This finds mistakes and shortcuts; it is no wall against a program that attacks your machine. Processes that clear their variables are found on Linux only.

| `stop` | Means | Next |
| --- | --- | --- |
| `green` | every step of verify passed | review the branch, then the gate |
| `same_symptom` | two red verifies in a row with the same findings | read `analysis.md` and decide |
| `max_iterations`, `budget` | a limit of `agent.limits` was reached | look at the last findings |
| `guard_violation` | an approved file or the rules of the run changed, or a file changed while it was judged | do not merge; find out why |
| `agent_failed` | the command of the agent ended with an error | read `response.txt` |

- Exit 0 only for `green`. Nothing is approved, pushed or merged.
- A run starts only from `specified` or `implemented`, only when `ai_usage.yaml` allows the provider, and never while the main checkout is in build mode.
- `.harness/runs/<run>/` keeps `run.json`, the audit lines and, for each iteration, the prompt, the response and the result of verify. Git ignores it. The values of secrets are cut out: those that `harness.yaml` names, those in variables such as `*_KEY` or `*_TOKEN`, and passwords in URLs.
- The worktree has no `evals/reference`, but it shares the Git history with the main checkout, so `git show` still finds a reference solution. To test an agent on a solved migration, use `harness agent prepare`.
- Remove a worktree with `git worktree remove <folder>` when the branch is merged or dropped.

### Runners

A runner is a command in `harness.yaml`:

```yaml
agent:
  limits: {max_rows: 1000, timeout_seconds: 60, max_iterations: 5, budget_minutes: 45}
  runners:
    my-agent: {provider: my-provider, cmd: "my-agent --headless", prompt_via: stdin}
```

`prompt_via` is `stdin`, `argument` (the prompt is the last argument) or `file` (the last argument is the path of a file with the prompt). Do not use a flag that switches off all permission checks, hooks or skills. Allow only what the work needs: file edits, `uv run harness`, a few `git` commands and the MCP tools.

The runner `claude` follows the documented flags, checked on 2026-12-28. No automated test calls a real model.

## Other agents

Any agent that reads files and runs commands can work here. These are examples from the vendor docs of 2026-12-28, not tested with this project. Sources are in [`REFERENCES.md`](../REFERENCES.md).

| | Codex CLI | Gemini CLI | Copilot CLI |
| --- | --- | --- | --- |
| Without a person | `codex exec -` | `gemini -p "<prompt>"` | `copilot -p "<prompt>"` |
| `AGENTS.md` | read by default | name it in `context.fileName` | read by default |
| Skills | link `.agents/skills/<name>` | link `.agents/skills/<name>` | finds `.claude/skills` |
| MCP server | `.codex/config.toml` | `.gemini/settings.json` | `.mcp.json` |

The command of the MCP server is `uv run --extra dev-all harness mcp serve --root <project>`.

An agent of another vendor does not run the hooks of Claude Code. Set `HARNESS_AGENT=1` for it, so that the harness knows it as an agent, and let `harness guard` in CI check its branch. The runner sets the variable itself.
