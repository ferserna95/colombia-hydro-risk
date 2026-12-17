-- XM and SIMEM are both published by XM: where SIMEM reports a reservoir, its usable energy must agree with XM.
-- Fails when more than 3% of reservoir-days differ by over 0.5% (measured: 1.6% on 2013-2026).
with paired as (
    select s.usable_gwh as simem_gwh, x.usable_gwh as xm_gwh
    from {{ ref('stg_simem_reservoir_daily') }} as s
    join {{ ref('dim_reservoir') }} as d on d.reservoir_code = s.reservoir_code and d.is_current
    join {{ ref('stg_xm_reservoir_daily') }} as x
        on x.obs_date = s.obs_date and x.reservoir_name = d.reservoir_name
),

summary as (
    select
        count(*) as pairs,
        count_if(abs(simem_gwh - xm_gwh) > greatest(0.005 * abs(xm_gwh), 0.1)) as mismatches
    from paired
)

select * from summary where pairs = 0 or mismatches > 0.03 * pairs
