select
    subscriber_id,
    -- country code and operator prefix; the full number stays in landing
    substring(msisdn, 1, 6) as msisdn_prefix,
    subscription_type,
    activation_date
from subscriber
