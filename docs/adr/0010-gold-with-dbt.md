# 0010. Gold layer in dbt, run by one daily Databricks job

- Status: Accepted (amends 0005)
- Date: 2026-12-17

## Context
Silver holds typed, deduplicated tables per source. Analysts and the dashboard need one row per day with
storage, inflows, demand, prices and ENSO phase, plus an explainable risk level. Free Edition has one SQL
warehouse and limits concurrent tasks.

## Decision
- Gold is a dbt project in `transform/` (dbt-databricks), written to `hydro.gold`: staging views
  (`stg_*`), a reservoir dimension as SCD type 2 (`dim_reservoir`, rebuilt from XM catalogue snapshots) and
  three tables: `fct_system_daily`, `fct_reservoir_daily`, `fct_hydro_risk_daily`.
- One job (`resources/hydro_daily_job.yml`) refreshes the pipeline, then runs `dbt build` on the warehouse, so
  models and tests run together and a failed test stops the run. The schedule (07:00 Bogota) ships paused.
- CI runs `dbt parse` without a warehouse connection.
- The hourly spot price keeps the most mature settlement version: TXR > TXF > TX8 ... TX1. Versions differ by a
  few COP/kWh (first vs final settlement on 2024-04-10 18:00: 1046.9 vs 1049.7).
- The comparable scarcity price is `PrecioEscasez` until Feb 2025 and `PrecioEscasezSuperior` from Mar 2025,
  when regulation split it into upper and lower prices.
- The risk level is a transparent heuristic (storage level and its percentile for the calendar day, 30-day
  inflows against the historical mean, ONI, spot price against scarcity price). It is not an official XM or
  CREG indicator; every input and the drivers that fired are kept in the row.

## Findings that shaped the models
- **SIMEM aggregates.** `reservas_hidraulicas` includes `AGREGADO_SIN` (national total, since Jul 2025) and
  `AGREGADO_BOGOTA`; summing all rows doubled the national volume. Staging drops both.
- **XM vs SIMEM reconcile.** Without the aggregates, usable energy per reservoir and day agrees within 0.5% on
  98.4% of 112,005 reservoir-days (2013-2026). A singular test fails above 3% mismatches.
- **Operating minimums are not comparable with storage.** SIMEM publishes MOS/MOI without the reference
  volume, and since 2024 the average MOS exceeds the reservoir's usable capacity (e.g. Ituango, MOS 787 GWh vs
  250 GWh capacity). An earlier claim that 11 reservoirs were "below their minimum" on 2024-04-30 rested on
  this comparison and was withdrawn. MOS/MOI stay in `fct_reservoir_daily` as published, not used for risk.
  This amends ADR 0005, which chose SIMEM for operating limits.
- **Regression anchor.** A test fixes the national minimum since 2000 at 28.564% on 2024-04-18.

## Consequences
- Gold rebuilds fully each day (about 16 s of warehouse time); incremental models are not needed at this size.
- SISGA, TOMINE and NEUSA (Bogota system) appear in SIMEM until Jun 2025 but not in XM's current catalogue:
  the relationship test warns instead of failing.
