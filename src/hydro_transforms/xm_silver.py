"""XM: raw API envelopes -> one row per (metric, entity, day).

Bronze keeps each landed file as a JSON string (``raw``) plus its path, because
XM sends ``Value`` sometimes as a number and sometimes as text. Parsing it here
with an explicit schema reads both as text, and the cast to double is explicit.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, StringType, StructField, StructType

ENVELOPE_SCHEMA = StructType(
    [
        StructField("metric_id", StringType()),
        StructField("entity", StringType()),
        StructField("unit", StringType()),
        StructField("extracted_at", StringType()),
        StructField(
            "response",
            StructType(
                [
                    StructField(
                        "Items",
                        ArrayType(
                            StructType(
                                [
                                    StructField("Date", StringType()),
                                    StructField(
                                        "DailyEntities",
                                        ArrayType(
                                            StructType(
                                                [
                                                    StructField("Id", StringType()),
                                                    StructField("Name", StringType()),
                                                    StructField("Value", StringType()),
                                                ]
                                            )
                                        ),
                                    ),
                                ]
                            )
                        ),
                    )
                ]
            ),
        ),
    ]
)

LIST_SCHEMA = StructType(
    [
        StructField("metric_id", StringType()),
        StructField("extracted_at", StringType()),
        StructField(
            "response",
            StructType(
                [
                    StructField(
                        "Items",
                        ArrayType(
                            StructType(
                                [
                                    StructField(
                                        "ListEntities",
                                        ArrayType(
                                            StructType(
                                                [
                                                    StructField(
                                                        "Values",
                                                        StructType(
                                                            [
                                                                StructField("Code", StringType()),
                                                                StructField("Name", StringType()),
                                                                StructField("HydroRegion", StringType()),
                                                                StructField("RiverName", StringType()),
                                                                StructField("Status", StringType()),
                                                            ]
                                                        ),
                                                    )
                                                ]
                                            )
                                        ),
                                    )
                                ]
                            )
                        ),
                    )
                ]
            ),
        ),
    ]
)

SYSTEM_ENTITY = "SIN"  # the API leaves Name empty for system-wide values

# Data quality rules, written once and reused by the pipeline as expectations.
# "warn" rows are kept and counted; "drop" rows never reach Silver.
EXPECTATIONS = {
    "drop": {
        "valid_date": "obs_date IS NOT NULL",
        "valid_value": "value IS NOT NULL",
    },
    "warn": {
        # Same bounds as config/contracts.toml: the system total stays within 0-105%, while a single
        # reservoir can store above its maximum operating level or fall below its technical minimum.
        "fraction_in_range": "unit <> 'fraction' OR value BETWEEN "
        "CASE WHEN entity_type = 'Sistema' THEN 0 ELSE -0.5 END AND "
        "CASE WHEN entity_type = 'Sistema' THEN 1.05 ELSE 1.6 END",
        "non_negative_energy": "unit NOT IN ('kWh', 'm3/s', 'Mm3') OR value >= 0 "
        "OR (metric_id = 'VoluUtilDiarEner' AND entity_type = 'Embalse' AND value >= -5e6)",
    },
}


def parse_daily(bronze: DataFrame) -> DataFrame:
    """Explode raw daily envelopes into typed rows. Input columns: ``raw``, ``source_file``."""
    doc = F.from_json("raw", ENVELOPE_SCHEMA).alias("doc")
    return (
        bronze.select(doc, "source_file")
        .select(
            F.col("doc.metric_id").alias("metric_id"),
            F.col("doc.entity").alias("entity_type"),
            F.col("doc.unit").alias("unit"),
            F.to_timestamp("doc.extracted_at").alias("extracted_at"),
            F.explode("doc.response.Items").alias("item"),
            "source_file",
        )
        .select(
            "metric_id",
            "entity_type",
            "unit",
            "extracted_at",
            "source_file",
            F.to_date("item.Date").alias("obs_date"),
            F.explode("item.DailyEntities").alias("e"),
        )
        .select(
            "metric_id",
            "entity_type",
            F.coalesce(F.upper(F.trim("e.Name")), F.lit(SYSTEM_ENTITY)).alias("entity_name"),
            "obs_date",
            F.col("e.Value").cast("double").alias("value"),
            "unit",
            "extracted_at",
            "source_file",
        )
    )


def latest_per_key(df: DataFrame, keys: list[str], order_col: str = "extracted_at") -> DataFrame:
    """Keep the most recent extraction of each key: XM revises recent days, reruns land again."""
    w = Window.partitionBy(*keys).orderBy(F.col(order_col).desc(), F.col("source_file").desc())
    return df.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")


def daily_observations(bronze: DataFrame) -> DataFrame:
    return latest_per_key(parse_daily(bronze), ["metric_id", "entity_type", "entity_name", "obs_date"])


def parse_reservoirs(bronze_lists: DataFrame) -> DataFrame:
    """Reservoir catalogue snapshots -> one row per (snapshot day, reservoir), duplicates removed.

    Kept per snapshot so the dimension can track changes over time (SCD type 2).
    """
    doc = F.from_json("raw", LIST_SCHEMA).alias("doc")
    return (
        bronze_lists.select(doc)
        .filter(F.col("doc.metric_id") == "ListadoEmbalses")
        .select(
            F.to_date(F.to_timestamp("doc.extracted_at")).alias("snapshot_date"),
            F.explode("doc.response.Items").alias("item"),
        )
        .select("snapshot_date", F.explode("item.ListEntities").alias("le"))
        .select(
            "snapshot_date",
            F.upper(F.trim("le.Values.Code")).alias("reservoir_code"),
            F.upper(F.trim("le.Values.Name")).alias("reservoir_name"),
            F.upper(F.trim("le.Values.HydroRegion")).alias("hydro_region"),
            F.upper(F.trim("le.Values.Status")).alias("status"),
        )
        .dropDuplicates(["snapshot_date", "reservoir_name"])
    )
