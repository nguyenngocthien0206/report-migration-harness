# RET-002 reference solution

The neutral artifacts a correct migration of RET-002 (best-selling products) writes, in the layout of the
project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/retail/mart_top_products.*`; `mart_product_sales_monthly.*` holds the pack metrics.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the RET-002 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of RET-002 is not yet a blind test.
