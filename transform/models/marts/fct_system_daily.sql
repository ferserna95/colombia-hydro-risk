-- One row per day for the national system: storage, inflows, demand, prices and ENSO phase.
with system as (
    select * from {{ ref('stg_xm_system_daily') }}
),

prices as (
    select
        price_date,
        avg(price_cop_kwh) as spot_price_avg_cop_kwh,
        max(price_cop_kwh) as spot_price_max_cop_kwh,
        count(*) as price_hours
    from {{ ref('stg_spot_price_hourly') }}
    group by price_date
),

-- ONI seasons are dated by their centre month and NOAA publishes about a month later, so each month carries
-- the latest season published on or before it.
enso as (
    select
        m.month,
        last_value(o.oni, true) over (order by m.month rows unbounded preceding) as oni,
        last_value(o.phase, true) over (order by m.month rows unbounded preceding) as enso_phase
    from (select distinct date_trunc('MONTH', obs_date) as month from system) as m
    left join {{ source('silver', 'oni') }} as o on o.season_center = m.month
),

enriched as (
    select
        s.obs_date,
        s.level_fraction,
        -- XM's first load reports the system above 100% in January 2000 (ADR 0004): unusable for statistics.
        s.level_fraction > 1.05 as level_is_suspect,
        s.usable_gwh,
        s.capacity_gwh,
        s.inflow_gwh,
        s.inflow_hist_gwh,
        s.inflow_gwh / nullif(s.inflow_hist_gwh, 0) as inflow_ratio,
        sum(s.inflow_gwh) over w30 / nullif(sum(s.inflow_hist_gwh) over w30, 0) as inflow_ratio_30d,
        s.demand_gwh,
        p.spot_price_avg_cop_kwh,
        p.spot_price_max_cop_kwh,
        sc.scarcity_price_cop_kwh,
        p.spot_price_avg_cop_kwh / nullif(sc.scarcity_price_cop_kwh, 0) as spot_to_scarcity_ratio,
        e.oni,
        e.enso_phase
    from system as s
    left join prices as p on p.price_date = s.obs_date
    left join {{ ref('stg_scarcity_price_monthly') }} as sc on sc.month = date_trunc('MONTH', s.obs_date)
    left join enso as e on e.month = date_trunc('MONTH', s.obs_date)
    window w30 as (order by s.obs_date rows between 29 preceding and current row)
)

select
    *,
    -- Where today's level sits among the same calendar day in every other year (0 = lowest on record).
    case
        when not level_is_suspect
            then percent_rank() over (
                partition by level_is_suspect, dayofyear(obs_date) order by level_fraction
            )
    end as level_percentile_for_day
from enriched
