select
    usage_date,
    subscriber_id,
    voice_minutes,
    data_mb,
    cast(charge_vnd as number(18, 2)) as charge_amount
from usage_daily
