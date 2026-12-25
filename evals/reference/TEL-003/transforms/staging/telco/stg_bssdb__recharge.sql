select
    recharge_id,
    subscriber_id,
    recharged_at_utc as recharged_at,
    cast(to_local(recharged_at_utc, 'Asia/Ho_Chi_Minh') as date) as recharge_date,
    source_code,
    cast(amount_vnd as number(18, 2)) as amount
from recharge
