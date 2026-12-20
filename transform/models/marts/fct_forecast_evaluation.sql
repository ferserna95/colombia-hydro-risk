-- Every stored forecast whose target day has an observed, non-suspect level (ADR 0015).
-- source = 'live' for forecasts published by the daily job, 'hindcast' for the backtest's day-by-day forecasts.
with forecasts as (
    select as_of_date, horizon_days, target_date, level_p10, level_p50, level_p90, model_version, 'live' as source
    from {{ source('forecast', 'fct_storage_forecast') }}
    union all
    select as_of_date, horizon_days, target_date, level_p10, level_p50, level_p90, model_version, 'hindcast' as source
    from {{ source('forecast', 'forecast_hindcast') }}
),

observed as (
    select obs_date, level_fraction
    from {{ ref('fct_system_daily') }}
    where level_fraction is not null and not level_is_suspect
)

select
    f.source,
    f.as_of_date,
    f.horizon_days,
    f.target_date,
    f.level_p10,
    f.level_p50,
    f.level_p90,
    o.level_fraction as level_observed,
    f.level_p50 - o.level_fraction as error,
    abs(f.level_p50 - o.level_fraction) as abs_error,
    o.level_fraction between f.level_p10 and f.level_p90 as inside_band,
    f.model_version
from forecasts as f
inner join observed as o on o.obs_date = f.target_date
