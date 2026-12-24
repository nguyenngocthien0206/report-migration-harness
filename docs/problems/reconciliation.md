# `reconciliation`: Totals do not tie out, and nobody can explain the difference

- **Status:** solved
- **Depends on:** [`ingestion`](ingestion.md), [`transforms`](transforms.md)
- **SPEC:** 25

## Problem
Row counts drift between source and landing, mart totals differ from staging, and business control figures are checked by hand.

## Why it matters
Finance does not accept "parity passed"; they accept a bridge that explains every number.

## Scope
- Recon engine with L0 (auto-generated after ingestion), L1, L2 with bridges, L4 against control figures
- Break store (`file`), `harness recon run|report`, `harness breaks`
- Verify step V13 (moved from `parity`, owner 2026-12-23)
- Standards plugins for REC-001, REC-003 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- An L0 recon passes after ingestion; `harness demo mutate --gap` produces a break with partition detail
- An L2 bridge explains the difference between staging and mart totals (cancelled and deleted orders) exactly
- An L4 mismatch against a control figure creates a break
- SPEC 24 criterion 12 passes

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-24: the owner marked the problem solved. Full suite 8981 passed, 2 skipped.
- 2026-12-24: built the recon engine in `harness.core.recon` (generated L0, L1 and L2, L0 per partition, bridges, control figures judged by their sign-off), the `file` break store, `harness recon generate|run|report`, `harness breaks list|show|update`, V13 with `evidence/recon.md`, the checks for `ingestion_ready`, the gate block by critical breaks, `guard/override`, REC-001 and REC-003, the root L2 of RET-001 and `governance/policies/change.yaml`, Q-104 to Q-110. spec-guardian blocked once: measures that are no numbers and empty sides were green, and one recon with an error lost the breaks of the run; also a silent wait for the next load, a store that a line separator broke, a classified value in the tolerance, noise of doubles, and the domain of who accepts. All fixed. The second review passed with five follow-ups (large totals with cents, an invalid recon file that stopped every recon, three small ones), fixed as well. Left for `industry-packs`: recons of the other migrations, the generated L2 and signed control figures at the root (criterion 12 for all demo migrations).
- 2026-12-24: plan approved. Owner decisions: the root gets a hand-written L2 for RET-001 now, and `industry-packs` replaces it with the generated one when the mart names a metric; L4 is proven in a test project, and the root gets a signed control figure when a migration reaches G2 (`industry-packs`), so criterion 12 for all demo migrations completes there; an accepted break never turns V13 green, it only stops the SLA clock and the gate block.
