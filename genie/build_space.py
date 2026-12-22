# ruff: noqa: E501  (long SQL and description strings read better unbroken)
"""Builds the serialized Genie space for the Gold layer (fixed ids so re-runs are stable).

Usage: python genie/build_space.py <catalog>  -> prints the serialized_space JSON.
"""

import json
import sys

C = sys.argv[1] if len(sys.argv) > 1 else "hydro"
T = {n: f"{C}.gold.{n}" for n in ["dim_reservoir", "fct_hydro_risk_daily", "fct_reservoir_daily", "fct_system_daily"]}


def i(prefix, n):
    return f"{prefix}{n:031d}"


def cols(*specs):
    out = []
    for name, desc, *syn in specs:
        c = {"column_name": name, "description": [desc]}
        if syn and syn[0]:
            c["synonyms"] = syn[0]
        if len(syn) > 1 and syn[1]:
            c["enable_format_assistance"] = True
            c["enable_entity_matching"] = True
        out.append(c)
    return sorted(out, key=lambda c: c["column_name"])


tables = [
    {
        "identifier": T["dim_reservoir"],
        "column_configs": cols(
            ("reservoir_code", "XM reservoir code; joins to fct_reservoir_daily.reservoir_code."),
            (
                "reservoir_name",
                "Reservoir name in upper case, e.g. PENOL, MUNA, PORCE III.",
                ["reservoir", "embalse"],
                True,
            ),
            (
                "hydro_region",
                "XM hydrological region: ANTIOQUIA, CALDAS, CARIBE, CENTRO, ORIENTE, VALLE.",
                ["region", "region hidrologica"],
                True,
            ),
            ("is_current", "True for the current version of the reservoir (SCD type 2)."),
        ),
    },
    {
        "identifier": T["fct_hydro_risk_daily"],
        "column_configs": cols(
            (
                "risk_level",
                "Daily risk: normal, elevated, high or critical (lower case).",
                ["risk", "riesgo", "nivel de riesgo"],
                True,
            ),
            ("risk_drivers", "Comma-separated reasons that triggered the risk level."),
            (
                "level_fraction",
                "National useful storage as a fraction of capacity (0-1).",
                ["storage", "almacenamiento", "nivel del embalse"],
            ),
            (
                "level_percentile_for_day",
                "Where today's storage ranks among earlier years on the same calendar day (0-1).",
            ),
            (
                "inflow_ratio_30d",
                "Inflows of the last 30 days over the historical mean (1 = normal).",
                ["aportes", "inflows"],
            ),
            (
                "oni",
                "NOAA Oceanic Nino Index in degrees C; >= 0.5 El Nino, <= -0.5 La Nina.",
                ["ENSO", "El Nino index"],
            ),
            ("spot_to_scarcity_ratio", "Daily average spot price divided by the scarcity price."),
        ),
    },
    {
        "identifier": T["fct_reservoir_daily"],
        "column_configs": cols(
            ("reservoir_name", "Reservoir name in upper case.", ["reservoir", "embalse"], True),
            ("hydro_region", "Hydrological region in upper case.", ["region"], True),
            (
                "level_fraction",
                "Reservoir useful storage over useful capacity (0-1); can exceed 1 after heavy inflows.",
                ["storage", "nivel"],
            ),
            ("usable_gwh", "Useful stored energy, GWh."),
            ("capacity_gwh", "Useful storage capacity, GWh."),
            ("spill_gwh", "Energy spilled that day, GWh.", ["vertimientos", "spills"]),
            ("mos_gwh", "SIMEM operating minimum; not comparable with storage, do not use for below-minimum analysis."),
            ("moi_gwh", "SIMEM technical minimum; not comparable with storage, do not use for below-minimum analysis."),
        ),
    },
    {
        "identifier": T["fct_system_daily"],
        "column_configs": cols(
            (
                "level_fraction",
                "National useful storage as a fraction of capacity (0-1).",
                ["storage", "almacenamiento", "nivel"],
            ),
            (
                "level_is_suspect",
                "True on days where the national level is above 105% or covers only part of the system; exclude them.",
            ),
            ("inflow_gwh", "Daily national inflows, GWh.", ["aportes"]),
            ("inflow_hist_gwh", "Historical mean inflows for that day, GWh."),
            ("inflow_ratio_30d", "Last-30-day inflows over the historical mean (1 = normal)."),
            ("demand_gwh", "National electricity demand, GWh.", ["demanda"]),
            (
                "spot_price_avg_cop_kwh",
                "Daily average national spot price (precio de bolsa), COP/kWh.",
                ["spot price", "precio de bolsa"],
            ),
            ("spot_price_max_cop_kwh", "Highest hourly spot price of the day, COP/kWh."),
            ("scarcity_price_cop_kwh", "Regulatory scarcity price for the month, COP/kWh.", ["precio de escasez"]),
            ("oni", "NOAA Oceanic Nino Index, degrees C.", ["ENSO"]),
            ("enso_phase", "el_nino, la_nina or neutral.", ["fase ENSO"], True),
        ),
    },
]

instructions = [
    "Data: Colombia's power system, daily, from XM and SIMEM (2000 onward; prices from 2013) and NOAA ONI.",
    "Storage values are fractions 0-1: show them as percentages. Prices are COP/kWh, energy is GWh.",
    "For national questions use fct_system_daily and always add WHERE NOT level_is_suspect.",
    "'Today' or 'latest' means the most recent obs_date in the table, not current_date().",
    "Risk levels come from fct_hydro_risk_daily: critical if storage < 30% (or spot >= scarcity with storage < 40%); "
    "high if storage < 40%, spot >= scarcity, percentile < 5%, or El Nino with 30-day inflows < 80%; "
    "elevated if storage < 55%, percentile < 15%, ONI >= 0.5 or inflows < 90%.",
    "These risk levels are a transparent project indicator, not an official XM or CREG figure; say so when reporting them.",
    "Lowest or highest values: use min(x)/max(x) and min_by(obs_date, x)/max_by(obs_date, x) for the date; "
    "an ENSO episode is a run of consecutive days with the same enso_phase.",
    "Reservoir names are upper case; match them case-insensitively. Do not compare storage with mos_gwh or moi_gwh.",
]

examples = [
    (
        "What is the national storage on the latest day and a year earlier?",
        f"SELECT t.obs_date, t.level_fraction, y.level_fraction AS level_year_ago FROM {T['fct_system_daily']} t "
        f"LEFT JOIN {T['fct_system_daily']} y ON y.obs_date = add_months(t.obs_date, -12) "
        f"WHERE t.obs_date = (SELECT max(obs_date) FROM {T['fct_system_daily']} WHERE NOT level_is_suspect)",
    ),
    (
        "Which reservoirs are below 40% of capacity on the latest day?",
        f"SELECT reservoir_name, hydro_region, level_fraction FROM {T['fct_reservoir_daily']} "
        f"WHERE obs_date = (SELECT max(obs_date) FROM {T['fct_reservoir_daily']}) AND capacity_gwh > 0 AND level_fraction < 0.4 "
        f"ORDER BY level_fraction",
    ),
    (
        "How many days per year was the risk high or critical?",
        f"SELECT year(obs_date) AS year, count_if(risk_level IN ('high', 'critical')) AS high_or_critical_days, count(*) AS rated_days "
        f"FROM {T['fct_hydro_risk_daily']} GROUP BY year(obs_date) ORDER BY year",
    ),
    (
        "Monthly average spot price versus scarcity price in 2024",
        f"SELECT date_trunc('MONTH', obs_date) AS month, avg(spot_price_avg_cop_kwh) AS spot_cop_kwh, avg(scarcity_price_cop_kwh) AS scarcity_cop_kwh "
        f"FROM {T['fct_system_daily']} WHERE year(obs_date) = 2024 GROUP BY 1 ORDER BY 1",
    ),
    (
        "Lowest national storage in each El Nino episode",
        f"WITH d AS (SELECT obs_date, level_fraction, enso_phase = 'el_nino' AS is_nino FROM {T['fct_system_daily']} "
        f"WHERE NOT level_is_suspect AND enso_phase IS NOT NULL), "
        f"g AS (SELECT *, sum(CASE WHEN is_nino THEN 0 ELSE 1 END) OVER (ORDER BY obs_date) AS grp FROM d) "
        f"SELECT min(obs_date) AS episode_start, max(obs_date) AS episode_end, min(level_fraction) AS lowest_storage, "
        f"min_by(obs_date, level_fraction) AS lowest_storage_date FROM g WHERE is_nino GROUP BY grp HAVING count(*) >= 60 "
        f"ORDER BY episode_start",
    ),
]

samples = [
    "What is the national reservoir storage today and how does it compare with a year ago?",
    "Which reservoirs are below 40% of capacity right now?",
    "How many days per year was the risk high or critical?",
    "Average spot price versus scarcity price by month in 2024",
    "How low did storage get during each El Niño since 2000?",
]

space = {
    "version": 2,
    "config": {"sample_questions": [{"id": i("1", n + 1), "question": [q]} for n, q in enumerate(samples)]},
    "data_sources": {"tables": sorted(tables, key=lambda t: t["identifier"])},
    "instructions": {
        "text_instructions": [{"id": i("3", 1), "content": instructions}],
        "example_question_sqls": [
            {"id": i("2", n + 1), "question": [q], "sql": [s]} for n, (q, s) in enumerate(examples)
        ],
        "join_specs": [
            {
                "id": i("4", 1),
                "left": {"identifier": T["fct_reservoir_daily"], "alias": "fct_reservoir_daily"},
                "right": {"identifier": T["dim_reservoir"], "alias": "dim_reservoir"},
                "sql": [
                    "`fct_reservoir_daily`.`reservoir_code` = `dim_reservoir`.`reservoir_code` AND `dim_reservoir`.`is_current`",
                    "--rt=FROM_RELATIONSHIP_TYPE_MANY_TO_ONE--",
                ],
            }
        ],
    },
}

if __name__ == "__main__":
    print(json.dumps(space))
