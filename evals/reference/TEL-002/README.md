# TEL-002 reference solution

The neutral artifacts a correct migration of TEL-002 (monthly churn by subscription type) writes, in the layout
of the project root: every transform of the manifest with its SQL, and the contract it writes. The mart is
`transforms/mart/telco/mart_churn_monthly.*`; `int_subscriber_daily.*` replaces the nightly
procedure `dbo.usp_LoadSubscriberDaily`, and `int_subscriber_months.*` picks the days that a month needs.

They are copies of the files at the project root, which a test keeps identical. Built with `plain_sql`
or `dbt`, the mart equals the TEL-002 answers of the demo estate. Graders read this folder, and agents
must not (SPEC Appendix C). Until `evals` keeps it out of agent worktrees, the same files are also at
the project root, so a run of TEL-002 is not yet a blind test.
