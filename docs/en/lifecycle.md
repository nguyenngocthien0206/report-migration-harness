# Migration lifecycle

States, gates and what is protected in each state.

## States

A migration moves forward one state at a time. Some states are behind a gate, which needs a sign-off by humans.

| State | Meaning | Gate | Protected from here |
| --- | --- | --- | --- |
| `inventoried` | the migration folder exists | | |
| `extracted` | the legacy bundle is valid | | legacy bundle and legacy SQL |
| `analyzed` | the analysis is done | G1 | legacy contract, manifest block `legacy`, emulation, snapshots |
| `ingestion_ready` | ingestion and staging are ready | G2 | ingestion specs, `sys`, `land` and `in` contracts, staging transforms |
| `specified` | the target is specified | G2 | target contract, parity, accepted differences, reconciliations |
| `implemented` | the mart is built | | |
| `verified` | all checks are green | G3 | |
| `uat` | the business is testing | | |
| `approved` | the business accepted | G4 | |
| `shadow` | old and new run side by side | | |
| `cut_over` | the new report is live | G5 | |
| `retired` | the old report is gone | G6 | |

Two more states exist: `blocked`, and `retire_without_migration` (gate G6) for a report that nobody needs.

The bundle and the legacy SQL are read-only for agents as soon as they are on `main`, even in `inventoried`. To extract again, start from a branch where they are not merged yet, or use the label.

## What the manifest needs in each state

`migration.yaml` grows with the migration. A field is required from the state that creates it, and in every later one:

| From | Fields |
| --- | --- |
| `inventoried` | `id`, `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`, `status`, `history`, `legacy.system`, `legacy.tool`, `legacy.object`, `legacy.dataset` |
| `extracted` | `legacy.bundle` |
| `analyzed` | `legacy.contract`, `legacy.oracle.mode`, `presentation`, `distribution` (may be empty) |
| `ingestion_ready` | `ingestion`, `transforms`, `target.inputs` |
| `specified` | `target.product`, `target.contract`, `target.platforms`, `parity`, `reconciliations`, `accepted_differences` (may be empty) |
| `implemented` | `target.transform` |
| `uat` | `uat.cases` |

- You may fill in a field earlier. `harness lint` then checks it like any other value.
- `harness lint` and `harness state set` name each field that is missing.
- A `blocked` migration needs what it needed before the block.

## Commands

```bash
uv run harness state show RET-001
uv run harness state set RET-001 extracted
uv run harness state set RET-001 blocked --note "Waiting for the owner."
```

- `state show` lists what still blocks the next state and which files are protected.
- Change a state only with `state set`. It writes `status` and adds a line to `history`.
- Moving back to an earlier state needs `--note`. In a pull request it also needs the label, because it opens approved files.
- An agent never passes a gate, never moves a migration back, and never returns to a state behind a gate after `blocked`.
- The harness knows an agent by `--by agent:...`, or by the environment variables `CLAUDE_CODE_CHILD_SESSION` (set by Claude Code) and `HARNESS_AGENT` (set it for other agents).

A state written by hand is only partly detected: CI sees a step back, and lint sees a missing `oracle_hash`. A step forward without a sign-off is detected once `signoff` is solved.

Some entry criteria cannot be checked yet. Until the problem that adds the check is solved, the harness refuses these states instead of trusting you. Today only `inventoried` to `extracted`, `blocked` and moving back work.

## Oracles

An oracle is what a migration is graded against: the legacy SQL, the legacy and target contracts, the parity block, control figures and metric fixtures. An agent that fails a check must fix its own work, never the oracle.

Three layers protect oracles:

| Layer | When | What it does |
| --- | --- | --- |
| `harness guard --hook --path FILE` | before an agent edits a file | blocks the edit |
| `harness lint` | after an edit | compares the recorded `oracle_hash` with the files (`V2/oracle`) |
| `harness guard --base main` | in CI, for a pull request | blocks the change without the label `oracle-change-approved` |

CI decides from the base branch. A pull request that also lowers the state, moves the folder or points to other approved inputs is still blocked. So is a new file that takes the id of an approved one, or of a generated reconciliation.

The hook compares with `main`. Set `HARNESS_BASE_REF` if your approved branch has another name.

In build mode, which only a human sets, the hook lets demo oracles be edited. CI ignores that mode.

## Change an approved oracle

1. Agree with the owner that the oracle is wrong, and write the reason in `analysis.md`.
2. A human moves the migration back, for example `harness state set RET-001 extracted --note "..."`.
3. Change the files.
4. Enter the states again. This needs the sign-offs again and records a new `oracle_hash`.
5. Open a pull request. The owner adds the label `oracle-change-approved`.

To let an agent make the change of step 3, merge step 2 first or use build mode: the hook also looks at the base branch.
