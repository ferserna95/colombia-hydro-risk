-- Reservoir dimension as SCD type 2, rebuilt from every XM catalogue snapshot kept in Silver.
-- A new version starts whenever name, region or status change; valid_to is exclusive.
with snapshots as (
    select
        reservoir_code,
        reservoir_name,
        hydro_region,
        status,
        snapshot_date,
        sha2(concat_ws('|', reservoir_name, hydro_region, status), 256) as attributes_hash
    from {{ source('silver', 'xm_reservoirs') }}
    where reservoir_code is not null
    qualify row_number() over (partition by reservoir_code, snapshot_date order by reservoir_name) = 1
),

changes as (
    select
        *,
        case
            when lag(attributes_hash) over (partition by reservoir_code order by snapshot_date) = attributes_hash
                then 0
            else 1
        end as is_new_version
    from snapshots
),

versions as (
    select
        *,
        sum(is_new_version) over (
            partition by reservoir_code order by snapshot_date rows unbounded preceding
        ) as version_number
    from changes
)

select
    reservoir_code,
    version_number,
    reservoir_name,
    hydro_region,
    status,
    min(snapshot_date) as valid_from,
    lead(min(snapshot_date)) over (partition by reservoir_code order by version_number) as valid_to,
    lead(min(snapshot_date)) over (partition by reservoir_code order by version_number) is null as is_current,
    reservoir_code like 'AGREGADO%' as is_aggregate
from versions
group by reservoir_code, version_number, reservoir_name, hydro_region, status
