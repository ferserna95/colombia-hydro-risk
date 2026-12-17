import json
import urllib.parse
from datetime import UTC, date, datetime

import pytest

from hydro_ingest import simem, sinks

RES = simem.BY_NAME["reservas_hidraulicas"]
RANGE_ERROR = "Error: Esta realizando una consulta con rangos de fechas que superan un mes de diferencia"


class FakeSimem:
    def __init__(self, body=None):
        self.urls, self.body = [], body

    def __call__(self, method, url, body, headers):
        self.urls.append(url)
        if self.body is not None:
            return self.body.encode()
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        records = [{"Fecha": q["startdate"][0], "CodigoEmbalse": "PORCE2", "VolumenUtilDiarioEnergia": 51916300.0}]
        return json.dumps({"success": True, "result": {"name": "x", "metadata": {}, "records": records}}).encode()


def params(url):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}


def test_requests_stay_within_one_calendar_month(tmp_path):
    fake = FakeSimem()
    stats = simem.extract([RES], sinks.LocalSink(tmp_path), date(2024, 3, 15), date(2024, 5, 2), transport=fake)
    assert stats.files == 3
    assert [(params(u)["startdate"], params(u)["enddate"]) for u in fake.urls] == [
        ("2024-03-01", "2024-03-31"),  # widened to the whole month: one file per month
        ("2024-04-01", "2024-04-30"),
        ("2024-05-01", "2024-05-02"),
    ]
    assert all(params(u)["datasetId"] == "c51127" for u in fake.urls)


def test_raw_file_keeps_the_response_and_request(tmp_path):
    simem.extract(
        [RES],
        sinks.LocalSink(tmp_path),
        date(2024, 4, 1),
        date(2024, 4, 30),
        now=lambda: datetime(2026, 12, 15, tzinfo=UTC),
        transport=FakeSimem(),
    )
    doc = json.loads((tmp_path / "simem/reservas_hidraulicas/2024/2024-04.json").read_text())
    assert doc["dataset_id"] == "c51127" and doc["record_count"] == 1
    assert doc["request"] == {"startdate": "2024-04-01", "enddate": "2024-04-30"}
    assert doc["result"]["records"][0]["CodigoEmbalse"] == "PORCE2"


def test_an_error_inside_a_200_response_is_raised_not_saved(tmp_path):
    fake = FakeSimem(json.dumps({"success": None, "message": RANGE_ERROR}))
    with pytest.raises(simem.SimemError, match="superan un mes"):
        simem.extract([RES], sinks.LocalSink(tmp_path), date(2024, 4, 1), date(2024, 4, 30), transport=fake)
    assert not list(tmp_path.rglob("*.json"))


def test_nothing_is_requested_before_simem_history_starts(tmp_path):
    fake = FakeSimem()
    simem.extract([RES], sinks.LocalSink(tmp_path), date(2012, 11, 1), date(2013, 1, 31), transport=fake)
    assert [params(u)["startdate"] for u in fake.urls] == ["2013-01-01"]


def test_skip_existing_resumes(tmp_path):
    sink = sinks.LocalSink(tmp_path)
    simem.extract([RES], sink, date(2024, 4, 1), date(2024, 4, 30), transport=FakeSimem())
    fake = FakeSimem()
    stats = simem.extract([RES], sink, date(2024, 4, 1), date(2024, 5, 31), skip_existing=True, transport=fake)
    assert stats.skipped == 1 and stats.files == 1 and len(fake.urls) == 1
