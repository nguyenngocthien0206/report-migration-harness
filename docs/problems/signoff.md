# `signoff`: Approvals are not recorded, not bound to evidence, and an agent could approve

- **Status:** open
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
- SPEC 24 criteria 13 and 17 pass

## Log
<!-- newest first: date, what changed, what is left -->
