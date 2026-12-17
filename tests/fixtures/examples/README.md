# Example project

A small, complete project in the layout of SPEC 4.1 for the demo migration RET-001. `harness lint` must pass on it.

- Most files are copies of `docs/examples/`. `tests/unit/test_examples_in_step.py` lists the pairs and fails when they differ: change both.
- The rest only completes the project, so that every reference resolves: short packs and platform profiles, the other metric fixtures and the sign-offs of earlier gates.
- All data is synthetic. Repeated digits stand for hashes of files that do not exist here.
- RET-001 records the real `oracle_hash` of its legacy side, contracts and parity block. After a wanted change to one of them, copy the new values from `harness state show RET-001 --json` into `docs/examples/migration.yaml` and the manifest here.
