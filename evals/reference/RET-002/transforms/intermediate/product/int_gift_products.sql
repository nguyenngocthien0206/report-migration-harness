select
    p.product_code,
    g.valid_from as gift_from_date,
    g.valid_to as gift_to_date
from products as p
inner join gift_category as g on p.category_code = g.category_code
