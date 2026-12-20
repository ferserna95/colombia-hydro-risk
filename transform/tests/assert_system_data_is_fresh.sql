-- Fails the daily job when ingestion stopped: the newest national storage day must be at most 3 days old
-- (XM publishes the previous day overnight). ADR 0014.
select max(obs_date) as last_day
from {{ ref('fct_system_daily') }}
having max(obs_date) < date_sub(current_date(), 3)
