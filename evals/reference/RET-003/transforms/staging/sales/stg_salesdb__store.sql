select
    store_id,
    trim(store_code) as store_code,
    trim(store_name) as store_name,
    trim(region_code) as region_code,
    closed_date
from store
