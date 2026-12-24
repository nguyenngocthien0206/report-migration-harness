select
    snapshot_date as count_date,
    store_id,
    product_id,
    quantity_on_hand,
    cast(unit_cost_vnd as number(18, 2)) as unit_cost
from inventory_snapshot
