# Usage records and subscriber base

Generic notes on the systems that usually feed `usage_daily`, `subscribers` and `subscriber_status_history`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Network elements and mediation | one record per call, message or part of a data session | `usage_daily` |
| Rating | the same records with their charge | `usage_daily` |
| Customer management | subscribers, contracts, type, plan, activation and end | `subscribers` |
| Subscriber register of the network | which numbers work in the network now | `subscribers` |
| Number portability system | requests and dates of numbers that come and go | `subscribers`, `subscriber_status_history` |
| Nightly status table | one row per subscriber and day with a status | `subscriber_status_history` |

`subscriber_status_history` has one row per month and subscriber with the status at three moments. A source with one row per day is turned around: the row of the last day of the month before, of the first day and of the last day.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| Status is stored for today only | churn of past months cannot be computed again | build the status per day from the activation, port-out and recharge dates |
| The nightly status job failed on some days | a month without its first or last day has no base or no churn | check that every day is there; run the missing days again |
| Port-outs come from another system one or more days later | a number is active after it left | load the last days again; see `active_after_port_out` |
| One month was corrected and the next one was not | net additions no longer explain the active base | see `previous_end_equals_closing`; load all months after the correction |
| "Active" means another thing in every system | the active base differs between two reports | write the rule and its number of days in the contract; see `active_subscribers` |
| The rule counts days with `<` in one place and `<=` in another | a subscriber is lost one day earlier or later, which matters at month end | test with a last recharge 89, 90 and 91 days old |
| Postpaid subscribers never recharge | a rule on recharges takes them as lost | ask how postpaid is treated today, and keep it for parity |
| A day without usage has no row | an average over the rows is too high | divide by the calendar days; see `average_daily_active_subscribers` |
| Test SIMs are known only to the analysts, in a list in a workbook | usage and ARPU are too high in some prefixes | keep the list as reference data with dates |
| Prefixes are read as numbers | leading zeros are lost and filters do not match | keep them as text |
| Files of usage records arrive late, roaming above all | the last days are too low and grow later | load with a lookback window; state the cut-off time of the report |
| A file is loaded twice | usage of a day doubles | reject a file name that was loaded; count records per file |
| Long calls and data sessions are split into partial records | the number of calls is too high, minutes and data are right | add up by the session id before counting |
| A number is given to a new customer | two subscribers share one history when the join is on the number | join on the subscriber id; see `usage_outside_service_period` |
| A change from prepaid to postpaid creates a new subscriber id | it looks like one loss and one new subscriber | ask for the link between the two ids |
| The type or plan is the one of today | past months change when a subscriber moves | keep the type with the row of the day or month |

## Questions for the owner of the system

1. When is a subscriber active in the report that people trust today, and does postpaid follow the same rule?
2. Is a number that is ported out still active on the day of the port-out?
3. Which day opens the month for churn: the first day, or the last day of the month before?
4. Does a data session or a call across midnight count on the day it starts?
5. Are incoming calls in the minutes, and are calls rounded up?
6. How many days after the usage can records still arrive?
7. Who keeps the list of test SIMs?
