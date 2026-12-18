import http.client as http_client
import json
import urllib.error
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from hydro_ingest import http, sinks, xm

CONFIG = Path(__file__).resolve().parents[1] / "config" / "xm_metrics.json"
FIXED_NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


class FakeXM:
    """Answers like the XM API: one item per day in the requested window."""

    def __init__(self):
        self.calls = []

    def __call__(self, method, url, body, headers):
        req = json.loads(body)
        self.calls.append((url, req))
        if url.endswith("/lists"):
            return json.dumps(
                {"Items": [{"Date": "2026-12-15", "ListEntities": [{"Values": {"Code": "PENOL"}}]}]}
            ).encode()
        start, end = date.fromisoformat(req["StartDate"]), date.fromisoformat(req["EndDate"])
        days = (end - start).days + 1
        items = [
            {"Date": f"{start.year}-{start.month:02d}-{start.day + i:02d}", "DailyEntities": []} for i in range(days)
        ]
        return json.dumps({"Items": items}).encode()


def test_windows_never_exceed_the_api_limit_and_cover_every_day():
    ws = list(xm.windows(date(2000, 1, 1), date(2026, 12, 14)))
    assert all((e - s).days + 1 <= xm.MAX_DAYS_PER_CALL for s, e in ws)
    assert ws[0][0] == date(2000, 1, 1) and ws[-1][1] == date(2026, 12, 14)
    assert all(ws[i][1].toordinal() + 1 == ws[i + 1][0].toordinal() for i in range(len(ws) - 1))


def test_windows_follow_calendar_months_so_reruns_hit_the_same_files():
    assert list(xm.windows(date(2024, 1, 20), date(2024, 3, 5))) == [
        (date(2024, 1, 20), date(2024, 1, 31)),
        (date(2024, 2, 1), date(2024, 2, 29)),
        (date(2024, 3, 1), date(2024, 3, 5)),
    ]


def test_windows_reject_an_inverted_range():
    with pytest.raises(ValueError):
        list(xm.windows(date(2024, 2, 1), date(2024, 1, 1)))


def test_config_lists_only_metrics_the_api_offers_daily():
    daily, lists = xm.load_config(CONFIG)
    assert len(daily) >= 10 and {m.metric_id for m in lists} == {"ListadoEmbalses", "ListadoRios"}
    assert len({(m.metric_id, m.entity) for m in daily}) == len(daily), "duplicated metric/entity"


def test_extract_writes_one_enveloped_file_per_window(tmp_path):
    fake = FakeXM()
    metric = xm.Metric("PorcVoluUtilDiar", "Sistema", "fraction")
    stats = xm.extract(
        [metric],
        [],
        sinks.LocalSink(tmp_path),
        date(2024, 1, 1),
        date(2024, 2, 10),
        now=lambda: FIXED_NOW,
        transport=fake,
    )
    assert stats.files == 2 and stats.items == 41
    doc = json.loads((tmp_path / "xm/PorcVoluUtilDiar/Sistema/2024/2024-02.json").read_text())
    assert doc["request"] == {
        "MetricId": "PorcVoluUtilDiar",
        "StartDate": "2024-02-01",
        "EndDate": "2024-02-10",
        "Entity": "Sistema",
    }
    assert doc["item_count"] == 10 and doc["extracted_at"] == FIXED_NOW.isoformat()
    assert doc["response"]["Items"][0]["Date"] == "2024-02-01"


def test_daily_runs_overwrite_the_month_file_instead_of_adding_new_ones(tmp_path):
    metric = xm.Metric("AporEner", "Sistema")
    sink = sinks.LocalSink(tmp_path)
    for end in (date(2024, 3, 14), date(2024, 3, 15), date(2024, 3, 16)):
        xm.extract([metric], [], sink, end - timedelta(days=9), end, transport=FakeXM())
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.json"))
    assert files == ["xm/AporEner/Sistema/2024/2024-03.json"]
    doc = json.loads((tmp_path / files[0]).read_text())
    assert doc["request"]["StartDate"] == "2024-03-01" and doc["request"]["EndDate"] == "2024-03-16"


def test_http_retries_a_body_cut_mid_read():
    calls = []

    def flaky(method, url, body, headers):
        calls.append(url)
        if len(calls) == 1:
            raise http_client.IncompleteRead(b"partial")
        return b"{}"

    assert http.request("GET", "https://x", transport=flaky, sleep=lambda s: None) == b"{}"
    assert len(calls) == 2


def test_skip_existing_resumes_a_backfill_without_calling_the_api_again(tmp_path):
    metric = xm.Metric("AporEner", "Sistema")
    sink = sinks.LocalSink(tmp_path)
    xm.extract([metric], [], sink, date(2024, 1, 1), date(2024, 1, 31), transport=FakeXM())
    fake = FakeXM()
    stats = xm.extract([metric], [], sink, date(2024, 1, 1), date(2024, 2, 29), skip_existing=True, transport=fake)
    assert stats.skipped == 1 and stats.files == 1 and len(fake.calls) == 1


def test_lists_are_snapshotted_by_extraction_date(tmp_path):
    lists = [xm.Metric("ListadoEmbalses", "Sistema")]
    xm.extract(
        [],
        lists,
        sinks.LocalSink(tmp_path),
        date(2024, 1, 1),
        date(2024, 1, 1),
        now=lambda: FIXED_NOW,
        transport=FakeXM(),
    )
    assert (tmp_path / "xm/ListadoEmbalses/2026-12-15.json").exists()


def _http_error(code):
    return urllib.error.HTTPError("https://x", code, "err", {}, None)


def test_http_retries_server_errors_then_succeeds():
    answers = [_http_error(503), TimeoutError(), b'{"ok": true}']

    def transport(*_):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    waits = []
    assert http.post_json("https://x", {}, transport=transport, sleep=waits.append) == {"ok": True}
    assert waits == [2, 4]


def test_http_does_not_retry_client_errors():
    calls = []

    def transport(*_):
        calls.append(1)
        raise _http_error(400)

    with pytest.raises(http.HttpError, match="HTTP 400"):
        http.post_json("https://x", {}, transport=transport, sleep=lambda _: None)
    assert len(calls) == 1


def test_http_gives_up_after_the_last_attempt():
    def transport(*_):
        raise _http_error(500)

    with pytest.raises(http.HttpError, match="after 3 attempts"):
        http.request("GET", "https://x", transport=transport, attempts=3, sleep=lambda _: None)


def test_volume_sink_puts_through_the_files_api_with_overwrite():
    seen = []

    def transport(method, url, body, headers):
        seen.append((method, url, body, headers))
        return b""

    sink = sinks.VolumeSink(
        "/Volumes/hydro/raw/landing", host="https://dbc.example.com/", token="t0k", transport=transport
    )
    path = sink.put("xm/A B/x.json", b"{}")
    method, url, body, headers = seen[0]
    assert method == "PUT" and body == b"{}" and headers["Authorization"] == "Bearer t0k"
    assert url == "https://dbc.example.com/api/2.0/fs/files/Volumes/hydro/raw/landing/xm/A%20B/x.json?overwrite=true"
    assert path == "/Volumes/hydro/raw/landing/xm/A B/x.json"


def test_volume_sink_exists_maps_404_to_false():
    def transport(*_):
        raise _http_error(404)

    sink = sinks.VolumeSink("/Volumes/c/s/v", host="https://h", token="t", transport=transport, sleep=lambda _: None)
    assert sink.exists("missing.json") is False


def test_from_uri_picks_the_sink_by_path(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "https://h")
    monkeypatch.setenv("DATABRICKS_TOKEN", "t")
    assert isinstance(sinks.from_uri("./data"), sinks.LocalSink)
    assert isinstance(sinks.from_uri("/Volumes/c/s/v"), sinks.VolumeSink)


def test_from_uri_writes_to_a_mounted_volume_directly(tmp_path, monkeypatch):
    # On Databricks /Volumes/... is a real folder; simulate it with a temp dir under a Volumes-like name.
    mounted = tmp_path / "Volumes" / "c" / "s" / "v"
    mounted.mkdir(parents=True)
    real_path = sinks.Path
    monkeypatch.setattr(sinks, "Path", lambda uri: mounted if uri.startswith("/Volumes/") else real_path(uri))
    assert isinstance(sinks.from_uri("/Volumes/c/s/v"), sinks.LocalSink)
