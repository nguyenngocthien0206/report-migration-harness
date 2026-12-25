# MKT-001 reference solution

The neutral artifacts a correct migration of MKT-001 (campaign spend, attributed revenue and ROAS by month) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/marketing/mart_campaign_roas_monthly.*`; `int_order_touches.*` finds the last touches of
every order, and `int_fx_rates.*` reads the monthly rates.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the MKT-001 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of MKT-001 is not yet a blind test.
