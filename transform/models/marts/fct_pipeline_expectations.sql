-- Lakeflow expectation results per pipeline update, Silver table and expectation (ADR 0018).
-- Read from the pipeline event log, which keeps a limited history; incremental, so older updates stay here.
-- Rows checked = rows processed in that update: every row for materialized views, new rows for streaming tables.
{{ config(materialized='incremental', unique_key=['update_id', 'table_name', 'expectation'],
          incremental_strategy='merge') }}

{% set pipeline_id = var('pipeline_id', '') %}
{% set check_type = 'array<struct<name:string,dataset:string,passed_records:bigint,failed_records:bigint>>' %}

with events as (
{% if pipeline_id %}
    select
        origin.update_id as update_id,
        substring_index(origin.flow_name, '.', -2) as table_name,
        timestamp as event_ts,
        from_json(details:flow_progress.data_quality.expectations::string, '{{ check_type }}') as checks
    from event_log('{{ pipeline_id }}')
    where event_type = 'flow_progress'
      and details:flow_progress.data_quality.expectations is not null
    {% if is_incremental() %}
      -- Updates take minutes; two days of overlap re-reads any update still in progress at the last run.
      and timestamp >= (select date_sub(max(checked_at), 2) from {{ this }})
    {% endif %}
{% else %}
    -- No pipeline id (dbt parse in CI): an empty, correctly typed result.
    select
        cast(null as string) as update_id,
        cast(null as string) as table_name,
        cast(null as timestamp) as event_ts,
        cast(null as {{ check_type }}) as checks
    where false
{% endif %}
),

checks as (
    select update_id, table_name, event_ts, explode(checks) as c
    from events
),

per_update as (
    select
        update_id,
        table_name,
        c.name as expectation,
        max(event_ts) as checked_at,
        sum(c.passed_records) as passed_records,
        sum(c.failed_records) as failed_records
    from checks
    group by update_id, table_name, c.name
)

select
    u.update_id,
    u.table_name,
    u.expectation,
    coalesce(r.action, 'unknown') as action,
    r.rule,
    u.checked_at,
    cast(u.checked_at as date) as checked_date,
    u.passed_records + u.failed_records as rows_checked,
    u.failed_records,
    u.failed_records / nullif(u.passed_records + u.failed_records, 0) as failure_rate
from per_update as u
left join {{ ref('expectation_rules') }} as r
    on r.table_name = u.table_name and r.expectation = u.expectation
