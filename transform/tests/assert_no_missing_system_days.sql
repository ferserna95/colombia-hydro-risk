-- fct_system_daily uses row-based 30-day windows: a missing day would silently stretch the window.
select min(obs_date) as first_day, max(obs_date) as last_day, count(*) as days
from {{ ref('stg_xm_system_daily') }}
having datediff(max(obs_date), min(obs_date)) + 1 <> count(*)
