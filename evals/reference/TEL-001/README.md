# TEL-001 reference solution

The neutral artifacts a correct migration of TEL-001 (average revenue per user by month) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/telco/mart_arpu_monthly.*`; `int_usage_days.*` marks the test SIMs.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the TEL-001 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of TEL-001 is not yet a blind test.
