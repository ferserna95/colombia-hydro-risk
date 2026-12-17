"""Lakeflow Declarative Pipeline: raw volume -> Bronze (Auto Loader) -> Silver.

Bronze keeps every landed file as one row (whole text plus file path), so a parsing fix only needs a Silver
refresh. Silver reuses the tested functions in ``hydro_transforms``:

* ``silver.xm_daily``: AUTO CDC (SCD type 1) keyed by metric, entity and day; the newest extraction wins.
* the rest are materialized views, recomputed from Bronze on each update.

Expectations: "drop" rules remove rows that cannot be read; "warn" rules keep rows and count them.
"""

from __future__ import annotations

from pyspark import pipelines as dp
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from hydro_transforms import ideam_silver, noaa_silver, simem_silver, xm_silver

_active = SparkSession.getActiveSession()
assert _active is not None, "runs inside a Lakeflow pipeline"
spark: SparkSession = _active
CATALOG = spark.conf.get("hydro.catalog", "hydro")
LANDING = spark.conf.get("hydro.landing", f"/Volumes/{CATALOG}/raw/landing")
BRONZE, SILVER = f"{CATALOG}.bronze", f"{CATALOG}.silver"


def _whole_files(subdir: str, glob: str) -> DataFrame:
    """Auto Loader over one source folder: one row per file. Overwritten month files are read again."""
    return (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "text")
        .option("wholetext", "true")
        .option("cloudFiles.allowOverwrites", "true")
        .option("pathGlobFilter", glob)
        .option("recursiveFileLookup", "true")
        .load(f"{LANDING}/{subdir}")
        .select(
            F.col("value").alias("raw"),
            F.col("_metadata.file_path").alias("source_file"),
            F.col("_metadata.file_modification_time").alias("file_modified_at"),
            F.current_timestamp().alias("ingested_at"),
        )
    )


# ---------------------------------------------------------------- Bronze


@dp.table(name=f"{BRONZE}.xm_raw", comment="XM API envelopes, one row per landed file (daily metrics and lists)")
def xm_raw() -> DataFrame:
    return _whole_files("xm", "*.json")


@dp.table(name=f"{BRONZE}.simem_raw", comment="SIMEM envelopes, one row per landed month file")
def simem_raw() -> DataFrame:
    return _whole_files("simem", "*.json")


@dp.table(name=f"{BRONZE}.noaa_oni_raw", comment="NOAA ONI snapshots, one row per monthly download")
def noaa_oni_raw() -> DataFrame:
    return _whole_files("noaa/oni", "*.txt")


@dp.table(name=f"{BRONZE}.ideam_raw", comment="IDEAM station readings (rain, river level), one row per reading")
def ideam_raw() -> DataFrame:
    return (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "csv")
        .option("header", "true")
        .option("cloudFiles.inferColumnTypes", "false")
        .option("cloudFiles.allowOverwrites", "true")
        .option("pathGlobFilter", "*.csv.gz")
        .option("recursiveFileLookup", "true")
        .load(f"{LANDING}/ideam")
        .withColumn("source_file", F.col("_metadata.file_path"))
        .withColumn("dataset", F.regexp_extract("source_file", r"/ideam/([^/]+)/", 1))
        .withColumn("ingested_at", F.current_timestamp())
    )


# ---------------------------------------------------------------- Silver: XM


@dp.temporary_view(name="xm_daily_updates")
@dp.expect_all_or_drop(xm_silver.EXPECTATIONS["drop"])
def xm_daily_updates() -> DataFrame:
    return xm_silver.parse_daily(spark.readStream.table(f"{BRONZE}.xm_raw"))


dp.create_streaming_table(
    name=f"{SILVER}.xm_daily",
    comment="One row per XM metric, entity and day (latest extraction). value: fraction, kWh, m3/s or Mm3 (unit).",
    expect_all=xm_silver.EXPECTATIONS["warn"],
)

dp.create_auto_cdc_flow(
    target=f"{SILVER}.xm_daily",
    source="xm_daily_updates",
    keys=["metric_id", "entity_type", "entity_name", "obs_date"],
    sequence_by=F.struct("extracted_at", "source_file"),
    stored_as_scd_type=1,
)


@dp.materialized_view(name=f"{SILVER}.xm_reservoirs", comment="Reservoir catalogue per XM snapshot (for SCD2 in Gold)")
def xm_reservoirs() -> DataFrame:
    return xm_silver.parse_reservoirs(spark.read.table(f"{BRONZE}.xm_raw"))


# ---------------------------------------------------------------- Silver: SIMEM


@dp.materialized_view(
    name=f"{SILVER}.simem_reservoirs",
    comment="Daily usable energy, capacity, spills and operating minimums per reservoir (kWh), 2013+",
)
@dp.expect_all_or_drop(simem_silver.EXPECTATIONS["reservoirs"]["drop"])
@dp.expect_all(simem_silver.EXPECTATIONS["reservoirs"]["warn"])
def simem_reservoirs() -> DataFrame:
    return simem_silver.reservoirs(spark.read.table(f"{BRONZE}.simem_raw"))


@dp.materialized_view(
    name=f"{SILVER}.simem_spot_price",
    comment="Hourly spot price (COP/kWh) per variable and settlement version, 2013+",
)
@dp.expect_all_or_drop(simem_silver.EXPECTATIONS["spot_price"]["drop"])
@dp.expect_all(simem_silver.EXPECTATIONS["spot_price"]["warn"])
def simem_spot_price() -> DataFrame:
    return simem_silver.spot_price(spark.read.table(f"{BRONZE}.simem_raw"))


@dp.materialized_view(name=f"{SILVER}.simem_scarcity_price", comment="Monthly scarcity price (COP/kWh), 2013+")
@dp.expect_all_or_drop(simem_silver.EXPECTATIONS["scarcity_price"]["drop"])
def simem_scarcity_price() -> DataFrame:
    return simem_silver.scarcity_price(spark.read.table(f"{BRONZE}.simem_raw"))


# ---------------------------------------------------------------- Silver: IDEAM and NOAA


@dp.temporary_view(name="ideam_readings")
@dp.expect_all_or_drop(ideam_silver.EXPECTATIONS["drop"])
@dp.expect_all(ideam_silver.EXPECTATIONS["warn"])
def ideam_readings() -> DataFrame:
    raw = spark.read.table(f"{BRONZE}.ideam_raw")
    rain, level = (
        ideam_silver.parse_readings(raw.filter(F.col("dataset") == v), v) for v in ("precipitacion", "nivel_rio")
    )
    return rain.unionByName(level)


@dp.materialized_view(
    name=f"{SILVER}.ideam_daily",
    comment="Daily rain total or mean river level per station, with reading counts and completeness",
)
def ideam_daily() -> DataFrame:
    return ideam_silver.daily_by_station(spark.read.table("ideam_readings"))


@dp.materialized_view(name=f"{SILVER}.ideam_stations", comment="IDEAM stations: location, department and basin")
def ideam_stations() -> DataFrame:
    return ideam_silver.stations(spark.read.table(f"{BRONZE}.ideam_raw"))


@dp.materialized_view(name=f"{SILVER}.oni", comment="Oceanic Nino Index per season from the latest NOAA snapshot")
def oni() -> DataFrame:
    return noaa_silver.oni(spark.read.table(f"{BRONZE}.noaa_oni_raw"))
