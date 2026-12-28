# Migration lifecycle

States, gates and what is protected in each state.

## States

A migration moves forward one state at a time. Some states are behind a gate, which needs a sign-off by humans.

| State | Meaning | Gate | Protected from here |
| --- | --- | --- | --- |
| `inventoried` | the migration folder exists | | |
| `extracted` | the legacy bundle is valid | | legacy bundle and legacy SQL |
| `analyzed` | the analysis is done | G1 | legacy contract, manifest block `legacy`, emulation, snapshots |
| `ingestion_ready` | ingestion and staging are ready | G2 | ingestion specs, `sys`, `land` and `in` contracts, staging transforms |
| `specified` | the target is specified | G2 | target contract, parity, accepted differences, reconciliations |
| `implemented` | verify ran on the current files | | |
| `verified` | all checks are green | G3 | |
| `uat` | the business is testing | | |
| `approved` | the business accepted | G4 | |
| `shadow` | old and new run side by side | | |
| `cut_over` | the new report is live | G5 | |
| `retired` | the old report is gone | G6 | |

Two more states exist: `blocked`, and `retire_without_migration` (gate G6) for a report that nobody needs.

The bundle and the legacy SQL are read-only for agents as soon as they are on `main`, even in `inventoried`. To extract again, start from a branch where they are not merged yet, or use the label.

## What the manifest needs in each state

`migration.yaml` grows with the migration. A field is required from the state that creates it, and in every later one:

| From | Fields |
| --- | --- |
| `inventoried` | `id`, `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`, `status`, `history`, `legacy.system`, `legacy.tool`, `legacy.object`, `legacy.dataset` |
| `extracted` | `legacy.bundle` |
| `analyzed` | `legacy.contract`, `legacy.oracle.mode`, `presentation`, `distribution` (may be empty) |
| `ingestion_ready` | `ingestion`, `transforms`, `target.inputs` |
| `specified` | `target.product`, `target.contract`, `target.platforms`, `parity`, `reconciliations`, `accepted_differences` (may be empty) |
| `implemented` | `target.transform` |
| `uat` | `uat.cases` |

- You may fill in a field earlier. `harness lint` then checks it like any other value.
- `harness lint` and `harness state set` name each field that is missing.
- A `blocked` migration needs what it needed before the block.

## Commands

```bash
uv run harness state show RET-001
uv run harness state set RET-001 extracted
uv run harness state set RET-001 blocked --note "Waiting for the owner."
```

- `state show` lists what still blocks the next state and which files are protected.
- Change a state only with `state set`. It writes `status` and adds a line to `history`.
- Moving back to an earlier state needs `--note`. In a pull request it also needs the label, because it opens approved files.
- An agent never passes a gate, never moves a migration back, and never returns to a state behind a gate after `blocked`.
- The harness knows an agent by `--by agent:...`, or by the environment variables `CLAUDE_CODE_CHILD_SESSION` (set by Claude Code) and `HARNESS_AGENT` (set it for other agents).

A state written by hand is only partly detected: CI sees a step back, and lint sees a missing `oracle_hash`. `harness signoff status` shows a gate passed without a valid record.

Some entry criteria cannot be checked yet. Until the problem that adds the check is solved, the harness refuses these states instead of trusting you. Today `extracted`, `analyzed` (with a valid G1 record), `ingestion_ready` (after `harness verify` showed V4 and every L0 and L1 passing on the current files), `implemented` (after `harness verify` ran on the current files), `verified` (with a valid G3 record and every step passed), `blocked`, `retire_without_migration` and moving back work.

## Verify

`harness verify` runs the checks of SPEC 11 on one migration, in a sandbox of its own, and writes its evidence. The manifest names what it checks: `ingestion`, `transforms` and `target`. You may fill them in before `ingestion_ready`.

```bash
uv run harness demo setup
uv run harness verify RET-001 --steps V1-V7
uv run harness verify RET-001 --steps V1-V7 --binding transform=dbt --json
```

| Step | Checks |
| --- | --- |
| V1 standards | `harness standards check` on the files of the migration. Waived findings do not count. |
| V2 integrity | Lint, the manifest fields of the current state, the recorded oracle hash, and a postfilter for pivot filters (from `extracted`). |
| V3 canonical SQL | `harness sql check` on the SQL of every transform. |
| V4 ingestion | Every table that the legacy lineage reads has an ingestion spec (from `extracted`), or an entry of `legacy.upstream` says what replaces it: a transform for every ETL procedure that fills the table, whose own sources then need an ingestion spec, reference data for a lookup table (Q-120), or an ingestion spec that loads the same data from its files or API (`ingest_output`, Q-124). Every full ingestion binding lands the source in the sandbox, L0 passes, and all bindings land the same rows. With one full binding only, a warning says that nothing was compared. |
| V5 build | Render and build every transform with the chosen binding. A transform that is not built fails the step: the engine's message for a SELECT it refuses (an unknown column, a failing cast), or a pointer to V6 for columns that differ from the contract. |
| V5b equivalence | Build with the other full transform binding and compare every relation row by row. With one full binding only, a warning says that nothing was compared. |
| V6 schema | Every relation against its contract: columns, types, required, grain. A missing column names the SQL file to fix. |
| V7 quality | The ODCS quality rules of the contracts and the pack checks they name. Only findings of severity `error` fail the step. |
| V8 metric conformance | For every mart column with `harness.metricRef`, on every fixture of the metric: the fixture rows go into the `in.*` contracts that implement the metric's entity (`harness.implementsReference`, mapped through `harness.columnMap`), the transforms up to the mart run as canonical SQL in memory, and the mart column is compared with `expected` at fixture-total level (Q-088). The metric also runs through `bindings.semantic.default`. Only the `in.*` inputs the mart reads count: exactly one per entity, with the major of the reference contract. Findings: `V8/fixture`, `V8/binding`, `V8/metric`; a binding whose tool is not installed gives a `V8/binding` warning and is left out. Needs no build. `skipped` when no mart column names a metric. |
| V9 parity | The legacy oracle of every case of `parity.cases` against the built mart, as SPEC 11.1 describes. See [Parity](#parity). |
| V13 reconciliation | L0, L1, L2 and L4 of the migration on what V4 landed and V5 built. The note names a level that has no reconciliation; without any, the step is `skipped`. It never reads or writes the [breaks](pipelines.md#breaks) of an environment, so an accepted break does not turn it green. |
| V14 report parity | Every report of `reports` through each full report binding, against the numbers that the harness computed, and the entries of `report_parity` against the old workbooks. See [Reports](transforms.md#compare-with-the-old-workbooks). Skipped with a note when the manifest lists no report. |
| V10 security | Every persona of `security.personas`: the legacy answer with the parameters and the postfilter of the persona, against the mart filtered with `target_filter`, compared like V9. An oracle mode that cannot answer as a persona fails. Without personas the step passes with a note. |
| V11 performance | The time to build the mart and to read it, against `performance.duckdb.max_seconds`. Without a budget the step passes with a note. DuckDB does not measure bytes read. |
| V12 documentation | Every section of `analysis.md` has content, and the contracts, columns and transforms of the migration have a description. |

- V1 to V4 stop at the first failing step; the steps after it are `skipped` with a note. V5 stops V5b only when the build itself failed; a transform left out fails V5 but V5b still compares the rest. V6 and V7 run whenever something was built, also after V5 failed, on the relations that were built (Q-061). V8 runs on fixtures, so it needs no build: it runs after V1 to V3 passed, also when V4 or V5 failed, and before V9, so a changed mart formula fails V8 first. V9 runs when the target transform was built and V13 when every transform was; otherwise they are `skipped`.
- When V4 or V5 is not selected, it still runs for the steps that need it, and its failures are reported by the first of those steps.
- `--steps` takes `V1-V7`, `V3,V6` or `V5b`. A range follows the order above, so `V1-V7` includes V5b.
- `--binding transform=<b>` chooses the binding of V5; V5b uses the other full binding that is installed.
- Only `duckdb` runs for now. Other platforms come with [`platform-rendering`](../problems/platform-rendering.md).
- Exit 0 when every step that ran passed, 1 when a step failed, 2 for a usage or spec error, 3 when a tool is missing or the engine cannot run (a locked or missing file). A SQL statement the engine refuses is a finding, not exit 3.

### Sandbox

Verify never touches `dev_*`. It works in schemas named after the migration, from `sandbox` in `harness.yaml` (`sbx_ret_001_` for RET-001), and drops them before each run:

- The preferred ingestion binding lands in `sbx_ret_001_<landing schema>`. Other ingestion bindings land in `sbx_ret_001_<binding>_<landing schema>`.
- Each transform binding builds in `sbx_ret_001_<binding>_<schema>` and reads the landing of the preferred ingestion binding.
- Pack checks read views in `sbx_ret_001_checks`.
- Renders go to `build/verify/<ID>/<binding>/`.

### Evidence

Verify writes `migrations/<folder>/evidence/summary.json`, checked against `evidence.schema.json`. Only the harness writes it.

| Field | Holds |
| --- | --- |
| `run_id`, `git_sha`, `status` | The run. `git_sha` is `0000000` outside a Git repository. |
| `versions` | Standards, packs from `packs.lock`, the contracts of the migration, the platform profile, and each binding with its tool versions. |
| `hashes` | `oracle` (the recorded oracle hash), `inputs` (the neutral files the migration uses) and `rendered` (the renders of the transform bindings). |
| `steps` | Status, findings, duration, artifacts and notes of each step. |
| `parity` | `cases`: for each case its oracle mode, the rows on each side, matched keys, missing keys on each side, measure failures, accepted differences applied and the totals per measure. |
| `reconciliation` | `recons`: for each one its level, whether it passed, and how many comparisons it made and failed. Details are in `evidence/recon.md`. |

No secret is written (SEC-003): the value of every variable that a `*_secret_ref` of `harness.yaml` names is masked.

`implemented` needs a `summary.json` whose `inputs` hash matches the current files, and in which V1 to V7 and V5b ran and passed (Q-060). Change a contract, a spec or a SQL file and verify must run again. Sign-off records and the manifest's `status` and `history` are not part of the hash, so requesting a gate or moving a state keeps the evidence current. `ingestion_ready` needs the same hash, with V4 and every L0 and L1 of the migration passed. `verified` needs evidence that matches the current files, is committed, and in which every step passed: `skipped` does not count. It also needs a valid G3 record.

A critical [break](pipelines.md#breaks) that nobody settled blocks `verified`, `approved` and `cut_over`.

### Parity

V9 runs each case of `parity.cases` in seven steps:

1. The oracle answers the case in the mode of `legacy.oracle`, as `harness oracle run` does.
2. The target runs `select <mapped columns> from <built mart> where <target_filter>`. The filter is canonical SQL over the columns of the target contract.
3. Both sides are collected, at most `parity.max_rows` rows each (Q-082).
4. Values are normalized as `parity.normalize` asks: `trim_strings`, `case_insensitive_keys`, `null_equals_empty`. A key that occurs twice on one side is a grain violation, and the case stops there.
5. Keys are joined in full on both sides. A measure matches when the difference is within `abs_tolerance`, or within `rel_tolerance` of the larger value. Attributes must be equal.
6. Accepted differences are applied. One whose `expected` values do not match what parity found, or that matches no difference, fails the case.
7. Totals are compared per measure, with the tolerance of one value. A wrong total fails the case only with `fail_on_total`.

V9 is `skipped` while the manifest has no `parity` block; the block is required from `specified`.

When `legacy.oracle` has a `workbook_snapshot` block and another mode, each case is also compared with the workbook snapshot, as SPEC 6.6 asks (Q-087). That comparison has its own section in `parity.md`, its own `diffs/<case>.workbook_snapshot.csv` and its own entry in `summary.json` with `oracle_mode: workbook_snapshot`. Its findings are warnings unless the snapshot sets `gating: true`, and accepted differences apply to the main oracle only.

Tolerances come from the pack's parity profile (`parity.profile`, for example `core/financial_amounts`). A value in the manifest wins over the profile.

V9 writes two kinds of file next to `summary.json`:

- `evidence/parity.md` is the report a reviewer reads: one table per case, totals, at most 20 differing rows, and a hint.
- `evidence/diffs/<case>.csv` always has the same columns (keys, `status`, then `<column>_legacy` and `<column>_target` for each measure and attribute) and lists every differing key with a `status` (`missing_in_target`, `missing_in_legacy`, `measure_mismatch` or `accepted`) and the values of each side.

Both mask the values of a column whose classification needs masking, or that carries `harness.personalData`. Findings never quote such a value, and `summary.json` leaves out the totals of such a measure (Q-084).

Each failure carries a finding `V9/<category>`. The categories are those of SPEC Appendix D. Parity tests them from the most specific pattern to the catch-all, and the hint names the first that fits (Q-083). When you diagnose by hand, follow the order of Appendix D.

| Category | What parity saw | Look at |
| --- | --- | --- |
| `grain` | A key occurs twice on one side. | The keys of `parity` and the grain of the mart. |
| `binding` | V5b failed too. | The renderers, not the SQL. |
| `time` | Two neighbouring periods change in opposite directions and mostly cancel out. | Business timezone, period boundaries. |
| `units_currency` | The target is the legacy times a near-constant factor (1.1, 1000, 100 or their inverses). | VAT, units, currency. |
| `rounding` | Every difference is within one unit of the scale, or within 0.0001% of the value. Never for whole numbers only, such as counts and ranks (Q-115). | Rounding per row or per total. |
| `nulls` | A null on one side, a value on the other. | `coalesce` and null filters. |
| `reference_data` | A key only on one side, with `OTHER` or `UNKNOWN`. | Mappings and reference tables. |
| `filters` | Anything else: missing keys, differences in one direction, or the same values on other keys. | Status, deletion and date filters, how a ranking breaks ties, then ingestion. |

The harness never decides that the legacy report is wrong. When a single difference is left, the hint says so: if you believe the legacy is wrong, write the proof in `analysis.md` and ask a human for an accepted difference. Never loosen a tolerance to pass.

Other findings: `V9/total` (a total out of tolerance), `V9/accepted` (an accepted difference that does not hold), `V9/oracle` (the oracle cannot answer the case) and `V9/target` (the target returned more than `max_rows` rows). A parity block that names a column missing from the oracle or the contract, an unknown profile, or a filter that is not canonical SQL exits 2. A legacy server that cannot be reached in mode `live` exits 3.

Golden "wrong transforms" in `tests/golden/wrong_transforms/<ID>/` check that parity catches each quirk of a demo report. Each file replaces a transform with a wrong one and names the step and the hint or rule that must fail (Q-085). When an earlier step catches the same mistake, `expect.first` names it: that step must fail first, and the step of `expect` must still fail with its hint or rule (Q-113).

## Sign-offs

A gate opens only with a valid record `migrations/<folder>/signoffs/<gate>.yaml`. Humans approve; an agent may request a sign-off but never records, closes or applies one.

```bash
uv run harness signoff request RET-001 G1          # draft record + build/signoff/RET-001/G1/review.md
uv run harness signoff record RET-001 G1 --role data_owner --decision approve
uv run harness signoff record RET-001 G1 --role sme --decision approve_with_conditions --condition "Confirm returns rule|2027-01-15"
uv run harness signoff status RET-001
uv run harness state set RET-001 analyzed
```

A record is valid when all of these hold:

- Every role of `governance/approval_matrix.yaml` approved (plus `add_if_regulatory` roles when the manifest says `regulatory: true`), and nobody rejected.
- No principal starts with `agent:` (SGN-001).
- Every evidence file still has the sha256 recorded with the approval, and every approval covers the files the gate reviews by default, so none can be left out.
- Conditions of earlier gates are closed. The approver who set a condition closes it: `harness signoff close RET-001 G1 G1-C1`. Closing changes the record, so the record must count again: in solo, commit it signed with the sign-off key. On a branch, the guard accepts a change to the record of a gate the base passed only when it closes conditions. In enterprise, `close` checks only the name (`--by` or Git `user.email`), not a review on the forge.
- The profile check passes (below).

What a gate reviews by default: G1 and G2 review the files that their states protect, and G1 also `analysis.md`. G3 reviews `evidence/summary.json` and the files its steps list. G4, G5 and G6 review `evidence/uat/`, `evidence/shadow/` and `evidence/decommission/` (Q-062). So a new file of one gate leaves the records of the other gates valid.

A control figure (L4) counts only once the record in its `sign_off` is valid, and until then V1 and V13 of its migration fail (REC-003). So when a migration has control figures, pass G1, then sign G2, which covers the figures, and run verify after that.

`ingestion_ready` needs no record of its own: only a human enters it, and the G2 record covers its files (Q-048). `retire_without_migration` needs G6 signed by `data_owner` only.

### Profile solo

One person holds every role (`governance/roles.yaml`). A record counts only when the last commit that changed it is signed with the **sign-off key**, whose public key is in `governance/allowed_signers`. A commit signed with your everyday key, or by an agent, does not count, and neither does a record that a merge brought back over a later change. Solo is for synthetic data only: the guard fails (SGN-004) when a connection points outside `.local/` or a loopback host, when an environment uses another platform than `duckdb`, or when the secrets binding is not `env` (Q-044).

Create the key once, with a passphrase, and never add it to ssh-agent (or use a FIDO key that asks for a touch):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/harness_signoff -C "harness sign-off"
echo "<you>@users.noreply.github.com namespaces=\"git\" $(cut -d' ' -f1,2 ~/.ssh/harness_signoff.pub)" > governance/allowed_signers
```

Commit the record with that key:

```bash
git add migrations/RET-001-monthly-net-revenue/signoffs/G1.yaml
git -c gpg.format=ssh -c user.signingKey="$HOME/.ssh/harness_signoff" commit -S -m "signoff(RET-001): G1"
```

Merge pull requests that carry records with **Create a merge commit**. Squash and rebase merges drop the signature, and the record stops counting on `main` (Q-045).

`governance/allowed_signers` counts as committed: a key added in the working tree trusts nothing, and agents may never edit the file. To change it, sign every commit that touches it with a key the base branch already trusts, and add the label `oracle-change-approved`, because `governance/**` is approved on the base (Q-046).

### Profile enterprise

Roles map to forge teams per domain. After `harness signoff request`, push the branch and open a pull request that carries the draft record: the harness never pushes (Q-049). Each approval names that pull request: `harness signoff record ... --pr N`. The harness reads it on GitHub and checks that:

- the pull request changes the record, is open or merged, and was reviewed after the sign-off was requested;
- the commit the review saw holds the same request and every approved evidence file as it is now, and the approval covers every file the gate reviewed at that commit, even one deleted since (Q-047). Approve after the last change to the evidence; a later push does not carry an earlier approval. Keep that commit in the history: merge with a merge commit, and check out the full history in CI;
- the latest deciding review of that login is `APPROVED` (Q-047), and the reviewer did not open the pull request;
- `governance/principals.yaml` maps the login to the approval's e-mail;
- the reviewer is in a team of the role, for the migration's domain;
- at least `min_distinct_humans_per_gate` different people approved, none of them an author (SGN-002);
- a break-glass approval is reviewed by the normal roles within the business days of the matrix, counted from the review times on GitHub (SGN-003);
- a regulatory migration has different approvers at G3 and G4.

Set `GITHUB_REPOSITORY` (`owner/name`) and the secret `GITHUB_TOKEN` (read access to pull requests and organization members). `GITHUB_API_URL` points to another API, such as GitHub Enterprise Server.

### When evidence changes

A file approved at a gate that the migration has passed must not change. If it does, the record becomes `invalidated` and the migration goes back to the state before that gate:

```bash
uv run harness signoff check            # exit 1 lists what must move back
uv run harness signoff check --apply    # a human writes the step back, by harness, with the files
```

The "Parity diagnosis log" of `analysis.md` is the exception: it is written after G1, so new lines at the end of it keep G1 valid. The log must be the last section, its approved lines must stay, and a new line may not open a section (Q-143).

The guard fails (SGN-001) until the step back is in the pull request, and `signoff request` refuses a new record until then. Each step writes a line to the audit log (`.harness/audit/audit.jsonl`). Then tell the owner and request the gate again.

In CI the guard reads what the base branch approved. A record of a gate passed on the base must stay, and so must the evidence it approved. A gate passed on the branch needs a record that is valid now, signed with a key the base trusts.

`.github/CODEOWNERS` is generated from `governance/roles.yaml`: run `harness governance codeowners` after changing roles. The guard fails while it differs (GOV-004). `harness governance audit` checks that roles, teams and principals agree.

## Oracles

An oracle is what a migration is graded against: the legacy SQL, the legacy and target contracts, the parity block, control figures and metric fixtures. An agent that fails a check must fix its own work, never the oracle.

Three layers protect oracles:

| Layer | When | What it does |
| --- | --- | --- |
| `harness guard --hook --path FILE` | before an agent edits a file | blocks the edit |
| `harness lint` | after an edit | compares the recorded `oracle_hash` with the files (`V2/oracle`) |
| `harness guard --base main` | in CI, for a pull request | blocks the change without the label `oracle-change-approved` |

CI decides from the base branch. A pull request that also lowers the state, moves the folder or points to other approved inputs is still blocked. So is a new file that takes the id of an approved one, or of a generated reconciliation.

Reference data has its own approval, which the label cannot replace. See [Transforms](transforms.md#approval).

The hook compares with `main`. Set `HARNESS_BASE_REF` if your approved branch has another name.

In build mode, which only a human sets, the hook lets demo oracles be edited. CI ignores that mode.

## Change an approved oracle

1. Agree with the owner that the oracle is wrong, and write the reason in `analysis.md`.
2. A human moves the migration back, for example `harness state set RET-001 extracted --note "..."`.
3. Change the files.
4. Enter the states again. This needs the sign-offs again and records a new `oracle_hash`.
5. Open a pull request. The owner adds the label `oracle-change-approved`.

To let an agent make the change of step 3, merge step 2 first or use build mode: the hook also looks at the base branch.
