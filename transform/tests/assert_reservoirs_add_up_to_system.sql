-- Reservoirs must add up to the national usable energy and capacity every day (exact in XM): catches reservoirs
-- dropped or counted twice in fct_reservoir_daily.
with reservoirs as (
    select obs_date, sum(usable_gwh) as usable_gwh, sum(capacity_gwh) as capacity_gwh
    from {{ ref('fct_reservoir_daily') }}
    group by obs_date
)

select s.obs_date, s.usable_gwh, r.usable_gwh as reservoirs_usable_gwh, s.capacity_gwh, r.capacity_gwh
from {{ ref('fct_system_daily') }} as s
left join reservoirs as r on r.obs_date = s.obs_date
where r.obs_date is null
   or abs(r.usable_gwh - s.usable_gwh) > 0.005 * abs(s.usable_gwh)
   or abs(r.capacity_gwh - s.capacity_gwh) > 0.005 * s.capacity_gwh
