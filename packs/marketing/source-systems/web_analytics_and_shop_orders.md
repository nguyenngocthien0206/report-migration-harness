<!-- status: draft-needs-sme-review -->
# Web analytics and shop orders

Generic notes on the systems that usually feed `touchpoints` and `conversions`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Web analytics with an API | visits, their source and campaign, events, an id per visitor | `touchpoints` |
| Tag manager and tracking tags | the scripts that report a visit or an order | `touchpoints`, `conversions` |
| Web shop | orders, their value and status, customer accounts | `conversions` |
| Mobile measurement | installs and events in the app, with their campaign | `touchpoints` |
| Customer data platform | links between visitors, devices and customers | `conversions` |

Take orders and their value from the shop, and only the way to the order from the web analytics. The two never have the same number of orders.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| The API answers in pages and limits the number of calls | the last pages are missing, and recent visits with them | follow the pages to the end; retry after a limit; compare the count with the API's total |
| Late events are added to past days | the last touch of an order changes after the report | load the last days again; see `last_touch_equals_touchpoints` |
| The API gives UTC, the shop writes local time | a touch looks later than its order, or 7 hours too old; orders change the month | convert both to UTC once, in staging; see `last_touch_after_conversion` |
| The confirmation page is loaded again and the tag fires twice | an order counts twice | keep the first row of each order number; see `order_appears_twice` |
| The macro or the pivot of the old workbook removes these duplicates | the export has more orders than the report | look for the step in the workbook, not only in the SQL |
| Links of the ads miss the campaign parameters, or have them in other letter case | paid visits look direct or like another campaign | agree on one spelling; list codes that are not in `campaigns` |
| A visit through a payment page comes back as a new visit | the payment provider becomes the last touch | leave these referrers out; ask for the list |
| A direct visit follows the campaign visit | the campaign loses the order when the last visit counts | ask which rule the old report has: any visit, or the last visit with a campaign |
| The lookback is written into the query, as whole dates or as exact time | orders at the edge are in one report and not in the other | test with a touch exactly at the limit and one minute older |
| Two reports use 7 and 30 days | the same campaign has two revenues, both right | write the days beside the figure; see `lookback_days` of `attributed_revenue` |
| A visitor is a cookie, which is deleted or expires | an order has no touch, and the share of direct visits rises | accept it, and watch the share of orders without a touch |
| One person uses a phone and a laptop | the touch is on one visitor, the order on the other | only a login links them; say whether the source does so |
| Visitors who refuse tracking are missing | touches and tracked orders fall while sales do not | take orders from the shop; note the date of a new consent banner |
| Test orders, orders of employees and orders by phone are in the shop | conversions without any visit | ask how they are marked; decide whether they belong in the report |
| "New customer" comes from the visitor, not from the customer | old customers on a new phone look new | take it from the first order in the shop; leave guests null |
| Orders are cancelled or returned after the report | marketing revenue is above the revenue in the accounts | say that it is the value at the time of the order |

## Questions for the owner of the system

1. Which time zone has each time column, in the API and in the shop?
2. How long can visits and events of a past day still arrive?
3. Which rule gives an order to a campaign today, and how many days back does it look?
4. What does a direct visit do to that rule?
5. Which order number links the shop and the web analytics, and can it appear twice?
6. How does the shop know that a customer is new, and what happens with guest orders?
7. Which columns identify a person or a device, and who may read them?
