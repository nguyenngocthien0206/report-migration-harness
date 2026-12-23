-- Both ends of a validity range belong to it. A code without a mapping is OTHER.
select
    r.recharge_date,
    coalesce(m.channel, 'OTHER') as channel,
    sum(r.amount_vnd) as amount_vnd,
    count(*) as recharge_count
from recharges as r
left join channels as m
    on r.source_code = m.source_code
        and r.recharge_date >= m.valid_from
        and (m.valid_to is null or r.recharge_date <= m.valid_to)
group by r.recharge_date, coalesce(m.channel, 'OTHER')
