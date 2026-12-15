"""IDEAM: raw station readings (every few minutes) -> one row per station and day.

Daily is the grain the rest of the model uses (XM is daily). Each day also
carries how many readings it had, so a day with half the sensor data missing
is visible instead of looking like a dry day.
"""

from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

# A station that reports every 10 minutes sends 144 readings a day.
EXPECTED_READINGS_PER_DAY = 144

EXPECTATIONS = {
    "drop": {
        "valid_station": "station_code IS NOT NULL",
        "valid_reading": "reading_ts IS NOT NULL AND value IS NOT NULL",
    },
    "warn": {
        "plausible_rain": "variable <> 'precipitacion' OR value BETWEEN 0 AND 200",
    },
}


def parse_readings(raw: DataFrame, variable: str) -> DataFrame:
    """Type the raw CSV columns. ``variable`` is 'precipitacion' or 'nivel_rio'."""
    return raw.select(
        F.trim("codigoestacion").alias("station_code"),
        F.to_timestamp("fechaobservacion").alias("reading_ts"),
        F.col("valorobservado").cast("double").alias("value"),
        F.lit(variable).alias("variable"),
        F.trim("unidadmedida").alias("unit"),
    ).dropDuplicates(["station_code", "reading_ts", "variable"])


def daily_by_station(readings: DataFrame) -> DataFrame:
    """Rain is summed over the day; river level is averaged, with its min and max."""
    is_rain = F.col("variable") == "precipitacion"
    return (
        readings.groupBy("station_code", "variable", "unit", F.to_date("reading_ts").alias("obs_date"))
        .agg(
            F.sum("value").alias("total"),
            F.avg("value").alias("mean"),
            F.min("value").alias("min"),
            F.max("value").alias("max"),
            F.count("*").alias("n_readings"),
        )
        .select(
            "station_code",
            "obs_date",
            "variable",
            "unit",
            F.when(is_rain, F.col("total")).otherwise(F.col("mean")).alias("value"),
            "min",
            "max",
            "n_readings",
            F.least(F.col("n_readings") / F.lit(EXPECTED_READINGS_PER_DAY), F.lit(1.0)).alias("completeness"),
        )
    )


def stations(raw: DataFrame) -> DataFrame:
    """Station dimension: location and basin, taken from the readings themselves."""
    return raw.select(
        F.trim("codigoestacion").alias("station_code"),
        F.upper(F.trim("nombreestacion")).alias("station_name"),
        F.upper(F.trim("departamento")).alias("department"),
        F.upper(F.trim("municipio")).alias("municipality"),
        F.upper(F.trim("zonahidrografica")).alias("hydro_zone"),
        F.col("latitud").cast("double").alias("latitude"),
        F.col("longitud").cast("double").alias("longitude"),
    ).dropDuplicates(["station_code"])
