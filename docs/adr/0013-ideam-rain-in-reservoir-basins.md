# 0013. IDEAM rain in the reservoir basins is not integrated

- Status: Rejected
- Date: 2026-12-19

## Context
The plan was to add rain over each reservoir's upstream basin, from IDEAM's automatic stations on datos.gov.co
(`s54a-sgyg`, CC BY-SA 4.0), as a leading signal for inflows and as a feature for the storage forecast
(ADR 0012). Before building it we measured the source. Stations were assigned to basins through IDEAM's station
catalog (`hp9r-jxuu`) by hydrographic subzone.

**Speed** (daily totals per station computed by the API, one day per request, uncached):

| Period | Time per day | Whole period |
|---|---|---|
| Jan 2017 - May 2019 | 15-120 s, some requests never answer | about 15 h, with failures |
| Jun 2019 - today | 1-2 s | about 1-2 h |

A whole month per request takes minutes or times out; filtering by a list of stations is slower still.

**Coverage** (one day per month, 2017-2026, 120 days):
- 5 days have no reading anywhere in the country (Sep 2019, Mar 2022, Jun 2024, Feb 2025, Nov 2026) and two more
  have 6 and 21 stations.
- The network fell from 350-600 reporting stations to 66-168 between May 2023 and October 2024, the El Niño
  drought that produced the lowest storage on record (28.6% on 18 April 2024).
- In April 2024, after quality checks (80% of usual readings, no negative or impossible values), most basins
  had one valid station or none; 28% of station-days were incomplete. Alto Anchicayá and Urrá have no automatic
  station on any sampled day.

**Alternatives looked at**
- IDEAM's DHIME portal has decades of daily rain from manual gauges in every basin, but its licence allows
  personal, private use only and forbids publishing without written permission, and it has no public API.
- Reanalysis (ERA5 through Open-Meteo, CC BY 4.0) and CHIRPS v3 (CC BY 4.0) are continuous since 1940 and 1981.

## Decision
IDEAM rain is not integrated. The extractor for IDEAM's per-day readings (`src/hydro_ingest/ideam.py`) stays as
it was; no basin rain tables, job task or dashboard widget are added.

The reason is value, not effort: XM already publishes each reservoir's daily inflows, which is the water that
actually reaches it, rain minus what the basin keeps. Observed rain leads inflows by days, too little for a
1-8 week forecast whose features already include 7/30/90-day inflows. Six years of history cannot be tested in
the 2010-2025 backtest, and the source fails precisely in the drought the project is about.

## Consequences
- The project stays smaller: no new source to monitor, no gaps to explain in the dashboard.
- If rain becomes useful later, the better candidate is forecast rain over the basins (what will fall in the
  next weeks), tested against the backtest like any other feature; observed rain would come from a continuous
  gridded source, with IDEAM stations only as a check.
- The measurements above stand as the reference if the IDEAM network or API improves.
