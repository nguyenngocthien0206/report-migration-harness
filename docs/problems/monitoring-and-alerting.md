# `monitoring-and-alerting`: Nobody notices when a migrated pipeline breaks

- **Status:** open
- **Depends on:** [`reconciliation`](reconciliation.md)
- **SPEC:** 28

## Problem
After go-live, freshness, volume, schema drift and recon breaks must be watched and routed.

## Why it matters
Trust is lost the first time users find a problem before you do.

## Scope
- Monitoring bindings `builtin` and `soda` with monitors derived from contracts, recon and metrics; conformance
- Alerting `email`, `slack`, `webhook` with routing, dedupe, throttling, silences; test doubles only in dev
- Opt-in `alerts` profile in `demo/docker-compose.yml` (Mailpit or SMTP test double), pinned in `demo/images.lock` (moved from `legacy-estate`)

## Solved when
- SPEC 24 criterion 15 passes

## Notes
- Verification checkpoint Q-017 is answered here.
- From `signoff` (decided with the owner on 2026-12-21): telling owners and approvers that a sign-off was invalidated and the migration moved back belongs here. `harness signoff check --apply` already writes the audit events `signoff_invalidated` and `state_regressed` to `.harness/audit/audit.jsonl`; route them to the owner's channel.

## Log
<!-- newest first: date, what changed, what is left -->
