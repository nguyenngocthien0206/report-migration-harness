---
name: migration-orient
description: Find out where a report migration stands and plan the next step. Use at the start of every session on a migration such as RET-001, after a break, or when you do not know what to do next.
---

# Orient yourself in a migration

Do this before you write anything. It takes a few calls and prevents work on the wrong state.

## Steps
1. Call `get_migration_context` with the migration id, or run `harness state show <ID>`. Read:
   - `status` and `next_state`: what is approved, and what comes next
   - `blockers`: what is still missing, in the words of the harness
   - `files`: every file the migration uses
   - `verify`: the last run, and whether it still fits the files
2. Read `analysis.md`. Its "Parity diagnosis log" says what was tried before. Do not repeat it.
3. Read the contracts the migration names with `get_contract`. Never guess what a column means.
4. Read the rules for the kind of file you will write with `get_standards`.
5. Pick the skill for the next state:

| Next state | Work | Skill |
| --- | --- | --- |
| `extracted` | bundle of the legacy object | run `harness extract <ID>` |
| `analyzed` | analysis, legacy contract | `analyze-legacy-export`, `classify-presentation`, `draft-legacy-contract` |
| `ingestion_ready` | sources, ingestion, staging | `discover-and-enrich-sources`, `author-ingestion-spec`, `author-staging-transforms` |
| `specified` | target contract, parity, recons | `draft-target-contract-and-parity` |
| `implemented` | mart transform | `author-mart-transform` |
| `verified` | every step of verify green | `diagnose-parity-failure`, `author-report-spec`, then `prepare-migration-pr` |

## Result
A plan of at most ten lines: the state, what blocks the next one, the files you will write, and how you
will know that it is done.

## Stop and ask when
- the oracle changed since its approval, or `blockers` names a file that you may not edit
- the next step is a gate (G1 to G6): a human signs it
- the spec, a standard and the legacy definition contradict each other
