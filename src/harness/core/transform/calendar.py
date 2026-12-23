"""The canonical SQL of a `calendar`, generated from the fields of its pattern (SPEC 32).

The columns and their rules are those of the core pack's reference contract `ref.core.calendar`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from harness.core.artifacts.transform import TransformSpec
from harness.errors import ConfigError

HOLIDAYS = "holidays"  # the alias under which the generated SQL reads `holidays_ref`
HOLIDAY_DATE, HOLIDAY_NAME = "holiday_date", "holiday_name"
DAY = "calendar_date"
# No unit of the canonical catalog gives the number of a year, so years are counted from one.
EPOCH = "cast('2000-01-01' as date)"

_COLUMNS = {
    DAY: "days.calendar_date",
    "calendar_year": f"2000 + date_diff('year', {EPOCH}, days.calendar_date)",
    "calendar_quarter": "date_diff('quarter', days.year_start, days.calendar_date) + 1",
    "calendar_month": "date_diff('month', days.year_start, days.calendar_date) + 1",
    "month_start_date": "date_trunc('month', days.calendar_date)",
    "month_end_date": "date_add('day', -1, date_add('month', 1, days.month_start))",
    "quarter_start_date": "date_trunc('quarter', days.calendar_date)",
    "quarter_end_date": (
        "date_add('day', -1, date_add('quarter', 1, date_trunc('quarter', days.calendar_date)))"
    ),
    "week_start_date": "date_trunc_week(days.calendar_date, '{week_start}')",
    # The ISO year of a day is the calendar year of the Thursday of its week.
    "iso_year": f"2000 + date_diff('year', {EPOCH}, date_add('day', 3, days.monday))",
    "iso_week": "week_of_year(days.calendar_date)",
    "day_of_week": "date_diff('day', days.monday, days.calendar_date) + 1",
    "is_weekend": "date_diff('day', days.monday, days.calendar_date) >= 5",
    "fiscal_year": f"2000 + date_diff('year', {EPOCH}, days.fiscal_date)",
    "fiscal_quarter": (
        "date_diff('quarter', date_trunc('year', days.fiscal_date), days.fiscal_date) + 1"
    ),
    "fiscal_month": (
        "date_diff('month', date_trunc('year', days.fiscal_date), days.fiscal_date) + 1"
    ),
    "is_holiday": f"{HOLIDAYS}.{HOLIDAY_DATE} is not null",
    "holiday_name": f"{HOLIDAYS}.{HOLIDAY_NAME}",
}
COLUMNS = tuple(_COLUMNS)


def calendar_sql(spec: TransformSpec, columns: Sequence[str]) -> str:
    """Return one row per day from `start` to `end`, with the columns the contract asks for."""
    unknown = [name for name in columns if name not in _COLUMNS]
    if unknown:
        raise ConfigError(
            f"{spec.id}: a calendar has no column `{unknown[0]}`. It can give: "
            f"{', '.join(COLUMNS)}."
        )
    if DAY not in columns or list(spec.grain) != [DAY]:
        raise ConfigError(f"{spec.id}: the grain of a calendar is `{DAY}`.")
    start = date.fromisoformat(str(spec.start))
    last = (date.fromisoformat(str(spec.end)) - start).days
    places = range(len(str(last)))
    number = " + ".join(f"{10**place} * d{place}.digit" for place in places)
    tables = "\n    cross join ".join(f"digits as d{place}" for place in places)
    digits = "\n    union all\n    ".join(f"select {digit} as digit" for digit in range(10))
    shift = (13 - (spec.fiscal_year_start_month or 1)) % 12
    chosen = ",\n    ".join(
        f"{_COLUMNS[name].format(week_start=spec.week_start)} as {name}" for name in columns
    )
    return f"""with digits as (
    {digits}
),
numbers as (
    select {number} as day_number
    from {tables}
),
dates as (
    select date_add('day', day_number, cast('{start.isoformat()}' as date)) as calendar_date
    from numbers
    where day_number <= {last}
),
days as (
    select
        calendar_date,
        date_trunc('year', calendar_date) as year_start,
        date_trunc('month', calendar_date) as month_start,
        date_trunc('week', calendar_date) as monday,
        date_add('month', {shift}, date_trunc('month', calendar_date)) as fiscal_date
    from dates
)
select
    {chosen}
from days
left join {HOLIDAYS} on {HOLIDAYS}.{HOLIDAY_DATE} = days.calendar_date
"""  # noqa: S608 - every value is a checked field of the spec
