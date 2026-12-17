"""SIMEM: raw monthly envelopes -> typed tables for reservoirs, spot price and scarcity price.

Each SIMEM dataset has its own columns, so records are parsed as string maps and each table picks and casts
the fields it needs. Re-downloaded months land again; the latest extraction of each key wins.
"""

from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, MapType, StringType, StructField, StructType

from hydro_transforms.xm_silver import latest_per_key

ENVELOPE_SCHEMA = StructType(
    [
        StructField("dataset", StringType()),
        StructField("extracted_at", StringType()),
        StructField(
            "result",
            StructType([StructField("records", ArrayType(MapType(StringType(), StringType())))]),
        ),
    ]
)

EXPECTATIONS = {
    "reservoirs": {
        "drop": {"valid_key": "obs_date IS NOT NULL AND reservoir_code IS NOT NULL"},
        # Usable volume can be negative below the technical minimum (ADR 0006).
        "warn": {
            "plausible_usable": "usable_kwh IS NULL OR usable_kwh >= -5e6",
            "capacity_positive": "capacity_kwh > 0",
        },
    },
    "spot_price": {
        "drop": {"valid_key": "price_ts IS NOT NULL AND variable IS NOT NULL AND version IS NOT NULL"},
        "warn": {"plausible_price": "price_cop_kwh BETWEEN 0 AND 10000"},
    },
    "scarcity_price": {
        "drop": {"valid_key": "month IS NOT NULL AND variable IS NOT NULL AND price_cop_kwh IS NOT NULL"},
        "warn": {},
    },
}


def records(bronze: DataFrame, dataset: str) -> DataFrame:
    """One row per SIMEM record of ``dataset``: the record map ``r``, plus extraction time and source file."""
    doc = F.from_json("raw", ENVELOPE_SCHEMA).alias("doc")
    return (
        bronze.select(doc, "source_file")
        .filter(F.col("doc.dataset") == dataset)
        .select(
            F.to_timestamp("doc.extracted_at").alias("extracted_at"),
            "source_file",
            F.explode("doc.result.records").alias("r"),
        )
    )


def _num(key: str) -> F.Column:
    return F.col("r").getItem(key).cast("double")


def _text(key: str) -> F.Column:
    return F.upper(F.trim(F.col("r").getItem(key)))


def reservoirs(bronze: DataFrame) -> DataFrame:
    """Daily state of each reservoir against its operating minimums (energy in kWh)."""
    rows = records(bronze, "reservas_hidraulicas").select(
        F.to_date(F.col("r").getItem("Fecha")).alias("obs_date"),
        _text("CodigoEmbalse").alias("reservoir_code"),
        _text("RegionHidrologica").alias("hydro_region"),
        _num("VolumenUtilDiarioEnergia").alias("usable_kwh"),
        _num("CapacidadUtilEnergia").alias("capacity_kwh"),
        _num("VolumenTotalEnergia").alias("total_kwh"),
        _num("VertimientosEnergia").alias("spill_kwh"),
        _num("MinimoOperativoSuperior").alias("min_operating_upper_kwh"),
        _num("MinimoOperativoInferior").alias("min_operating_lower_kwh"),
        "extracted_at",
        "source_file",
    )
    return latest_per_key(rows, ["obs_date", "reservoir_code"]).drop("source_file")


def spot_price(bronze: DataFrame) -> DataFrame:
    """Hourly spot price per variable (PB_Nal, PB_Int, PB_Tie) and settlement version (TX1, TX2, TXR...)."""
    rows = records(bronze, "precio_bolsa_horario").select(
        F.to_timestamp(F.col("r").getItem("FechaHora")).alias("price_ts"),
        F.trim(F.col("r").getItem("CodigoVariable")).alias("variable"),
        F.trim(F.col("r").getItem("Version")).alias("version"),
        _num("Valor").alias("price_cop_kwh"),
        F.trim(F.col("r").getItem("UnidadMedida")).alias("unit"),
        "extracted_at",
        "source_file",
    )
    return latest_per_key(rows, ["price_ts", "variable", "version"]).drop("source_file")


def scarcity_price(bronze: DataFrame) -> DataFrame:
    """Monthly scarcity price: the regulatory ceiling the spot price is compared against."""
    rows = records(bronze, "precio_escasez").select(
        F.to_date(F.col("r").getItem("Fecha")).alias("month"),
        F.trim(F.col("r").getItem("CodigoVariable")).alias("variable"),
        _num("Valor").alias("price_cop_kwh"),
        "extracted_at",
        "source_file",
    )
    return latest_per_key(rows, ["month", "variable"]).drop("source_file")
