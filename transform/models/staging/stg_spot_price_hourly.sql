-- National spot price (PB_Nal) per hour, keeping the most mature settlement version available:
-- TXR (re-settlement) > TXF (final) > TX8 ... TX1 (first settlement). Versions differ by a few COP/kWh.
with ranked as (
    select
        price_ts,
        version,
        price_cop_kwh,
        row_number() over (
            partition by price_ts
            order by case version
                when 'TXR' then 100
                when 'TXF' then 99
                else try_cast(substring(version, 3) as int)
            end desc
        ) as maturity_rank
    from {{ source('silver', 'simem_spot_price') }}
    where variable = 'PB_Nal'
)

select
    price_ts,
    cast(price_ts as date) as price_date,
    version as settlement_version,
    price_cop_kwh
from ranked
where maturity_rank = 1
