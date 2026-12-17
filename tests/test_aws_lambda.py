import json

import pytest

from hydro_ingest import aws_lambda, sinks


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body

    def head_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            err = Exception("Not Found")
            err.response = {"ResponseMetadata": {"HTTPStatusCode": 404}}
            raise err
        return {}


class FakeSSM:
    def __init__(self, value):
        self.value = value

    def get_parameter(self, Name, WithDecryption):
        assert WithDecryption
        return {"Parameter": {"Value": self.value}}


def test_s3_sink_writes_under_prefix_and_maps_404():
    s3 = FakeS3()
    sink = sinks.S3Sink("raw-bucket", "/landing/", client=s3)
    assert not sink.exists("xm/A/2024-01.json")
    assert sink.put("xm/A/2024-01.json", b"{}") == "s3://raw-bucket/landing/xm/A/2024-01.json"
    assert sink.exists("xm/A/2024-01.json")


def test_s3_sink_reraises_other_errors():
    class Denied(FakeS3):
        def head_object(self, Bucket, Key):
            err = Exception("AccessDenied")
            err.response = {"ResponseMetadata": {"HTTPStatusCode": 403}}
            raise err

    with pytest.raises(Exception, match="AccessDenied"):
        sinks.S3Sink("b", client=Denied()).exists("k")


def test_tee_sink_writes_everywhere_and_exists_only_if_all_have_it(tmp_path):
    s3 = FakeS3()
    tee = sinks.TeeSink(sinks.S3Sink("b", client=s3), sinks.LocalSink(tmp_path))
    tee.put("k.json", b"1")
    assert tee.exists("k.json")
    s3.objects.clear()
    assert not tee.exists("k.json")


def test_from_uri_understands_s3():
    sink = sinks.from_uri("s3://raw-bucket/landing")
    assert isinstance(sink, sinks.S3Sink) and sink.bucket == "raw-bucket" and sink.prefix == "landing"


def test_build_sink_is_s3_only_until_the_token_is_set():
    env = {
        "RAW_BUCKET": "b",
        "DATABRICKS_TOKEN_PARAM": "/hydro/databricks-token",
        "DATABRICKS_HOST": "https://dbc.example.com",
        "DATABRICKS_VOLUME": "/Volumes/hydro/raw/landing",
    }
    assert isinstance(aws_lambda.build_sink(env, ssm=FakeSSM("unset"), s3=FakeS3()), sinks.S3Sink)
    tee = aws_lambda.build_sink(env, ssm=FakeSSM("real-token"), s3=FakeS3())
    assert isinstance(tee, sinks.TeeSink) and isinstance(tee.sinks[1], sinks.VolumeSink)


def test_run_extracts_xm_into_the_sink(monkeypatch):
    from datetime import date

    monkeypatch.setattr(aws_lambda, "yesterday_bogota", lambda: date(2024, 3, 16))

    def fake_xm(method, url, body, headers):
        req = json.loads(body)
        if url.endswith("/lists"):
            return b'{"Items": []}'
        return json.dumps(
            {"Items": [{"Date": req["StartDate"], "DailyEntities": [{"Id": "Sistema", "Value": "0.5"}]}]}
        ).encode()

    s3 = FakeS3()
    result = aws_lambda.run({"source": "xm", "lookback_days": 3}, sinks.S3Sink("b", client=s3), transport=fake_xm)
    assert result["start"] == "2024-03-14" and result["end"] == "2024-03-16"
    assert ("b", "xm/PorcVoluUtilDiar/Sistema/2024/2024-03.json") in s3.objects


def test_run_rejects_unknown_sources():
    with pytest.raises(ValueError, match="unknown source"):
        aws_lambda.run({"source": "ideam"}, sinks.S3Sink("b", client=FakeS3()))
