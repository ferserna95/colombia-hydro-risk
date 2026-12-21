-- National (SIN) hydrology and demand, one row per day, from XM's system-level metrics.
-- reservoir_coverage: share of reservoirs with a capacity that day that also report their volume. XM publishes
-- yesterday in pieces, so at 06:00 the newest day can be a fraction of the system (6 of 24 on 2026-12-20).
with reservoirs as (
    select
        obs_date,
        count(case when metric_id = 'VoluUtilDiarEner' then 1 end)
        / nullif(count(case when metric_id = 'CapaUtilDiarEner' then 1 end), 0) as reservoir_coverage
    from {{ source('silver', 'xm_daily') }}
    where entity_type = 'Embalse'
    group by obs_date
),

system as (
    select
        obs_date,
        max(case when metric_id = 'PorcVoluUtilDiar' then value end) as level_fraction,
        max(case when metric_id = 'VoluUtilDiarEner' then value end) / 1e6 as usable_gwh,
        max(case when metric_id = 'CapaUtilDiarEner' then value end) / 1e6 as capacity_gwh,
        max(case when metric_id = 'AporEner' then value end) / 1e6 as inflow_gwh,
        max(case when metric_id = 'AporEnerMediHist' then value end) / 1e6 as inflow_hist_gwh,
        max(case when metric_id = 'DemaSIN' then value end) / 1e6 as demand_gwh
    from {{ source('silver', 'xm_daily') }}
    where entity_type = 'Sistema'
    group by obs_date
)

select s.*, r.reservoir_coverage
from system as s
left join reservoirs as r on r.obs_date = s.obs_date
