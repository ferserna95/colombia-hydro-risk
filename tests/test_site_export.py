"""The public dashboard export: parsing, packing and the checks that stop a bad page (ADR 0019)."""

import copy

import pytest

from hydro_site import export

GOOD = {
    "now": [{"as_of": "2026-12-20", "risk_level": "high", "level": 0.7276}],
    "history": [{"day": "2026-12-17", "level": 0.734}, {"day": "2026-12-20", "level": 0.7276}],
    "prices": [{"month": "2026-12-01", "spot": 990.0}],
    "reservoirs": [{"name": "Guavio", "level": 0.8}],
    "forecast": [{"as_of": "2026-12-20", "day": "2026-12-27", "p10": 0.70, "p50": 0.71, "p90": 0.73}],
    "skill": [{"horizon_days": 7}],
    "reasons": [{"input": "Season"}],
    "sources": [{"source": "XM"}],
}


def fake_query(tables):
    by_sql = {sql: tables[name] for name, sql in export.QUERIES.items()}
    return by_sql.__getitem__


def built(**changes):
    return export.build(fake_query({**copy.deepcopy(GOOD), **changes}))


def test_parse_rows_converts_only_numeric_columns():
    columns = [{"name": "day", "type_name": "DATE"}, {"name": "level", "type_name": "DOUBLE"}]
    assert export.parse_rows(columns, [["2026-12-20", "0.5"], ["2026-12-21", None]]) == [
        {"day": "2026-12-20", "level": 0.5},
        {"day": "2026-12-21", "level": None},
    ]


def test_history_keeps_one_slot_per_calendar_day():
    data = built()
    assert data["history"] == {"start": "2026-12-17", "levels": [0.734, None, None, 0.7276]}
    assert data["lowest"] == {"day": "2026-12-20", "level": 0.7276}


def test_good_data_passes():
    assert export.check(built()) == []


def test_an_empty_section_stops_the_export():
    with pytest.raises(export.ExportError, match="reservoirs"):
        built(reservoirs=[])


@pytest.mark.parametrize(
    ("section", "change", "reason"),
    [
        ("now", {"level": 7.2}, "outside"),
        ("now", {"risk_level": None}, "unknown risk level"),
        ("forecast", {"p10": 0.9}, "out of order"),
        ("forecast", {"as_of": "2026-12-10"}, "forecast made on"),
    ],
)
def test_bad_data_is_not_published(section, change, reason):
    problems = export.check(built(**{section: [{**GOOD[section][0], **change}]}))
    assert len(problems) == 1 and reason in problems[0]


def test_query_reads_every_chunk(monkeypatch):
    first = {
        "statement_id": "1",
        "status": {"state": "PENDING"},
    }
    done = {
        "status": {"state": "SUCCEEDED"},
        "manifest": {"schema": {"columns": [{"name": "n", "type_name": "INT"}]}},
        "result": {"data_array": [["1"]], "next_chunk_internal_link": "/next"},
    }
    monkeypatch.setattr(export, "request", lambda *a, **k: export.json.dumps(first).encode())
    monkeypatch.setattr(export, "get_json", lambda url, **k: {"data_array": [["2"]]} if url.endswith("/next") else done)
    monkeypatch.setattr(export.time, "sleep", lambda s: None)
    assert export.warehouse_query("https://h/", "t", "w", "c", "s")("SELECT 1") == [{"n": 1.0}, {"n": 2.0}]
