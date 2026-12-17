# 0006. Data contracts and freshness checks on raw files

- Status: Accepted
- Date: 2026-12-17

## Context
Public APIs change without notice: fields get renamed, units change, a dataset stops updating. The pipeline should
fail loudly at the edge, not produce a wrong dashboard weeks later.

## Decision
Each source dataset has a contract in `config/contracts.toml`: where its files live, the fields every record must
have, the expected value range and how fresh the newest file must be. `python -m hydro_quality.contracts` checks raw
files against them and exits non-zero on a breach. CI validates the contract file itself; the scheduled extraction
job runs the full check after each download.

## Consequences
- A schema change or a stale source fails the scheduled run on the day it happens.
- Contracts double as documentation of what each source promises.
- Silver expectations (ADR 0004) still guard row-level quality; contracts guard the shape and freshness of a source.

## Calibration against the full history
The first `--all` audit (2000-2026, about 3.6 million records) showed that a single 0-105% bound is wrong for
individual reservoirs:
- Playas, Prado and Troneras store above their maximum operating level in most years (up to 149%).
- Alto Anchicayá (2003-2015) and Troneras (2009) report negative usable volume, i.e. below the technical minimum;
  SIMEM reports the same days, so it is physics, not a defect.

The contracts therefore keep the strict 0-105% bound for the system total (only January 2000 breaks it) and use
physical bounds for single reservoirs. The audit takes about a minute on a laptop.
