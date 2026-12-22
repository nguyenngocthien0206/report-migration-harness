# `access-and-privacy`: Access rules and personal data handling are undefined

- **Status:** open
- **Depends on:** [`transforms`](transforms.md), [`signoff`](signoff.md)
- **SPEC:** 26.3, 37

## Problem
Who may see what, and where personal data flows, must be declared once and enforced on every platform.

## Why it matters
Privacy mistakes are the costliest kind.

## Scope
- Access policy bindings: `sql_grants` on the reference engine plus platform renders; policy conformance
- Privacy scanner, personal data inventory, erasure plan
- Parameter sets `vn_pdpl` and `eu_gdpr` (structure with example values, D-039, D-041)
- Standards plugins for GOV-001, PRV-001 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- Policy conformance is green
- SPEC 24 criterion 23 passes
- GOV-001 passes (SPEC 24 criterion 17, moved here from `signoff`)

## Notes
- From `signoff`: `governance/policies/retention.yaml` has `standard_7y` and `audit_long`, but nothing assigns evidence, sign-off records or the audit log to a class yet, and SPEC 36 also asks for logs (agent and run logs, `ai_usage.logging`) with a shorter retention. Assign the classes and add the log class here.

## Log
<!-- newest first: date, what changed, what is left -->
