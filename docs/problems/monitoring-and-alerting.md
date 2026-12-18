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

## Log
<!-- newest first: date, what changed, what is left -->
