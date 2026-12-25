# Billing and top-up gateway

Generic notes on the systems that usually feed `recharges`, `plans` and the charges in `usage_daily`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Online charging | balances of prepaid subscribers, charged in real time, and their expiry | `usage_daily`, `recharges` |
| Billing for postpaid | monthly fees, usage per bill cycle, invoices, payments | `usage_daily`, `plans` |
| Top-up gateway | recharges from apps, banks, USSD and partners, with their status | `recharges` |
| Voucher management | codes of scratch cards, sold and used | `recharges` |
| Product catalogue | plans, bundles, prices, dates of sale | `plans` |

A recharge often exists in the gateway, in online charging and at the partner. Take the system that changes the balance as the source, and use the others for reconciliation only.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| The gateway writes UTC, billing writes local time | recharges after 17:00 UTC fall on the day before in UTC+7, and on another month at its end | declare the time zone of each source; convert once |
| A view or table is named daily and has one row per hour, or the other way round | a report adds up the wrong rows | read the key, not the name; write the grain in the contract |
| New partners get new source codes that nobody maps | an inner join to the mapping drops their recharges | keep them as `OTHER`; see the check `unmapped_channel_share` |
| A source code is used again for another partner | past recharges move to the new channel | give the mapping dates from and to |
| The gateway sends a message twice after a timeout | amount and count are too high | remove duplicates by the transaction id of the gateway, not by subscriber, time and amount |
| Reversals are written as negative recharges | the amount is netted, the count rises, and the subscriber looks active | take out both rows upstream; see `recharge_not_positive` |
| Failed attempts are in the same table with a status | the count is too high | keep the successful status only; fail on an unknown code |
| Bonus credit is added to the amount | the recharge amount is higher than the money received | keep paid and bonus amounts in two columns |
| Money moves from one subscriber to another | it looks like a new recharge of the receiver | leave transfers out; ask how they are marked |
| Scratch cards are sold weeks before they are used | sales of cards and recharges never agree in a month | count at the time of use; reconcile through the stock of cards |
| Test top-ups run in the real gateway | small amounts from a strange source code or an unknown subscriber | see `recharge_without_subscriber`; keep the test codes as reference data |
| Monthly fees are charged on one day | revenue has a peak on that day, and the fee looks like usage | keep fees apart from usage charges |
| The bill cycle is not the calendar month | postpaid revenue by invoice differs from revenue by usage date | say in the contract which one the report uses |
| Charges are kept with 4 or more decimals | totals differ when each row is rounded | round once, after the sum |
| Prices include VAT for prepaid and exclude it for postpaid | the two types cannot be added | find out per source; bring both to one basis before loading |

## Questions for the owner of the system

1. Which time zone has each time column, and is it the time of the request or of the change of balance?
2. Which status means that the money is on the balance, and can it still change?
3. How are reversals, transfers and bonus credit written?
4. Who keeps the list of source codes, and how do we hear about a new one?
5. Do the charges include VAT, and which fees are among them?
6. How long after the day can a recharge or a charge still arrive?
