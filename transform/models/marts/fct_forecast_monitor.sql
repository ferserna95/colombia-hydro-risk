-- One row per horizon: is the live forecast as good as the backtest said? (ADR 0015)
-- Live window: forecasts whose target day is in the last 90 days. Thresholds are set here and only here.
{% set window_days = 90 %}
{% set min_n = 20 %}
{% set min_n_coverage = 30 %}
{% set mae_ratio_limit = 1.5 %}
{% set coverage_floor = 0.6 %}

with live as (
    select
        horizon_days,
        count(*) as n_live,
        avg(abs_error) as mae_live,
        avg(case when inside_band then 1.0 else 0.0 end) as coverage_live,
        max(target_date) as last_checked_day
    from {{ ref('fct_forecast_evaluation') }}
    where source = 'live'
      and target_date > date_sub(current_date(), {{ window_days }})
    group by horizon_days
),

hindcast as (
    select
        horizon_days,
        count(*) as n_hindcast,
        avg(abs_error) as mae_hindcast,
        avg(case when inside_band then 1.0 else 0.0 end) as coverage_hindcast
    from {{ ref('fct_forecast_evaluation') }}
    where source = 'hindcast'
    group by horizon_days
)

select
    h.horizon_days,
    coalesce(l.n_live, 0) as n_live,
    l.mae_live,
    l.coverage_live,
    l.last_checked_day,
    h.n_hindcast,
    h.mae_hindcast,
    h.coverage_hindcast,
    l.mae_live / h.mae_hindcast as mae_ratio,
    case
        when coalesce(l.n_live, 0) < {{ min_n }} then 'collecting'
        when l.mae_live > {{ mae_ratio_limit }} * h.mae_hindcast then 'degraded'
        when l.n_live >= {{ min_n_coverage }} and l.coverage_live < {{ coverage_floor }} then 'degraded'
        else 'ok'
    end as status
from hindcast as h
left join live as l on l.horizon_days = h.horizon_days
