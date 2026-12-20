"""NOAA: the latest ONI snapshot -> one row per 3-month season.

NOAA rewrites the whole file every month and may revise recent values, so only the newest snapshot counts.
Parsing is pure Spark (no collect), so it also works inside a pipeline before Bronze has data.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from hydro_ingest.noaa import SEASONS

# NOAA's operational thresholds: five consecutive overlapping seasons at or beyond +/-0.5 make an episode.
EL_NINO, LA_NINA = 0.5, -0.5
ROW = r"^\s*([A-Z]{3})\s+(\d{4})\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$"


def oni(snapshots: DataFrame) -> DataFrame:
    """``snapshots`` has ``raw`` (whole file text) and ``source_file``; files are named by extraction date.

    A file downloaded twice the same day is the same key read twice by Auto Loader, so exactly one row is kept:
    the newest file name, then the newest ingestion.
    """
    order = [F.col("source_file").desc()]
    if "ingested_at" in snapshots.columns:
        order.append(F.col("ingested_at").desc())
    newest = Window.orderBy(*order)
    lines = (
        snapshots.withColumn("_rank", F.row_number().over(newest))
        .filter("_rank = 1")
        .select(F.explode(F.split("raw", r"\r?\n")).alias("line"))
        .filter(F.col("line").rlike(ROW))
    )
    season = F.regexp_extract("line", ROW, 1)
    year = F.regexp_extract("line", ROW, 2).cast("int")
    month = F.array_position(F.array(*[F.lit(s) for s in SEASONS]), season).cast("int")  # centre month, 1-12
    anomaly = F.regexp_extract("line", ROW, 4).cast("double")
    return lines.filter(month > 0).select(
        F.make_date(year, month, F.lit(1)).alias("season_center"),
        season.alias("season"),
        year.alias("year"),
        F.regexp_extract("line", ROW, 3).cast("double").alias("sst_c"),
        anomaly.alias("oni"),
        F.when(anomaly >= EL_NINO, "el_nino").when(anomaly <= LA_NINA, "la_nina").otherwise("neutral").alias("phase"),
    )
