-- A left join on purpose: usage of an unknown subscriber keeps its revenue and has no prefix, which
-- the contract refuses, instead of leaving without a trace.
select
    u.usage_date,
    u.subscriber_id,
    s.msisdn_prefix,
    s.subscription_type,
    t.msisdn_prefix is not null as is_test_sim,
    u.voice_minutes,
    u.data_mb,
    u.charge_amount
from usage as u
left join subscribers as s on u.subscriber_id = s.subscriber_id
left join test_sims as t
    on s.msisdn_prefix = t.msisdn_prefix
        and u.usage_date >= t.valid_from
        and (t.valid_to is null or u.usage_date <= t.valid_to)
