-- One row per reservoir and day since 2000. Storage, capacity and spills come from XM (complete coverage);
-- SIMEM adds the total storable volume and the published operating minimums from 2013 where it reports the
-- reservoir. SIMEM misses reservoirs on some days (El Quimbo in Nov 2015, Ituango until late 2022, isolated
-- days in 2017-2025), so its columns are null there.
-- MOS/MOI are kept as published but not compared with storage: SIMEM does not state their reference volume, and
-- for many reservoirs they exceed even the usable capacity (ADR 0010).
select
    x.obs_date,
    d.reservoir_code,
    x.reservoir_name,
    d.hydro_region,
    x.usable_gwh,
    x.capacity_gwh,
    x.level_fraction,
    x.spill_gwh,
    x.turbined_mm3,
    s.total_gwh,
    s.mos_gwh,
    s.moi_gwh,
    s.reservoir_code is not null as in_simem
from {{ ref('stg_xm_reservoir_daily') }} as x
left join {{ ref('dim_reservoir') }} as d
    on d.reservoir_name = x.reservoir_name and d.is_current
left join {{ ref('stg_simem_reservoir_daily') }} as s
    on s.obs_date = x.obs_date and s.reservoir_code = d.reservoir_code
