# `signoff`: Approvals are not recorded, not bound to evidence, and an agent could approve

- **Status:** in-progress
- **Depends on:** [`oracle-protection`](oracle-protection.md)
- **SPEC:** 26, 27, D-041

## Problem
A human saying "looks good" in chat is not auditable. Approvals must name the role, be bound to the exact evidence they approved, and become invalid when that evidence changes.

## Why it matters
Sign-off is what turns a technically correct migration into an accepted one.

## Scope
- Governance profiles `solo` (this repository: signed-commit sign-offs, SGN-004) and `enterprise` (team-based `roles.yaml`, `principals.yaml`, `harness governance audit`, SGN-002, SGN-003, forge approvals against a mocked GitHub API)
- `harness governance codeowners`; `harness signoff request|record|status`
- Gates G1 to G6 wired into the state machine; wave sign-off
- `governance/` defaults: roles, approval matrix, policies, retention defaults (7 years evidence and sign-offs, 1 year logs)

## Solved when
- A gated transition is refused without a valid record
- A changed evidence hash invalidates a sign-off and regresses the state
- An agent principal is rejected
- `solo`: signed-commit approval works on the demo; the guard refuses `solo` with a non-synthetic connection
- `enterprise`: separation of duties holds against a mocked forge
- SPEC 24 criterion 13 passes, and the CODEOWNERS bullet of criterion 17 (generated from `roles.yaml`, GOV-004)

## Notes
- 2026-12-21, scope agreed with the owner: the other bullets of SPEC 24 criterion 17 belong elsewhere. GOV-001 goes to `access-and-privacy`, GOV-002 and GOV-003 to `standards`, OpenLineage events to `catalog-and-lineage`, and the MCP classification ceiling to `agent-runtime`.
- Decisions taken with the owner: a separate sign-off key in `governance/allowed_signers` for `solo`; SGN-004 judges a connection by where it really points (Q-044); `solo` and `enterprise` on one branch; `harness signoff check --apply` writes the regression and the guard fails while it is missing.

## Log
<!-- newest first: date, what changed, what is left -->
