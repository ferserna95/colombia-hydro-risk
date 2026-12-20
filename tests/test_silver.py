"""Silver transformations on a local Spark session (needs Java; CI has it)."""

import json
import os
import shutil
import sys
from datetime import date, datetime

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


def simem_doc(dataset, extracted_at, records):
    return json.dumps({"dataset": dataset, "extracted_at": extracted_at, "result": {"records": records}})


def test_simem_reservoirs_cast_fields_and_keep_latest_extraction(spark):
    from hydro_transforms import simem_silver

    rec = {
        "Fecha": "2024-04-30",
        "CodigoEmbalse": " porce2 ",
        "RegionHidrologica": "Antioquia",
        "VolumenUtilDiarioEnergia": 51916300.0,
        "CapacidadUtilEnergia": 1.0e8,
        "MinimoOperativoSuperior": 56000000.0,
    }
    revised = {**rec, "VolumenUtilDiarioEnergia": 52000000.0}
    other = {**rec, "Fecha": "2024-04-29"}
    df = simem_silver.reservoirs(
        bronze(
            spark,
            simem_doc("reservas_hidraulicas", "2024-05-01T00:00:00+00:00", [rec, other]),
            simem_doc("reservas_hidraulicas", "2024-05-02T00:00:00+00:00", [revised]),
            simem_doc("aportes_energia", "2024-05-02T00:00:00+00:00", [{"Fecha": "2024-04-30"}]),
        )
    )
    rows = {r["obs_date"]: r for r in df.collect()}
    assert set(rows) == {date(2024, 4, 29), date(2024, 4, 30)}
    latest = rows[date(2024, 4, 30)]
    assert latest["reservoir_code"] == "PORCE2" and latest["hydro_region"] == "ANTIOQUIA"
    assert latest["usable_kwh"] == 52000000.0 and latest["min_operating_upper_kwh"] == 56000000.0
    assert latest["spill_kwh"] is None


def test_simem_spot_price_keeps_every_settlement_version(spark):
    from hydro_transforms import simem_silver

    recs = [
        {"CodigoVariable": "PB_Nal", "FechaHora": "2024-04-01 13:00:00", "Version": "TX1", "Valor": 900.5},
        {"CodigoVariable": "PB_Nal", "FechaHora": "2024-04-01 13:00:00", "Version": "TX2", "Valor": "905.1"},
    ]
    df = simem_silver.spot_price(bronze(spark, simem_doc("precio_bolsa_horario", "2024-04-02T00:00:00Z", recs)))
    got = sorted((r["version"], r["price_cop_kwh"]) for r in df.collect())
    assert got == [("TX1", 900.5), ("TX2", 905.1)]


def test_oni_uses_the_newest_snapshot_and_labels_phases(spark):
    from hydro_transforms import noaa_silver

    old = " SEAS  YR   TOTAL   ANOM\n  SON 2026  29.00   1.00\n"
    new = " SEAS  YR   TOTAL   ANOM\n  ASO 2026  28.50  -0.70\n  SON 2026  29.90   2.73\n"
    snaps = spark.createDataFrame(
        [(old, "noaa/oni/2026-11-10.txt"), (new, "noaa/oni/2026-12-15.txt")], "raw string, source_file string"
    )
    rows = {r["season"]: r for r in noaa_silver.oni(snaps).collect()}
    assert rows["SON"]["oni"] == 2.73 and rows["SON"]["phase"] == "el_nino"
    assert rows["ASO"]["phase"] == "la_nina" and rows["SON"]["season_center"] == date(2026, 10, 1)


def test_oni_keeps_one_copy_when_the_same_file_is_ingested_twice(spark):
    from hydro_transforms import noaa_silver

    first = " SEAS  YR   TOTAL   ANOM\n  SON 2026  29.00   1.00\n"
    again = " SEAS  YR   TOTAL   ANOM\n  SON 2026  29.10   1.10\n"
    snaps = spark.createDataFrame(
        [
            (first, "noaa/oni/2026-12-20.txt", datetime(2026, 12, 20, 12, 4)),
            (again, "noaa/oni/2026-12-20.txt", datetime(2026, 12, 20, 18, 28)),
        ],
        "raw string, source_file string, ingested_at timestamp",
    )
    rows = noaa_silver.oni(snaps).collect()
    assert len(rows) == 1 and rows[0]["oni"] == 1.10
