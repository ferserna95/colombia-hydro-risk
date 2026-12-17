-- National (SIN) hydrology and demand, one row per day, from XM's system-level metrics.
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
