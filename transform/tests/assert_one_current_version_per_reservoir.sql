select reservoir_code, count_if(is_current) as current_versions
from {{ ref('dim_reservoir') }}
group by reservoir_code
having count_if(is_current) <> 1
