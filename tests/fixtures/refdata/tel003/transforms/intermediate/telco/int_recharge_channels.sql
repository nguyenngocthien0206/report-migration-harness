-- Both ends of a validity range belong to it.
select
    r.recharge_id,
    r.recharge_date,
    coalesce(m.channel, 'OTHER') as channel,
    r.amount_vnd
from recharges as r
left join channels as m
    on r.source_code = m.source_code
        and r.recharge_date >= m.valid_from
        and (m.valid_to is null or r.recharge_date <= m.valid_to)
