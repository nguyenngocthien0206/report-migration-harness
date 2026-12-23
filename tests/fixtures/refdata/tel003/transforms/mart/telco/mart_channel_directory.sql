select
    channel,
    source_code
from channels
where valid_to is null
