# Troubleshooting

Common failures and how to fix them.

## Status

Partly written. The rest is written while solving [`docs-and-ci`](../problems/docs-and-ci.md).

## A reconciliation breaks

Go through the levels from L0 up. A gap in L0 also shows in the mart, so fix the lowest red level first.

| What you see | Likely cause | What to do |
| --- | --- | --- |
| L0, `row_count` lower in landing, cause `ingestion_gap` | rows came with an old cursor value after the load had passed it | Drop the landing table and load again. When it comes back, choose a cursor that the source sets when it writes the row. |
| L0, `checksum.<column>` differs, row counts agree | a value changed in the source without a new cursor value, or a type loses digits | Compare the type in both contracts. Drop the landing table and load again. |
| L0, `row_count` higher in landing | rows were deleted in the source | Hard deletes are not followed yet ([Ingestion](ingestion.md#not-supported)). Use a delete flag of the source, or drop the landing table and load again. |
| L1, `row_count` lower in staging | the staging SQL filters or joins rows away | Keep the rows, or move them to `<staging table>__quarantine` with a reason code. |
| L2, `unexplained` above the tolerance | the mart excludes rows that no bridge item names, or a join doubles rows | Look at one red partition in `harness recon report`. Correct the SQL, or add the missing bridge item. |
| L2, a bridge item fails | its rows push the total the other way, such as negative amounts | Check the predicate and the sign of the amounts. |
| L4, the figure is refused | nobody signed it, or it changed after that | The data owner signs the current file. |
| L4, `net_revenue` differs | the mart or the figure is wrong | When L0 to L2 are green, ask the source of the figure. Never change it to make it fit. |

`harness breaks update --root-cause` records what you found.
