-- SIMEM reservoir rows, one per physical unit and day, matching XM's catalogue:
-- * AGREGADO_SIN (national total, since Jul 2025) is dropped: it is a sum of the other rows.
-- * The Bogota system is one unit, AGREGADO ("AGREGADO BOGOTA" in XM). SIMEM called it AGREGADO_BOGOTA until
--   2025-01-07 and kept publishing its components SISGA, TOMINE and NEUSA until Jun 2025; keeping both counted
--   Bogota twice (national total +20% in Jan-Jun 2025).
select
    obs_date,
    case when reservoir_code = 'AGREGADO_BOGOTA' then 'AGREGADO' else reservoir_code end as reservoir_code,
    usable_kwh / 1e6 as usable_gwh,
    capacity_kwh / 1e6 as capacity_gwh,
    total_kwh / 1e6 as total_gwh,
    spill_kwh / 1e6 as spill_gwh,
    min_operating_upper_kwh / 1e6 as mos_gwh,
    min_operating_lower_kwh / 1e6 as moi_gwh
from {{ source('silver', 'simem_reservoirs') }}
where reservoir_code not in ('AGREGADO_SIN', 'SISGA', 'TOMINE', 'NEUSA')
