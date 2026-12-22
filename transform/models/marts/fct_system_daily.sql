-- One row per day for the national system: storage, inflows, demand, prices and ENSO phase.
-- Days of the last week that XM has not finished publishing (under 90% of reservoirs reporting) are left out
-- until a later extraction completes them; older days are final whatever their coverage.
with system as (
    select
        *,
        -- Capacity reported that day against the most reported within six months: how much of the system the
        -- figures cover. From 2001-12-16 to 2002-04-29 XM lists 4 of 19 reservoirs (ADR 0020).
        capacity_gwh / max(capacity_gwh) over (
            order by obs_date rows between 180 preceding and 180 following
        ) as capacity_share
    from {{ ref('stg_xm_system_daily') }}
    where not (coalesce(reservoir_coverage, 0) < 0.9 and obs_date >= date_sub(current_date(), 7))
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
        -- Unusable for statistics: the system above 100% in XM's first load, January 2000 (ADR 0004), and days
        -- when the figures cover only part of the system (ADR 0020).
        s.level_fraction > 1.05 or s.capacity_share < 0.7 as level_is_suspect,
        s.capacity_share,
        s.reservoir_coverage,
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
),

-- Where the level sits among the same calendar day of EARLIER years only (0 = below every earlier year,
-- 1 = above all), so the value is what was knowable that day. Needs at least 5 earlier years.
history as (
    select
        cur.obs_date,
        count(prev.obs_date) as earlier_years,
        count_if(prev.level_fraction < cur.level_fraction) as earlier_years_lower
    from enriched as cur
    left join enriched as prev
        on date_format(prev.obs_date, 'MM-dd') = date_format(cur.obs_date, 'MM-dd')
        and prev.obs_date < cur.obs_date
        and not prev.level_is_suspect
    group by cur.obs_date
)

select
    e.*,
    case
        when not e.level_is_suspect and h.earlier_years >= 5
            then h.earlier_years_lower / h.earlier_years
    end as level_percentile_for_day
from enriched as e
left join history as h on h.obs_date = e.obs_date
