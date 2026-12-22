-- The national level stays within 0-105%, except on the days already known to be unusable: January 2000 (ADR 0004)
-- and the partial days of 2001-2002 (ADR 0020). A suspect day anywhere else is a new defect to look at.
select obs_date, level_fraction, capacity_share
from {{ ref('fct_system_daily') }}
where (level_fraction < 0 or level_fraction > 1.05) and not level_is_suspect
   or (
        level_is_suspect
        and obs_date >= date'2000-02-01'
        and obs_date != date'2001-01-01'
        and obs_date not between date'2001-12-16' and date'2002-04-29'
   )
