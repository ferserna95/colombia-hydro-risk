-- SIMEM reservoir rows without the aggregates: AGREGADO_SIN is the national total (since Jul 2025) and
-- AGREGADO_BOGOTA groups the Bogota system; summing them with the reservoirs counts energy twice.
select
    obs_date,
    reservoir_code,
    usable_kwh / 1e6 as usable_gwh,
    capacity_kwh / 1e6 as capacity_gwh,
    total_kwh / 1e6 as total_gwh,
    spill_kwh / 1e6 as spill_gwh,
    min_operating_upper_kwh / 1e6 as mos_gwh,
    min_operating_lower_kwh / 1e6 as moi_gwh
from {{ source('silver', 'simem_reservoirs') }}
where reservoir_code not in ('AGREGADO_SIN', 'AGREGADO_BOGOTA')
