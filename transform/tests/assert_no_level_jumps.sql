-- Reservoirs of this size do not gain or lose 10 points of national storage overnight (the largest real change since
-- 2000 is 3.5). A bigger step means that the figures of one of the two days cover a different set of reservoirs.
with days as (
    select
        obs_date,
        level_fraction,
        lag(obs_date) over (order by obs_date) as previous_date,
        lag(level_fraction) over (order by obs_date) as previous_level
    from {{ ref('fct_system_daily') }}
    where not level_is_suspect
)

select *
from days
where datediff(obs_date, previous_date) = 1
  and abs(level_fraction - previous_level) > 0.10
