select
    rate_month as rate_date,
    currency_code as from_currency,
    'VND' as to_currency,
    rate_type,
    rate_vnd as rate
from rates
