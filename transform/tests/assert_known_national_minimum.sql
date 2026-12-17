-- Regression check on real data: the lowest national level since 2000 is 28.564% on 2024-04-18.
-- If a pipeline change moves this, the change is wrong (or XM revised history, which needs a look).
with lowest as (
    select obs_date, level_fraction
    from {{ ref('fct_system_daily') }}
    where not level_is_suspect
    order by level_fraction
    limit 1
)

select * from lowest
where obs_date <> date'2024-04-18' or abs(level_fraction - 0.28564) > 0.00001
