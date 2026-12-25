<!-- status: draft-needs-sme-review -->
# Ad platform exports

Generic notes on the systems that usually feed `ad_spend_daily`, `campaigns` and `fx_rates`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Ad platform for search, social or video | spend, impressions and clicks per campaign, ad group and ad | `ad_spend_daily` |
| Affiliate network | partners, their clicks and orders, commission | `ad_spend_daily` |
| Export tool or agency | one daily file for all platforms, already brought to one layout | `ad_spend_daily` |
| Campaign list of the marketing team | codes, names, channels, status, budgets, often in a workbook | `campaigns` |
| Accounting | invoices of the platforms, exchange rates | reconciliation, `fx_rates` |

Spend of one campaign is often in the platform, in the file of the agency and on the invoice. Take the platform or its file as the source, and use the invoice for reconciliation of the month.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| Files arrive as one CSV per day, and one day is missing | the month is too low, without an error | check that every day is there; compare the row counts of L0 |
| A day is exported again after a correction | the day is counted twice, or the correction is lost | replace the whole day; decide by file name and time which file wins |
| Platforms change the last days: late clicks, invalid clicks taken off | yesterday's figures are not those of the invoice | load the last days again; ask how far back changes go |
| The ad account runs in another time zone than the report | spend around midnight falls on another day or month | write the time zone of the account in the contract; it cannot be repaired from daily rows |
| The account is billed in USD and the report is in VND | amounts of two currencies are added, or a rate is taken twice | keep amount and currency code; convert once, in the metric |
| Exchange rates are typed into a sheet of the workbook, one per month | a new month has no rate, or keeps last month's | keep them as reference data; see the check `spend_without_rate` |
| The invoice uses the platform's own rate and adds VAT or withholding tax | the report never equals the accounts | reconcile in the billing currency; explain the rest as rate and tax |
| Amounts are in micro units, cents, or have a decimal comma | spend is too high by a factor, or a text cannot be read | declare the unit and the format per file; compare one day with the platform's screen |
| Column names change with the language of the user who exports | the load fails, or a column is empty | map the columns by a fixed layout; reject a file with unknown headings |
| The last line of the file is a total | spend doubles | drop lines without a date and a campaign |
| Campaigns have the platform's id in one file and a name in another | the same campaign appears twice, or not at all | use one code for all platforms; see `spend_without_campaign` |
| Campaigns are renamed, copied or reused for the next season | history is split, or two campaigns become one | join on the code, never on the name |
| Paused and ended campaigns are missing from the default export | past months lose spend when they are loaded again | export every status; never filter spend by today's status |
| "Clicks" means all clicks in one export and link clicks in another | click-through rate and cost per click cannot be compared | write in the contract which one it is; see `clicks_above_impressions` |
| The platform reports its own conversions and their value | several platforms claim one order, and the sum is above the sales | never add them; take orders from the shop |
| Vouchers and free credit appear as spend, or do not | the cost is higher or lower than the money paid | ask how they are shown; keep them apart |

## Questions for the owner of the system

1. In which time zone and in which currency does each ad account run?
2. How many days back can spend, impressions and clicks still change?
3. Does the amount include VAT, commission or an agency fee?
4. Who creates campaign codes, and what happens to spend without one?
5. Which exchange rate does the report that people trust today use, and who enters it?
6. When a file is sent again, is it the whole day or only the changes?
