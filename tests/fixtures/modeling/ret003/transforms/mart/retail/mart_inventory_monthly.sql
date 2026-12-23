select
    date_trunc('month', snapshot_date) as snapshot_month_date,
    store_id,
    product_id,
    quantity_on_hand,
    unit_cost_vnd,
    quantity_on_hand * unit_cost_vnd as stock_value_vnd
from inventory
