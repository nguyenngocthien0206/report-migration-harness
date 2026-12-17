# `uat-and-environments`: There is no safe path from dev to production

- **Status:** open
- **Depends on:** [`signoff`](signoff.md), [`parity`](parity.md)
- **SPEC:** 27.3, 35, 36

## Problem
Without environments and a UAT package, "approved" means approved on a laptop.

## Why it matters
Users must see side-by-side numbers before go-live.

## Scope
- Environments `dev`, `uat`, `prod`; `harness promote` with hash-identity checks
- `harness uat package` (EN/VI) with presentation disposition, recon bridges and the sign-off checklist

## Solved when
- RET-001 moves `verified` to `uat` to `approved` with recorded G3 and G4 sign-offs, and the UAT package renders
- SPEC 24 criteria 14 and 16 (promotion part) pass
- SPEC 24 criterion 25 passes (presentation dispositions in the UAT package)

## Log
<!-- newest first: date, what changed, what is left -->
