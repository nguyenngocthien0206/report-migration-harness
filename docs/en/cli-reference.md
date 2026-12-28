# CLI reference

All commands and options. This page will be generated.

## Status

Stub. This page is written while solving [`docs-and-ci`](../problems/docs-and-ci.md).

## harness demo

Runs `demo/generate.py` of the project, so it works in this repository only. All commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness demo setup [--no-docker] [--scale N] [--api-port P] [--sql-port P]` | Build the synthetic legacy estate, load it and start its sources. Running it again starts from scratch. |
| `harness demo mutate [--drift \| --gap]` | Add one more day of changes. `--drift` changes the schema of `SalesOrder` instead; `--gap` adds orders that an incremental load misses. |
| `harness demo reset` | Stop the API and SQL Server, and remove the files that `setup` and `mutate` wrote in `.local/`. Other files stay. |

Details: [Getting started](getting-started.md#set-up-the-demo).

## harness inventory

| Command | Does |
| --- | --- |
| `harness inventory scan --source sqlserver [--connection NAME] [--usage FILE] [--workbooks DIR] [--root DIR] [--json]` | List every legacy object with role, usage, lineage and a recommendation in `inventory/inventory.yaml`. Reads scripts, or a server when a connection is named. `--workbooks` also links every workbook of the folder to the exports it reads. |
| `harness inventory plan [--root DIR] [--json]` | Rank the exports in `inventory/plan.yaml`. What people filled in stays. |
| `harness inventory plan --create` | Create a migration for every complete entry. Incomplete entries are skipped, with the names of the missing fields. |
| `harness inventory plan --treat-as-export OBJECT --note TEXT [--by EMAIL]` | Correct the role of an object. Refused for agents. |

Details: [Extractors](extractors.md).

## harness extract

| Command | Does |
| --- | --- |
| `harness extract <ID> [--connection NAME] [--root DIR] [--json]` | Write the legacy bundle of a migration in state `inventoried`, and the bundles of the workbooks that the scan linked to its object. In a later state the bundle is approved, so the command refuses. |

Details: [Extractors](extractors.md).

## harness discover

| Command | Does |
| --- | --- |
| `harness discover <connection> [--schema S] [--tables A,B] [--from-lineage ID] [--domain D] [--root DIR] [--json]` | Draft a `sys.*` contract for every table of a database. Existing contracts are compared, never changed. |
| `harness discover <connection> --pattern P --name N` | The same for the files of a folder. |
| `harness discover <connection> --endpoint E --name N [--record-path R]` | The same for an API, from its first page. |

Details: [Ingestion](ingestion.md#discover).

## harness plan

| Command | Does |
| --- | --- |
| `harness plan <spec> [--platform P] [--root DIR] [--json]` | Show the ingestion binding of every enabled platform, its fallback, and unsupported parts of `harness.physical`. Exit 1 when a platform cannot do what the spec asks. |
| `harness plan <transform> [--platform P] [--root DIR] [--json]` | Show the transform binding of every enabled platform, whether it can be rendered there yet, and unsupported parts of `physical`. Exit 1 when no binding can build it, or a part of `physical` that is not optional is not supported. |
| `harness plan <report> [--platform P] [--root DIR] [--json]` | List every report binding, whether it is used by default, and why it cannot show the report. Exit 1 when a default binding cannot. |

Details: [Ingestion](ingestion.md#bindings), [Transforms](transforms.md#bindings).

## harness ingest

| Command | Does |
| --- | --- |
| `harness ingest run <spec> [--binding B] [--env dev] [--root DIR] [--json]` | Load what is new into `.local/target.duckdb`, then compare source and landing (L0) per partition and update the breaks. `--binding` runs another binding in a schema of its own. Exit 1 on a difference. |

Details: [Ingestion](ingestion.md).

## harness transform

| Command | Does |
| --- | --- |
| `harness transform build [<transform>...] [--binding B] [--env dev] [--run-at TIME] [--full-refresh] [--root DIR] [--json]` | Build transforms and the ones they read, in order, into `.local/target.duckdb`, then check each result against its contract. No transform: all of them. `--binding` builds with another binding in its sandbox schemas. `--run-at` is the time of the run (ISO 8601, UTC without an offset, default now), at which histories start and end versions. `--full-refresh` builds everything from empty and drops histories. Exit 1 when a check fails, 2 when the spec cannot be built. |

Details: [Transforms](transforms.md).

## harness sql

| Command | Does |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Check one canonical SQL file against its transform spec and the function catalog. Exit 1 on findings. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | Print the SQL of platform P. A file that fails the check is not rendered; a platform without `typemap.yaml` or `functions.yaml` gives exit 2. |

Details: [Canonical SQL](canonical-sql.md).

## harness verify

| Command | Does |
| --- | --- |
| `harness verify <ID> [--steps V1-V7] [--binding transform=B] [--platform duckdb] [--root DIR] [--json]` | Run the verification steps of a migration in its sandbox `sbx_<id>_*` and write `evidence/summary.json`. `--steps` takes a range, a list or one step; default: all; V8 is `skipped` when no mart column has `harness.metricRef`. V1 to V5 stop at the first failure. V9 writes `evidence/parity.md` and `evidence/diffs/`, V13 writes `evidence/recon.md`. `--json` prints the evidence. Exit 1 when a step fails, 2 for an unknown migration, a bad `--steps` or `--binding`, a platform other than `duckdb` or a parity block that does not fit the oracle or the contract, 3 when the legacy server cannot be reached in mode `live`. |

Details: [Lifecycle](lifecycle.md#verify).

## harness report

| Command | Does |
| --- | --- |
| `harness report render <report> [--binding B] [--param NAME=VALUE] [--env dev] [--sandbox] [--out DIR] [--root DIR] [--json]` | Write the report with each binding to `build/reports/<report>/<binding>/`. Default: the bindings of `bindings.report`. |
| `harness report test [<report>...] [--all] [--binding B] [--param NAME=VALUE] [--build] [--env dev] [--sandbox] [--root DIR] [--json]` | Render, read back and compare with the computed numbers. `--build` also builds the Evidence site, which needs Node and the network. Exit 1 when a number differs. |

See [Reports](transforms.md#reports).

## harness workbook

Both commands take `--root DIR` and `--json`. They need the extra `excel`, and LibreOffice for `.xls` files.

| Command | Does |
| --- | --- |
| `harness workbook extract FILE [--out DIR]` | Write the workbook bundle of one file to `DIR/<name>.workbook.yaml` (default `build/workbooks`) and print its presentation items. Exit 2 for a `.xlsb`, a file with a password or a file that is not a workbook; exit 3 for a `.xls` without LibreOffice. |
| `harness workbook recompute ID\|FILE` | Recompute the pivots of a file, or of every workbook bundle of a migration, and compare with the values Excel saved. Exit 1 when a value differs, or when a pivot is not recomputed or compares nothing. |

Details: [Extractors](extractors.md#workbooks).

## harness oracle

| Command | Does |
| --- | --- |
| `harness oracle run <ID> [--case NAME] [--mode live\|emulated\|snapshot\|workbook_snapshot] [--connection NAME] [--out DIR] [--root DIR] [--json]` | Write the legacy answer of every case of `parity.cases`, or of one, to `DIR/<case>.csv` (default `build/oracle/<ID>`). The mode defaults to `legacy.oracle.mode`. Exit 1 when a snapshot lost its recorded hash, the columns differ from the bundle or the answer has more than `parity.max_rows` rows; 2 for an unknown case, a missing block or file, a filter that is not canonical SQL, a protected `--out` or a later result set in mode `live` or `emulated`; 3 when the legacy server cannot be reached. |

Details: [Oracle](extractors.md#oracle).

## harness packs

Both commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness packs list` | Show the packs the project uses, pinned or pulled in by `depends_on`, with their version, status, the pin that asks for it, the packs that need it, whether `packs.lock` holds it, and how much it provides. |
| `harness packs lock [--check]` | Resolve the pins of `harness.yaml` and the `depends_on` of each pack, and write `packs.lock` with the name, version and sha256 of every pack. Running it again on the same files writes the same bytes. `--check` writes nothing and exits 1 when the lock is missing or out of date. A missing pack, a pin it does not satisfy, a cycle or a `requires.harness` this harness does not meet gives exit 2. |

Details: [Writing a pack](writing-a-pack.md).

## harness metrics

Both commands take `--root DIR` and `--json`. They need the extra `metricflow` for the `metricflow` binding.

| Command | Does |
| --- | --- |
| `harness metrics test [<pack>/<id>[@<major>]...] [--all] [--binding B]...` | Run every fixture of the metrics through each semantic binding (default `bindings.semantic.default`, so `sql_views` and `metricflow`), in DuckDB files under `build/semantic/test`, and check that the bindings agree. Exit 1 when a fixture fails or two bindings give different rows; 2 for metrics and `--all` together or neither, an unknown metric, a metric that is not canonical SQL, or a binding that is unknown, not installed or render only. |
| `harness metrics render <pack>/<id> --binding B [--out DIR]` | Render one metric and its parts with one binding into `DIR` (default `build/semantic/<binding>/duckdb/<pack>__<id>`) and list the files. For `ossie`, also print what the export cannot hold, from `unsupported.yaml`. |

Details: [Writing a pack](writing-a-pack.md#testing-and-rendering-metrics).

## harness standards

Both commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness standards check [PATHS] [--format text\|json\|sarif] [--output FILE] [--today YYYY-MM-DD]` | Run `harness lint` and every rule plugin, give each finding the layer of its rule (`core`, `pack:<name>` or `org`), and apply the waivers of `standards/waivers.yaml`. Exit 1 when an error is left that no waiver hides; an expired waiver is such an error. `--today` fixes the day for waivers and policy review dates. SQL-001 needs sqlfluff (`--extra sqlfluff`); without it the check exits 3. |
| `harness standards list` | Show every rule with its severity, the layer that defines it, and what checks it: `standards`, another command such as `harness guard`, or the problem that will add it. |

Details: [Standards](standards.md).

## harness refdata

All commands take `--root DIR` and `--json`. `--base REF` names the branch or commit to compare with (default: `HARNESS_BASE_REF`, else `main`).

| Command | Does |
| --- | --- |
| `harness refdata impact <id> [--base REF]` | Build every affected mart with the old and the new rows and write `build/refdata/<id>/impact.md` and `impact.json`. Exit 1 when the data is wrong or a mart breaks with it, 2 when a landing table or the base is missing. |
| `harness refdata request <id> [--base REF] [--by P]` | The same, then write the draft record `<name>.approval.yaml`. Exit 1 when nothing changed. Agents may request. |
| `harness refdata approve <id> --role R --decision approve\|reject\|approve_with_conditions [--condition "text\|YYYY-MM-DD"]... [--comment C] [--base REF] [--by P] [--pr N]` | Add your decision. In `solo` the impact is computed again first. Exit 1 when the role is not needed, the data changed since the request, or the record has other numbers. `enterprise` needs `--pr`. Refused for agents (exit 1). |
| `harness refdata status [<id>]...` | Show whether the version of each table is approved, and why not. Exit 1 when one is not. |

Details: [Transforms](transforms.md#reference-data).

## harness recon

All commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness recon generate` | Write the L0, L1 and L2 specs that nobody has to write to `build/recon/`. Lists what has to be written by hand, with the reason. |
| `harness recon run [--id R \| --migration ID \| --wave W] [--level L0\|L1\|L2\|L4] [--env dev]` | Compare the two sides of each reconciliation and update the breaks of the environment. `--level` also narrows `--migration` and `--wave`. Default: all; data that is not there yet is listed as skipped. One that cannot run does not stop the others. Exit 1 on a difference or a control figure without a valid sign-off, 2 when a spec does not fit, when something asked for by name has no data or when nothing was compared; the highest code counts. |
| `harness recon report [--env dev]` | Write the last results to `build/recon/report.<env>.md` and `.html`. Exit 2 when nothing ran yet. |

Details: [Pipelines](pipelines.md#reconciliation).

## harness breaks

All commands take `--root DIR` and `--json`.

| Command | Does |
| --- | --- |
| `harness breaks list [--env E] [--status S] [--recon R] [--open]` | List breaks, those with the closest deadline first. `--open` leaves out what is resolved or accepted. |
| `harness breaks show <id> [--env dev]` | Show one break and everything that happened to it. |
| `harness breaks update <id> [--env dev] [--status S] [--root-cause C] [--owner O] [--resolution T] [--incident I] [--role R] [--by P]` | Record a cause, an owner or a decision, also in the audit log. `accepted` needs `--role` and `--resolution` and is refused for agents (exit 1). `resolved` is refused for everybody: only a run resolves a break. |

Details: [Pipelines](pipelines.md#breaks).

## harness signoff

All commands take `--root DIR` and `--json`. `--by P` names who acts (default: Git `user.email`); an agent is refused where marked.

| Command | Does |
| --- | --- |
| `harness signoff request <ID> <gate> [--evidence PATH]...` | Write a draft record `signoffs/<gate>.yaml` and `build/signoff/<ID>/<gate>/review.md` with every evidence file and its sha256. A `--evidence` file counts only once an approver adds it with `signoff record --evidence`; later approvals then cover it. Exit 1 when a pending or approved record exists. Agents may request. |
| `harness signoff request --wave W --gate G` | The same for every migration of wave W, with one bundle `build/signoff/W/G/review.md`. |
| `harness signoff record <ID> <gate> --role R --decision approve\|reject\|approve_with_conditions [--condition "text\|YYYY-MM-DD"]... [--comment C] [--evidence PATH]... [--pr N]` | Add your decision with the current evidence hashes and recompute `status`. `enterprise` needs `--pr`. Refused for agents (exit 1). |
| `harness signoff close <ID> <gate> <condition>` | Close a condition, such as `G1-C1`. Only the approver who set it; refused for agents. |
| `harness signoff status [<ID>]` | Show each record, its status, whether it counts, and why not. Exit 0. |
| `harness signoff check [<ID>] [--apply]` | List migrations past a gate whose evidence changed; exit 1. `--apply` moves them back, by `harness`, and writes the audit log. `--apply` is refused for agents. |

Details: [Lifecycle](lifecycle.md#sign-offs).

## harness mcp

| Command | Does |
| --- | --- |
| `harness mcp serve [--env dev] [--root DIR]` | Serve the MCP tools over stdio. Data comes back masked as `governance/policies/ai_usage.yaml` says; an environment that the policy does not allow is refused per call. Needs the extra `mcp`. |

Details: [Agent guide](agent-guide.md#the-mcp-server).

## harness agent

All commands take `--root DIR` and `--json`. All are refused for agents (exit 1).

| Command | Does |
| --- | --- |
| `harness agent prepare <ID> [--to DIR]` | Copy the last commit to a new folder in which the migration is `specified` again, without the answer. Default: `<project>-<id>` next to the project. Exit 2 when the folder is not empty or the migration never was `specified`. |
| `harness agent run <ID> --runner NAME` | Let an agent work in a Git worktree until verify is green or a limit is reached. Exit 0 only when green, 1 for every other end and when the policy or build mode refuses the run, 2 for an unknown runner or a wrong state, 3 when the command does not start. |
| `harness agent batch <ID>... --runner NAME [--jobs 2]` | The same for several migrations at the same time. One that cannot start does not stop the others. Exit 1 when one is not green. |

Details: [Agent guide](agent-guide.md#run-without-a-person).

## harness governance

| Command | Does |
| --- | --- |
| `harness governance codeowners [--check]` | Write `.github/CODEOWNERS` from `governance/roles.yaml` and SPEC Appendix C. `--check` only compares: exit 1 when the file differs (GOV-004). |
| `harness governance audit` | Check that roles, teams and principals agree. `enterprise` reads the teams on GitHub. Exit 1 on findings. |
