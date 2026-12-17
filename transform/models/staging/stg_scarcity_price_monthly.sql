-- Scarcity price per month. Until Feb 2025 SIMEM publishes a single PrecioEscasez; from Mar 2025 the
-- regulation splits it into an upper and a lower price. The comparable ceiling is the upper one.
select
    month,
    coalesce(
        max(case when variable = 'PrecioEscasezSuperior' then price_cop_kwh end),
        max(case when variable = 'PrecioEscasez' then price_cop_kwh end)
    ) as scarcity_price_cop_kwh,
    max(case when variable = 'PrecioEscasezInferior' then price_cop_kwh end) as scarcity_price_lower_cop_kwh,
    max(case when variable = 'PrecioEscasezActivacion' then price_cop_kwh end) as activation_price_cop_kwh
from {{ source('silver', 'simem_scarcity_price') }}
group by month
