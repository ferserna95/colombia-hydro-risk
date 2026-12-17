-- The national level stays within 0-105%, except the known January 2000 defect (flagged level_is_suspect).
select obs_date, level_fraction
from {{ ref('fct_system_daily') }}
where (level_fraction < 0 or level_fraction > 1.05) and not level_is_suspect
   or (level_is_suspect and obs_date >= date'2000-02-01')
