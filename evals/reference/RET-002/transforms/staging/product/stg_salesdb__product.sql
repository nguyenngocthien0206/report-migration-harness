select
    product_id,
    trim(product_code) as product_code,
    trim(product_name) as product_name,
    trim(category_code) as category_code,
    cast(unit_cost_vnd as number(18, 2)) as unit_cost
from product
