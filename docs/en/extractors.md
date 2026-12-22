# Extractors

An extractor reads one legacy object and writes a bundle: what the object returns, what it reads, and which tricks it uses. It only reads. It never runs your reports, and it uses no AI.

## From a server to a migration

1. `harness inventory scan --source sqlserver --workbooks inventory/sources/workbooks` lists every view, procedure and function with a role and a recommendation in `inventory/inventory.yaml`, and links every workbook of the folder to the exports it reads. Without `--workbooks`, `workbooks: not_scanned` stays in the file.
2. `harness inventory plan` ranks the exports in `inventory/plan.yaml`.
3. A person completes the empty fields of the plan: `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`.
4. `harness inventory plan --create` makes one `migrations/<ID>-<title>/migration.yaml` for every complete entry. It never changes a migration that exists.
5. `harness extract <ID>` writes `legacy/bundle.yaml` and the SQL of the object, of its ETL procedures and of its helpers. After a scan with `--workbooks` it also writes `legacy/workbooks/<name>.workbook.yaml` for every workbook linked to the object, and lists them in `legacy.workbooks`.

Steps 1, 2 and 5 can run again at any time. What people wrote into the fields of the plan stays. If a later scan no longer plans an object, its answers wait under `parked` and come back with it. Comments in the plan do not stay, because the file is written anew. An extract without changes leaves the files as they are. If the object no longer uses another object, the extract removes the SQL of that one and prints `Removed`. Files that you put into the folder stay.

## Roles and recommendations

| Role | Meaning |
| --- | --- |
| `etl` | Writes to a real table. Temp tables do not count. |
| `helper` | A scalar function, or an object that only other objects use. |
| `export` | Everything else: somebody reads its result. |

| Recommendation | When |
| --- | --- |
| `migrate` | An export in use, an export whose usage nobody knows, or an unused export read by a workbook that was modified in the last 180 days or does not say when it was saved. |
| `retire` | The usage says 0 runs in 180 days, and every linked workbook says it was last saved before that time. Without `--workbooks` the reason says that workbooks were not scanned. |
| `absorb` | An ETL procedure or a helper. Its logic moves into the migrations that need it, as `legacy.upstream`. If no export needs it although it runs, the reason says so. |
| `merge-with:<object>` | More than 80 percent of its tables and columns equal those of another export. |

If a role is wrong, a person corrects it: `harness inventory plan --treat-as-export <object> --note "<reason>"`. The plan keeps the name and the reason. An agent cannot do this.

## Read from scripts

Without `--connection`, the scan reads files. No access to the server is needed.

| Path | Content |
| --- | --- |
| `inventory/sources/sqlserver/<database>/**/*.sql` | Scripts of the objects, with the `CREATE TABLE` of the tables. A file may hold several objects with `GO` between them. Without the tables, column types are not known. |
| `inventory/usage/object_usage.csv` | Columns `database`, `schema`, `object`, `executions_180d`, `last_executed_on`, `last_executed_by`. Another file: `--usage <file>`. Several rows about one object, for example one per user, are added up. |
| `inventory/usage/agent_jobs.csv` | Columns `job`, `step_name`, `database`, `command`, `schedule`, `enabled` (0 or 1). |

An empty count means "not known". A missing usage file is a warning.

## Read from a server

`--connection <name>` uses a database connection of `harness.yaml`. One connection reads all databases of the server that its login can open.

1. Install the [Microsoft ODBC driver 18](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server) and the extra `mssql`: `uv sync --extra mssql`. The driver has its own licence, so the harness does not bring it.
2. Create a login that can only read. These grants were tested on SQL Server 2019:

```sql
create login harness_reader with password = '<password>';
grant connect any database to harness_reader;
grant view any definition to harness_reader;
grant view server state to harness_reader;
use msdb;
create user harness_reader for login harness_reader;
grant select on dbo.sysjobs to harness_reader;
grant select on dbo.sysjobsteps to harness_reader;
grant select on dbo.sysjobschedules to harness_reader;
grant select on dbo.sysschedules to harness_reader;
```

3. Put the address into the variable that `url_secret_ref` names, here `SALESDB_URL`. Never write it into a file. Write `@ : / # %` in a password in URL encoding, for example `%40` for `@`:

```
mssql+pyodbc://harness_reader:<password>@<host>:1433/master?driver=ODBC+Driver+18+for+SQL+Server
```

Things to know:

- **A missing permission is a warning, not an error.** The warning says what could not be read, and the scan goes on.
- **Do not use `SQLAgentReaderRole` for the jobs.** Its members can also create jobs.
- **`ApplicationIntent=ReadOnly` does not protect the database.** It only routes the connection. The grants above do.
- **Run counts are estimates.** SQL Server forgets them at a restart and when its cache is full, and the Query Store is off by default on 2017 and 2019. Runs of something that last ran more than 180 days ago do not count. An object without a trace is "not known" and is never recommended for `retire`. For a real answer, collect usage for some months and pass it with `--usage`.
- **Column types** are inferred from the definitions. If the login may also run the object (`SELECT` on a view, `EXECUTE` on a procedure), the server describes the first result set, and the bundle says `source: described`. Do not grant `EXECUTE` only for this: the login could then run procedures that write.
- **Encrypted objects and CLR code** have no readable definition. A warning names them.
- **Triggers and synonyms are not read**, neither from scripts nor from a server. A warning names each one. A trigger can change other tables when rows change, so read it yourself.

## When a person has to look

The bundle says `parse_status: partial` or `needs_human_review: true`, and the command prints the reason. Nothing is guessed. Usual reasons:

- SQL that is built as text and run with `EXEC` or `sp_executesql`
- a statement that the parser cannot read, or a table in it that the harness cannot follow
- an object without a definition. It may be a synonym, so the real table has another name.
- `PIVOT` and `UNPIVOT`, whose columns come from the data
- a column without a name, or a type that cannot be inferred (`unknown`)

The SQL is copied word for word, apart from line endings and empty lines at both ends. Check it for passwords before you commit: `OPENROWSET` and `OPENDATASOURCE` can hold one, and the harness reports where they are.

## Workbooks

The `excel_workbook` extractor reads `.xlsx`, `.xlsm` and `.xls` files. It never runs a macro, never recalculates a formula and never refreshes a query. Install the extra: `uv sync --extra excel`.

- **`.xls`** is read through a copy that LibreOffice headless converts to `.xlsx`, in a new profile in a temporary folder with macros disabled and VBA neither loaded nor executable. Install LibreOffice first (Ubuntu: `sudo apt install libreoffice-calc-nogui`). Without it, reading a `.xls` exits with code 3, and the scan lists the file without links and with a warning. The bundle records the original: `file.path` and `file.sha256` name the file that was handed over, `file.format` is `xlsx`, and `converted_from` adds the converter and its version. The copy is not kept (Q-068).
- **`.xlsb` and files with a password** are refused (exit code 2, D-040, Q-064). Save the file as `.xlsx` or `.xlsm`, or ask the owner for a copy without the password.
- **VBA** is detected in the original file and never read. `vba.detected` is true when the file has a VBA project, a macro sheet, an embedded file, or anything that cannot be ruled out. A person exports the modules as text from the VBA editor into `inventory/sources/workbooks/<file name>.vba/` (`.bas`, `.cls`, `.frm`); the bundle lists each export with its hash, and `modules` come from that text only: procedures, the statements that change data (`Delete`, `RemoveDuplicates`, `Clear`, `Copy`, `Sort`, writes to `.Value`...) with their line and the `If` they run under, and external connections. PRS-001 fails when an export is missing or changed after the bundle was written.

What the bundle holds (SPEC 5.4.1):

| Part | Read from |
| --- | --- |
| `data_sources` | Connections, Power Query queries (the M text) and the sheet with the pasted export, each linked to an export object by the scan. |
| `sheets` | Used ranges, tables and named ranges. `manual: true` marks a sheet kept by hand: constants only, no formula, not the export or a copy of it, no pivot (Q-067). |
| `formulas` | Formulas grouped by their R1C1 pattern, with their cells, the ranges they read and the functions they call. A formula that computes from cells is a `business_logic_candidate`; a lookup into a hand-kept sheet is `hidden_reference_data`. |
| `pivots` | Rows, columns, values with their aggregation, page filters with the selected items, calculated fields and items, grand totals. `filters[].reference_data` names the hand-kept list of the items a filter hides, such as a list of test SIMs. |
| `power_query` | The steps of each query. A step that reads the source has no transformation; the others are `filter`, `type_change`, `added_column`, `merge`, `timezone_shift` or `other`. |
| `charts` | Type, title, and the pivot or range of the first series. |
| `snapshot` | The export in the workbook with hints of its date (file saved, the latest month or day in it). |

### Presentation items

Every item of a workbook bundle needs a disposition in the manifest's `presentation` from `analyzed` on (PRS-001, SPEC 39). The reference of an item is `workbook:<bundle name>/<item>` (Q-066):

| Item | Reference |
| --- | --- |
| Formula pattern | `formulas[i]` |
| Pivot value, filter, calculated field or item | `pivots/<name>/values[i]`, `filters[i]`, `calculated_fields[i]`, `calculated_items[i]` |
| Pivot layout | `pivots/<name>/layout` |
| Power Query step with a transformation | `power_query/<name>/steps[i]` |
| VBA operation | `vba/modules/<module>/operations[i]` |
| VBA without exported text | `vba` |
| Chart | `charts[i]` |

An item kept as `mart` or `refdata` needs a negative test (LGC-003): a wrong transform `tests/golden/wrong_transforms/<ID>/<name>.yaml` with `migration: <ID>` and the reference in `covers` (Q-065). Running wrong transforms comes with [`parity`](../problems/parity.md).

### Recompute the pivots

`harness workbook recompute <ID or file>` sums the data a pivot reads (formula columns from their saved values), applies its filters and its calculated fields, and compares every value it shows with the value Excel saved. Values are compared at 15 significant digits, the precision Excel keeps for a number. Exit 1 names each cell that differs. A pivot that is not recomputed (an aggregation such as `stdDev`, a value shown as a share, data that is not found) is also exit 1, with the reason, so a pass always means values were compared.

## Other tools

`legacy.tool` in `migration.yaml` selects the extractor.

| Tool | Status | Approach |
| --- | --- | --- |
| `sqlserver_object` | full | This page. |
| `manual` | full | You write `legacy/bundle.yaml` and the definition by hand, and `harness extract <ID>` checks both. |
| `excel_workbook` | full | [Workbooks](#workbooks). It reads the workbooks of an export; `legacy.tool` stays the tool of the export object. |
| `ssrs`, `crystal`, `oracle_reports`, `bo`, `cognos`, `microstrategy`, `access` | stub | `harness extract` stops with exit code 2 and prints the planned approach. Use `manual` until then. |
