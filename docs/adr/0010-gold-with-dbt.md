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
- The risk level is a transparent heuristic (storage level and its percentile for the calendar day among
  earlier years only, so no value uses information from after its date; 30-day
  inflows against the historical mean, ONI, spot price against scarcity price). It is not an official XM or
  CREG indicator; every input and the drivers that fired are kept in the row.

## Findings that shaped the models
- **XM is the primary source for reservoirs.** XM reports every reservoir every day since 2000, and its
  reservoirs add up exactly to the national usable energy and capacity on all 9,845 days. SIMEM misses
  reservoirs: El Quimbo in its first weeks (Nov 2015), Ituango until late 2022, and up to 8 reservoirs on
  isolated days (e.g. 2025-05-06). `fct_reservoir_daily` therefore takes storage, capacity and spills from XM and
  only total volume and MOS/MOI from SIMEM (`in_simem` marks the days it reports). A test checks every day that
  reservoirs add up to the national figures.
- **SIMEM aggregates.** `reservas_hidraulicas` includes `AGREGADO_SIN` (national total, since Jul 2025), which
  staging drops. The Bogota system is one unit in XM ("AGREGADO BOGOTA"); SIMEM called it `AGREGADO_BOGOTA`
  until 2025-01-07, then `AGREGADO`, and kept publishing its components SISGA, TOMINE and NEUSA until Jun 2025.
  Keeping aggregate and components counted Bogota twice (+20% national volume in Jan-Jun 2025). Staging keeps
  the aggregate under one code and drops the components.
- **XM vs SIMEM reconcile.** Where SIMEM reports a reservoir, usable energy agrees with XM within 0.5% on 98.4%
  of reservoir-days (2013-2026). A singular test fails above 3% mismatches.
- **Operating minimums are not comparable with storage.** SIMEM publishes MOS/MOI without the reference
  volume, and since 2024 the average MOS exceeds the reservoir's usable capacity (e.g. Ituango, MOS 787 GWh vs
  250 GWh capacity). An earlier claim that 11 reservoirs were "below their minimum" on 2024-04-30 rested on
  this comparison and was withdrawn. MOS/MOI stay in `fct_reservoir_daily` as published, not used for risk.
  This amends ADR 0005, which chose SIMEM for operating limits.
- **Regression anchor.** A test fixes the national minimum since 2000 at 28.564% on 2024-04-18.

## Consequences
- Gold rebuilds fully each day (about 20 s of warehouse time); incremental models are not needed at this size.
- The day-of-year percentile needs 5 earlier years, so it is null for 2000-2004 and on 29 February.
- Row-based 30-day windows assume no missing days; a test fails if a day is missing.
