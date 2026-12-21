-- Warns when any source is behind its allowed delay (ADR 0018). A warning, not an error: Gold still builds and
-- the forecast still runs; the SQL alert emails the owner. National data has its own failing test.
{{ config(severity='warn') }}

select source, latest_date, days_behind, max_delay_days
from {{ ref('fct_source_freshness') }}
where status = 'stale'
