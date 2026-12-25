# TEL-003 reference solution

The neutral artifacts a correct migration of TEL-003 (recharges by hour and channel) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/telco/mart_recharge_hourly.*`; `int_recharge_channels.*` maps the source codes to
channels.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the TEL-003 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of TEL-003 is not yet a blind test.
