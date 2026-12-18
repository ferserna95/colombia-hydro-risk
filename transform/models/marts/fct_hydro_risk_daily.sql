-- Daily hydrological risk of the power system. The rules are transparent heuristics built from this
-- project's data, not XM's or CREG's official indicators; every input is kept so each level can be explained.
with inputs as (
    select
        obs_date,
        level_fraction,
        level_percentile_for_day,
        inflow_ratio_30d,
        oni,
        enso_phase,
        spot_to_scarcity_ratio
    from {{ ref('fct_system_daily') }}
    where not level_is_suspect
)

select
    *,
    case
        when level_fraction < 0.30
            or (spot_to_scarcity_ratio >= 1 and level_fraction < 0.40) then 'critical'
        when level_fraction < 0.40
            or spot_to_scarcity_ratio >= 1
            or level_percentile_for_day < 0.05
            or (oni >= 1.0 and inflow_ratio_30d < 0.8) then 'high'
        when level_fraction < 0.55
            or level_percentile_for_day < 0.15
            or oni >= 0.5
            or inflow_ratio_30d < 0.9 then 'elevated'
        else 'normal'
    end as risk_level,
    concat_ws(', ',
        case when level_fraction < 0.40 then 'low storage' end,
        case when level_percentile_for_day < 0.15 then 'storage in bottom 15% for the date' end,
        case when inflow_ratio_30d < 0.9 then 'inflows below historical mean' end,
        case when oni >= 0.5 then 'El Niño' end,
        case when spot_to_scarcity_ratio >= 1 then 'spot price at scarcity level' end
    ) as risk_drivers
from inputs
