# RET-003 reference solution

The neutral artifacts a correct migration of RET-003 (inventory turnover by store) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/retail/mart_inventory_turnover.*`; `int_quarterly_stock.*` picks the two stock counts of
a quarter.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the RET-003 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of RET-003 is not yet a blind test.
