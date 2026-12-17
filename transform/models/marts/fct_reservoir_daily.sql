-- One row per reservoir and day (SIMEM, 2013+): storage, capacity and spills.
-- MOS/MOI (regulatory operating minimums) are kept as published but not compared with storage: SIMEM does not
-- state their reference volume, and for many reservoirs they exceed even the total storable volume.
select
    r.obs_date,
    r.reservoir_code,
    d.reservoir_name,
    d.hydro_region,
    r.usable_gwh,
    r.capacity_gwh,
    r.usable_gwh / nullif(r.capacity_gwh, 0) as usable_fraction,
    r.total_gwh,
    r.spill_gwh,
    r.mos_gwh,
    r.moi_gwh
from {{ ref('stg_simem_reservoir_daily') }} as r
left join {{ ref('dim_reservoir') }} as d
    on d.reservoir_code = r.reservoir_code and d.is_current
