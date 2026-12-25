# MKT-002 reference solution

The neutral artifacts a correct migration of MKT-002 (orders and revenue by channel) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/marketing/mart_order_channels.*`, and `mart_channel_conversions_daily.*` adds it up by day.
`int_order_touches.*` keeps one row per order, and `int_order_channels.*` looks back 30 days.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the MKT-002 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of MKT-002 is not yet a blind test.
