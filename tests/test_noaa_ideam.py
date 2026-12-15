import gzip
import urllib.parse
from datetime import UTC, date, datetime

import pytest

from hydro_ingest import ideam, noaa, sinks

ONI_SAMPLE = """ SEAS  YR   TOTAL   ANOM
  DJF 1950  24.72  -1.53
  NDJ 2023  28.72   1.96
  SON 2026  29.44   2.73
"""


def test_parse_oni_maps_each_season_to_its_centre_month():
    rows = noaa.parse_oni(ONI_SAMPLE)
    assert rows[0] == {"season": "DJF", "year": 1950, "month": 1, "sst_c": 24.72, "oni": -1.53}
    assert rows[1]["month"] == 12 and rows[2]["month"] == 10 and rows[2]["oni"] == 2.73


def test_parse_oni_fails_loudly_when_the_format_changes():
    with pytest.raises(ValueError):
        noaa.parse_oni("<html>maintenance</html>")


def test_noaa_extract_keeps_the_raw_file_and_metadata(tmp_path):
    n = noaa.extract(
        sinks.LocalSink(tmp_path),
        now=lambda: datetime(2026, 12, 15, tzinfo=UTC),
        transport=lambda *_: ONI_SAMPLE.encode(),
    )
    assert n == 3
    assert (tmp_path / "noaa/oni/2026-12-15.txt").read_text() == ONI_SAMPLE
    assert '"rows": 3' in (tmp_path / "noaa/oni/2026-12-15.meta.json").read_text()


HEADER = '"codigoestacion","fechaobservacion","valorobservado","zonahidrografica"\n'


class FakeSocrata:
    """Serves ``total`` rows per day in pages, like datos.gov.co."""

    def __init__(self, total, page_size):
        self.total, self.page_size, self.urls = total, page_size, []

    def __call__(self, method, url, body, headers):
        self.urls.append(url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        offset = int(q["$offset"][0])
        n = max(0, min(self.page_size, self.total - offset))
        rows = "".join(f'"{offset + i:010d}","2024-04-01T10:00:00.000","0.2","NECHI"\n' for i in range(n))
        return (HEADER + rows).encode()


def test_where_clause_filters_one_day_and_escapes_zone_names():
    where = ideam.soql_where(date(2024, 4, 1), ["NECHI", "D'ORO"])
    assert "between '2024-04-01T00:00:00' and '2024-04-01T23:59:59'" in where
    assert "zonahidrografica in ('D''ORO', 'NECHI')" in where


def test_fetch_day_pages_until_a_short_page_and_writes_one_header(monkeypatch):
    monkeypatch.setattr(ideam, "PAGE_SIZE", 3)
    fake = FakeSocrata(total=7, page_size=3)
    body, rows = ideam.fetch_day("s54a-sgyg", date(2024, 4, 1), transport=fake)
    lines = body.decode().splitlines()
    assert rows == 7 and len(lines) == 8 and lines[0].startswith("codigoestacion,")
    assert len({line.split(",")[0] for line in lines[1:]}) == 7, "rows repeated or skipped across pages"
    assert len(fake.urls) == 3 and all("%24order=%3Aid" in u for u in fake.urls)


def test_fetch_day_handles_an_exact_multiple_of_the_page_size(monkeypatch):
    monkeypatch.setattr(ideam, "PAGE_SIZE", 3)
    fake = FakeSocrata(total=6, page_size=3)
    _, rows = ideam.fetch_day("s54a-sgyg", date(2024, 4, 1), transport=fake)
    assert rows == 6 and len(fake.urls) == 3  # the third, empty page ends the loop


def test_extract_writes_deterministic_gzip_per_day_and_resumes(tmp_path):
    sink = sinks.LocalSink(tmp_path)
    stats = ideam.extract(["precipitacion"], sink, date(2024, 4, 1), date(2024, 4, 3), transport=FakeSocrata(2, 50))
    assert stats.files == 3 and stats.rows == 6
    path = tmp_path / "ideam/precipitacion/2024/04/2024-04-02.csv.gz"
    first = path.read_bytes()
    assert gzip.decompress(first).decode().count("\n") == 3

    fake = FakeSocrata(2, 50)
    stats = ideam.extract(
        ["precipitacion"], sink, date(2024, 4, 1), date(2024, 4, 4), skip_existing=True, transport=fake
    )
    assert stats.skipped == 3 and stats.files == 1 and len(fake.urls) == 1

    ideam.extract(["precipitacion"], sink, date(2024, 4, 2), date(2024, 4, 2), transport=FakeSocrata(2, 50))
    assert path.read_bytes() == first, "rewriting the same day must give identical bytes"


def test_extract_never_asks_for_days_before_the_dataset_starts(tmp_path):
    fake = FakeSocrata(0, 50)
    stats = ideam.extract(
        ["precipitacion"], sinks.LocalSink(tmp_path), date(2003, 1, 18), date(2003, 1, 21), transport=fake
    )
    assert stats.files == 2  # 2003-01-20 and 2003-01-21
