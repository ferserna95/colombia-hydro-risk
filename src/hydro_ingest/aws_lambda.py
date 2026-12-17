"""AWS Lambda entry point: the daily extraction, scheduled by EventBridge Scheduler.

Event: ``{"source": "xm" | "simem" | "noaa", "lookback_days": 10}``.

Files go to the S3 raw bucket (``RAW_BUCKET``) and, when a Databricks token is configured in SSM
(``DATABRICKS_TOKEN_PARAM``) together with ``DATABRICKS_HOST`` and ``DATABRICKS_VOLUME``, also to the Unity
Catalog volume. The package and ``config/xm_metrics.json`` sit side by side at the root of the zip.
"""

from __future__ import annotations

import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from hydro_ingest import noaa, simem, sinks, xm
from hydro_ingest.cli import CONFIG_DIR, yesterday_bogota

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

# In the Lambda zip the config sits next to the package; in the repository it is at the root.
_ZIP_CONFIG = Path(__file__).resolve().parent.parent / "config" / "xm_metrics.json"
XM_CONFIG = _ZIP_CONFIG if _ZIP_CONFIG.exists() else CONFIG_DIR / "xm_metrics.json"
PLACEHOLDER = "unset"  # value Terraform writes; the owner replaces it with the real token
SOURCES = ("xm", "simem", "noaa")


def databricks_token(param: str | None, ssm: Any = None) -> str | None:
    if not param:
        return None
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm")
    value = ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]
    return None if value in ("", PLACEHOLDER) else value


def build_sink(env: dict[str, str], ssm: Any = None, s3: Any = None) -> sinks.Sink:
    targets: list[sinks.Sink] = [sinks.S3Sink(env["RAW_BUCKET"], env.get("RAW_PREFIX", ""), client=s3)]
    token = databricks_token(env.get("DATABRICKS_TOKEN_PARAM"), ssm)
    host, volume = env.get("DATABRICKS_HOST"), env.get("DATABRICKS_VOLUME")
    if token and host and volume:
        targets.append(sinks.VolumeSink(volume, host=host, token=token))
    else:
        LOG.warning("Databricks volume not configured; writing to S3 only")
    return targets[0] if len(targets) == 1 else sinks.TeeSink(*targets)


def run(event: dict[str, Any], sink: sinks.Sink, **http_kwargs: Any) -> dict[str, Any]:
    source = event.get("source")
    if source not in SOURCES:
        raise ValueError(f"unknown source {source!r}; expected one of {SOURCES}")
    if source == "noaa":
        return {"source": source, "rows": noaa.extract(sink, **http_kwargs)}

    end = yesterday_bogota()
    start = end - timedelta(days=int(event.get("lookback_days", 10)) - 1)
    if source == "simem":
        s = simem.extract(simem.DATASETS, sink, start, end, **http_kwargs)
        return {"source": source, "start": str(start), "end": str(end), "files": s.files, "records": s.records}
    metrics, lists = xm.load_config(XM_CONFIG)
    x = xm.extract(metrics, lists, sink, start, end, **http_kwargs)
    return {"source": source, "start": str(start), "end": str(end), "files": x.files, "items": x.items}


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    result = run(event, build_sink(dict(os.environ)))
    LOG.info("done: %s", result)
    return result
