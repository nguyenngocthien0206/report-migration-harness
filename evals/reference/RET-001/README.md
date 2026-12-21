# RET-001 reference solution

The neutral artifacts a correct migration of RET-001 (monthly net revenue by region) writes, in the
layout of the project root:

- `catalog/contracts/input/in.sales.orders.odcs.yaml` and
  `catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml`
- `transforms/staging/sales/stg_salesdb__sales_order.*` and
  `transforms/mart/retail/mart_monthly_net_revenue.*`

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the RET-001 answer of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of RET-001 is not yet a blind test.

The contracts leave out `harness.metricRef`, `harness.migratedFrom` and `harness.accessPolicy`, whose
targets do not exist yet. `semantic-layer`, `legacy-oracle` and `access-and-privacy` add them here
through a human-approved change.
