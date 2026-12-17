# 0005. XM for history since 2000, SIMEM for operating limits and prices

- Status: Accepted (amended by 0010)
- Date: 2026-12-14

## Context
XM's API (servapibi) has daily hydrology since 2000 but no reservoir operating minimums. SIMEM has the minimums,
spills, hourly spot price and scarcity price, but only since 2013. IDEAM (datos.gov.co) has rain and river levels per
station; NOAA publishes the Oceanic Niño Index.

## Decision
| Question | Source |
|----------|--------|
| Reservoir level, inflows, demand (2000-today) | XM |
| Operating minimums, spills, spot and scarcity prices (2013-today) | SIMEM |
| Rain and river level per station | IDEAM |
| El Niño / La Niña state | NOAA ONI |

Where XM and SIMEM overlap (2013-today), XM is the reference for the long series and SIMEM is reconciled against it
in a Gold test.

## Consequences
- 26 years of history for the risk questions (the April 2024 minimum of 28.6% is the lowest since 2000).
- Price and operating-limit analysis is limited to 2013 onwards.
- A reconciliation test catches drift between the two XM-operated systems.
