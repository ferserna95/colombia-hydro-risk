-- XM and SIMEM are both operated by XM: per reservoir and day, usable energy must agree.
-- Fails when more than 3% of reservoir-days differ by over 0.5% (measured: 1.6% on 2013-2026).
with paired as (
    select
        r.usable_gwh as simem_gwh,
        x.value / 1e6 as xm_gwh
    from {{ ref('fct_reservoir_daily') }} as r
    join {{ source('silver', 'xm_daily') }} as x
        on x.obs_date = r.obs_date
        and x.metric_id = 'VoluUtilDiarEner'
        and x.entity_type = 'Embalse'
        and x.entity_name = r.reservoir_name
),

summary as (
    select
        count(*) as pairs,
        count_if(abs(simem_gwh - xm_gwh) > greatest(0.005 * abs(xm_gwh), 0.1)) as mismatches
    from paired
)

select * from summary where pairs = 0 or mismatches > 0.03 * pairs
