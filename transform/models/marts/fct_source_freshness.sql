-- Newest day per source against the delay each source normally publishes with (ADR 0018).
-- max_delay_days is set from observed publication: change it here, nowhere else.
with latest as (
    select 'XM national storage' as source, 'Daily' as cadence, max(obs_date) as latest_date, 3 as max_delay_days
    from {{ ref('fct_system_daily') }}
    union all
    select 'SIMEM reservoirs', 'Daily', max(obs_date), 5
    from {{ ref('stg_simem_reservoir_daily') }}
    union all
    select 'SIMEM spot price', 'Hourly', max(price_date), 5
    from {{ ref('stg_spot_price_hourly') }}
    union all
    -- Monthly: the month is dated by its first day and published around it.
    select 'SIMEM scarcity price', 'Monthly', max(month), 45
    from {{ ref('stg_scarcity_price_monthly') }}
    union all
    -- A three-month season dated by its centre month, published about a month after it ends.
    select 'NOAA ONI', 'Seasonal', max(season_center), 110
    from {{ source('silver', 'oni') }}
)

select
    source,
    cadence,
    latest_date,
    datediff(current_date(), latest_date) as days_behind,
    max_delay_days,
    case when datediff(current_date(), latest_date) <= max_delay_days then 'fresh' else 'stale' end as status
from latest
