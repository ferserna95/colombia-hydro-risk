"""Silver transformations on a local Spark session (needs Java; CI has it)."""

import json
import os
import shutil
import sys
from datetime import date

import pytest

pyspark = pytest.importorskip("pyspark")
if not shutil.which("java"):
    pytest.skip("Java is not installed, so Spark cannot start", allow_module_level=True)

from pyspark.sql import SparkSession  # noqa: E402

from hydro_transforms import ideam_silver, xm_silver  # noqa: E402


@pytest.fixture(scope="module")
def spark():
    # Spark starts Python workers itself; make them use this same interpreter.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
    s = (
        SparkSession.builder.master("local[1]")
        .appName("hydro-tests")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")  # hostnames with "_" break Spark on Windows
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    yield s
    s.stop()


def envelope(metric, entity, unit, extracted_at, items):
    return json.dumps(
        {
            "metric_id": metric,
            "entity": entity,
            "unit": unit,
            "extracted_at": extracted_at,
            "response": {"Items": items},
        }
    )


def bronze(spark, *docs):
    return spark.createDataFrame([(d, f"file_{i}.json") for i, d in enumerate(docs)], "raw string, source_file string")


def test_parse_daily_reads_numbers_and_text_values_and_names_the_system(spark):
    doc = envelope(
        "PorcVoluUtilDiar",
        "Sistema",
        "fraction",
        "2026-12-15T12:00:00+00:00",
        [
            {"Date": "2024-04-18", "DailyEntities": [{"Id": "Sistema", "Value": "0.28564"}]},
            {"Date": "2024-04-19", "DailyEntities": [{"Id": "Sistema", "Value": 0.2871}]},
        ],
    )
    rows = xm_silver.daily_observations(bronze(spark, doc)).orderBy("obs_date").collect()
    assert [(r.obs_date, r.value, r.entity_name) for r in rows] == [
        (date(2024, 4, 18), 0.28564, "SIN"),
        (date(2024, 4, 19), 0.2871, "SIN"),
    ]


def test_latest_extraction_wins_when_xm_revises_a_day(spark):
    item = lambda v: [{"Date": "2024-04-18", "DailyEntities": [{"Id": "Embalse", "Name": "peñol ", "Value": v}]}]  # noqa: E731
    old = envelope("VoluUtilDiarEner", "Embalse", "kWh", "2024-04-19T06:00:00+00:00", item("100"))
    new = envelope("VoluUtilDiarEner", "Embalse", "kWh", "2024-04-25T06:00:00+00:00", item("98"))
    rows = xm_silver.daily_observations(bronze(spark, new, old)).collect()
    assert len(rows) == 1 and rows[0].value == 98.0 and rows[0].entity_name == "PEÑOL"


def test_expectations_catch_an_impossible_reservoir_level(spark):
    doc = envelope(
        "PorcVoluUtilDiar",
        "Sistema",
        "fraction",
        "2026-12-15T12:00:00+00:00",
        [{"Date": "2000-01-01", "DailyEntities": [{"Id": "Sistema", "Value": "1.49144"}]}],
    )
    df = xm_silver.daily_observations(bronze(spark, doc))
    assert df.filter(xm_silver.EXPECTATIONS["warn"]["fraction_in_range"]).count() == 0


def test_reservoir_catalogue_drops_the_duplicates_xm_sends(spark):
    row = {"Values": {"Code": "PENOL", "Name": "Peñol", "HydroRegion": "Antioquia", "Status": "ACTIVO"}}
    doc = json.dumps(
        {
            "metric_id": "ListadoEmbalses",
            "extracted_at": "2026-12-15T12:00:00+00:00",
            "response": {"Items": [{"ListEntities": [row]}, {"ListEntities": [row]}]},
        }
    )
    rows = xm_silver.parse_reservoirs(bronze(spark, doc)).collect()
    assert len(rows) == 1 and rows[0].hydro_region == "ANTIOQUIA" and rows[0].snapshot_date == date(2026, 12, 15)


RAW_COLS = "codigoestacion string, fechaobservacion string, valorobservado string, unidadmedida string"


def test_rain_is_summed_per_day_and_completeness_is_reported(spark):
    raw = spark.createDataFrame(
        [
            ("0026155170", "2024-04-01T10:00:00.000", "1.5", "mm"),
            ("0026155170", "2024-04-01T10:10:00.000", "2.0", "mm"),
            ("0026155170", "2024-04-01T10:10:00.000", "2.0", "mm"),  # duplicate reading
            ("0026155170", "2024-04-02T00:00:00.000", "0", "mm"),
        ],
        RAW_COLS,
    )
    daily = ideam_silver.daily_by_station(ideam_silver.parse_readings(raw, "precipitacion"))
    rows = {r.obs_date: r for r in daily.collect()}
    assert rows[date(2024, 4, 1)].value == 3.5 and rows[date(2024, 4, 1)].n_readings == 2
    assert rows[date(2024, 4, 1)].completeness == pytest.approx(2 / 144)


def test_river_level_is_averaged_not_summed(spark):
    raw = spark.createDataFrame(
        [
            ("0021237010", "2024-04-01T00:00:00.000", "100", "cm"),
            ("0021237010", "2024-04-01T12:00:00.000", "140", "cm"),
        ],
        RAW_COLS,
    )
    (row,) = ideam_silver.daily_by_station(ideam_silver.parse_readings(raw, "nivel_rio")).collect()
    assert (row.value, row.min, row.max) == (120.0, 100.0, 140.0)
