# `evals`: We cannot tell whether a new model or prompt makes agents better or worse

- **Status:** open
- **Depends on:** [`agent-runtime`](agent-runtime.md), [`telco-pack`](telco-pack.md), [`marketing-pack`](marketing-pack.md)
- **SPEC:** 17

## Problem
Agent quality must be measured on fixed tasks with reference solutions.

## Why it matters
Without evals, every change to skills or prompts is a guess.

## Scope
- Evals runner and reports over the 8 demo migrations

## Solved when
- `harness evals run --runner claude --pack retail-ecommerce` runs end to end when an API key is present

## Log
<!-- newest first: date, what changed, what is left -->
