-- The status of each subscriber now. The pattern keeps the versions and writes their validity.
with left_network as (
    select distinct subscriber_id
    from port_out
)

select
    s.subscriber_id,
    s.subscription_type,
    s.activation_date,
    l.subscriber_id is null as is_active,
    case when l.subscriber_id is not null then 'PORT_OUT' end as churn_reason
from subscriber as s
left join left_network as l on s.subscriber_id = l.subscriber_id
