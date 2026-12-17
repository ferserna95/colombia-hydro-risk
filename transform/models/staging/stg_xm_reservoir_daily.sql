-- Reservoir hydrology per day from XM (2000+). XM covers every reservoir on every day and its reservoirs add up
-- exactly to the national figures, so it is the primary source for reservoir storage.
select
    obs_date,
    entity_name as reservoir_name,
    max(case when metric_id = 'VoluUtilDiarEner' then value end) / 1e6 as usable_gwh,
    max(case when metric_id = 'CapaUtilDiarEner' then value end) / 1e6 as capacity_gwh,
    max(case when metric_id = 'PorcVoluUtilDiar' then value end) as level_fraction,
    max(case when metric_id = 'VertEner' then value end) / 1e6 as spill_gwh,
    max(case when metric_id = 'VolTurbMasa' then value end) as turbined_mm3
from {{ source('silver', 'xm_daily') }}
where entity_type = 'Embalse'
group by obs_date, entity_name
