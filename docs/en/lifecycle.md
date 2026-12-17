# Migration lifecycle

States, gates and what is protected in each state.

## States

A migration moves forward one state at a time. Some states are behind a gate, which needs a sign-off by humans.

| State | Meaning | Gate | Protected from here |
| --- | --- | --- | --- |
| `inventoried` | the migration folder exists | | |
| `extracted` | the legacy bundle is valid | | legacy bundle and legacy SQL |
| `analyzed` | the analysis is done | G1 | legacy contract, manifest block `legacy`, emulation, snapshots |
| `ingestion_ready` | ingestion and staging are ready | | ingestion specs, `sys`, `land` and `in` contracts, staging transforms |
| `specified` | the target is specified | G2 | target contract, parity, accepted differences, reconciliations |
| `implemented` | the mart is built | | |
| `verified` | all checks are green | G3 | |
| `uat` | the business is testing | | |
| `approved` | the business accepted | G4 | |
| `shadow` | old and new run side by side | | |
| `cut_over` | the new report is live | G5 | |
| `retired` | the old report is gone | G6 | |

Two more states exist: `blocked`, and `retire_without_migration` (gate G6) for a report that nobody needs.

## Commands

```bash
uv run harness state show RET-001
uv run harness state set RET-001 extracted
uv run harness state set RET-001 blocked --note "Waiting for the owner."
```

- `state show` lists what still blocks the next state and which files are protected.
- `state set` is the only way to change a state. It writes `status` and adds a line to `history`.
- Moving back to an earlier state needs `--note`.
- An agent never passes a gate and never moves a migration back.

Some entry criteria cannot be checked yet. Until the problem that adds the check is solved, the harness refuses these states instead of trusting you. Today only `inventoried` to `extracted`, `blocked` and moving back work.

## Oracles

An oracle is what a migration is graded against: the legacy SQL, the legacy and target contracts, the parity block, control figures and metric fixtures. An agent that fails a check must fix its own work, never the oracle.

Three layers protect oracles:

| Layer | When | What it does |
| --- | --- | --- |
| `harness guard --hook --path FILE` | before an agent edits a file | blocks the edit |
| `harness lint` | after an edit, and in verification | compares the recorded `oracle_hash` with the files (`V2/oracle`) |
| `harness guard --base main` | in CI, for a pull request | blocks the change without the label `oracle-change-approved` |

CI decides from the base branch. A pull request that also lowers the state, moves the folder or points to another contract is still blocked.

In build mode, which only a human sets, the hook lets demo oracles be edited. CI ignores that mode.

## Change an approved oracle

1. Agree with the owner that the oracle is wrong, and write the reason in `analysis.md`.
2. A human moves the migration back, for example `harness state set RET-001 extracted --note "..."`.
3. Change the files.
4. Enter the states again. This needs the sign-offs again and records a new `oracle_hash`.
5. Open a pull request. The owner adds the label `oracle-change-approved`.

To let an agent make the change of step 3, merge step 2 first or use build mode: the hook also looks at the base branch.
