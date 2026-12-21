"""The dbt seed that labels expectations (ADR 0018) must match the definitions the pipeline uses."""

import csv
from pathlib import Path

import pytest

pytest.importorskip("pyspark")

from hydro_transforms import ideam_silver, simem_silver, xm_silver  # noqa: E402

SEED = Path(__file__).resolve().parents[1] / "transform" / "seeds" / "expectation_rules.csv"
TABLES = {
    "silver.xm_daily": xm_silver.EXPECTATIONS,
    "silver.simem_reservoirs": simem_silver.EXPECTATIONS["reservoirs"],
    "silver.simem_spot_price": simem_silver.EXPECTATIONS["spot_price"],
    "silver.simem_scarcity_price": simem_silver.EXPECTATIONS["scarcity_price"],
    "silver.ideam_daily": ideam_silver.EXPECTATIONS,
}


def test_seed_matches_pipeline_expectations():
    with SEED.open(encoding="utf-8") as f:
        seed = {(r["table_name"], r["expectation"]): (r["action"], r["rule"]) for r in csv.DictReader(f)}
    code = {
        (table, name): (action, rule)
        for table, exp in TABLES.items()
        for action in ("drop", "warn")
        for name, rule in exp.get(action, {}).items()
    }
    assert seed == code
