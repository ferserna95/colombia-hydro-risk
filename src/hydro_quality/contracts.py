"""Check raw files against the data contracts in config/contracts.toml.

Usage:
    python -m hydro_quality.contracts ./data/raw                 # newest 3 files per path
    python -m hydro_quality.contracts ./data/raw --all           # full history audit
    python -m hydro_quality.contracts ./data/raw --only xm.reservoir_level,noaa.oni
    python -m hydro_quality.contracts --check-config             # validate the contract file only

Exit code 1 when any contract is breached, so a scheduled job fails on the day a source changes or goes stale.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from hydro_ingest import noaa

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "contracts.toml"
BOGOTA = timezone(timedelta(hours=-5))
SUFFIX = {"xm_daily": ".json", "xm_list": ".json", "simem": ".json", "ideam_csv": ".csv.gz", "noaa_oni": ".txt"}
KNOWN_KEYS = {"name", "format", "paths", "date_field", "required", "ranges", "freshness_days", "max_violation_ratio"}

Record = dict[str, object]


class ContractError(ValueError):
    """The contract file itself is invalid."""


@dataclass(frozen=True)
class Range:
    min: float | None = None
    max: float | None = None

    def holds(self, value: object) -> bool:
        number = as_number(value)
        if number is None:
            return False
        return (self.min is None or number >= self.min) and (self.max is None or number <= self.max)


@dataclass(frozen=True)
class Contract:
    name: str
    format: str
    paths: tuple[str, ...]
    date_field: str
    required: tuple[str, ...]
    ranges: dict[str, Range]
    freshness_days: int
    max_violation_ratio: float = 0.0


@dataclass
class PathReport:
    path: str
    files: int = 0
    records: int = 0
    missing_fields: int = 0
    out_of_range: int = 0
    newest: date | None = None


@dataclass
class Report:
    contract: Contract
    paths: list[PathReport] = field(default_factory=list)
    breaches: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.breaches


def as_number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def load_contracts(path: Path = DEFAULT_CONFIG) -> list[Contract]:
    with open(path, "rb") as fh:
        doc = tomllib.load(fh)
    raw = doc.get("contract")
    if not isinstance(raw, list) or not raw:
        raise ContractError(f"{path}: no [[contract]] tables")
    contracts, names = [], set()
    for i, entry in enumerate(raw):
        where = f"{path}: contract #{i + 1} ({entry.get('name', '?')})"
        unknown = set(entry) - KNOWN_KEYS
        if unknown:
            raise ContractError(f"{where}: unknown keys {sorted(unknown)}")
        for key in ("name", "format", "paths", "date_field", "required", "freshness_days"):
            if key not in entry:
                raise ContractError(f"{where}: missing '{key}'")
        for key in ("name", "format", "date_field"):
            if not isinstance(entry[key], str):
                raise ContractError(f"{where}: '{key}' must be a string")
        for key in ("paths", "required"):
            if not isinstance(entry[key], list) or not all(isinstance(v, str) for v in entry[key]):
                raise ContractError(f"{where}: '{key}' must be a list of strings")
        if not isinstance(entry.get("ranges", {}), dict):
            raise ContractError(f"{where}: 'ranges' must be a table")
        if entry["format"] not in SUFFIX:
            raise ContractError(f"{where}: unknown format '{entry['format']}'")
        if entry["name"] in names:
            raise ContractError(f"{where}: duplicate name")
        if not entry["paths"]:
            raise ContractError(f"{where}: 'paths' is empty")
        if entry["date_field"] not in entry["required"]:
            raise ContractError(f"{where}: date_field must be listed in 'required'")
        ranges = {}
        for fld, bounds in entry.get("ranges", {}).items():
            if not isinstance(bounds, dict) or not bounds or not set(bounds) <= {"min", "max"}:
                raise ContractError(f"{where}: range for '{fld}' needs min and/or max")
            if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in bounds.values()):
                raise ContractError(f"{where}: range for '{fld}' must be numeric")
            if "min" in bounds and "max" in bounds and bounds["min"] > bounds["max"]:
                raise ContractError(f"{where}: range for '{fld}' has min > max")
            ranges[fld] = Range(bounds.get("min"), bounds.get("max"))
        ratio = float(entry.get("max_violation_ratio", 0.0))
        if not 0 <= ratio < 1:
            raise ContractError(f"{where}: max_violation_ratio must be in [0, 1)")
        if int(entry["freshness_days"]) < 1:
            raise ContractError(f"{where}: freshness_days must be at least 1")
        names.add(entry["name"])
        contracts.append(
            Contract(
                name=entry["name"],
                format=entry["format"],
                paths=tuple(entry["paths"]),
                date_field=entry["date_field"],
                required=tuple(entry["required"]),
                ranges=ranges,
                freshness_days=int(entry["freshness_days"]),
                max_violation_ratio=ratio,
            )
        )
    return contracts


def read_records(fmt: str, file: Path) -> Iterator[Record]:
    """Yield flat records from one raw file, whatever its source format."""
    if fmt == "ideam_csv":
        with gzip.open(file, "rt", encoding="utf-8", newline="") as fh:
            yield from csv.DictReader(fh)
        return
    if fmt == "noaa_oni":
        for row in noaa.parse_oni(file.read_text(encoding="utf-8")):
            yield {**row, "date": f"{row['year']:04d}-{row['month']:02d}-01"}
        return
    doc = json.loads(file.read_text(encoding="utf-8"))
    if fmt == "simem":
        yield from doc["result"]["records"]
        return
    for item in doc["response"].get("Items") or []:
        if fmt == "xm_daily":
            for entity in item.get("DailyEntities") or []:
                yield {"Date": item.get("Date"), **entity}
        else:
            for entity in item.get("ListEntities") or []:
                yield {"Date": item.get("Date"), **(entity.get("Values") or {})}


def parse_day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def files_for(root: Path, contract: Contract, rel: str, recent: int | None) -> list[Path]:
    base = root / rel
    if not base.is_dir():
        return []
    suffix = SUFFIX[contract.format]
    files = sorted(p for p in base.rglob(f"*{suffix}") if not p.name.endswith(".meta.json"))
    return files if recent is None else files[-recent:]


def check(contract: Contract, root: Path, as_of: date, recent: int | None = 3) -> Report:
    report = Report(contract)
    total = violations = 0
    for rel in contract.paths:
        pr = PathReport(rel)
        report.paths.append(pr)
        files = files_for(root, contract, rel, recent)
        if not files:
            report.breaches.append(f"{rel}: no files")
            continue
        for file in files:
            pr.files += 1
            try:
                records = list(read_records(contract.format, file))
            except (KeyError, TypeError, AttributeError, ValueError, OSError, EOFError, csv.Error) as exc:
                report.breaches.append(f"{file.relative_to(root).as_posix()}: unreadable ({exc})")
                continue
            for rec in records:
                pr.records += 1
                if any(rec.get(f) in (None, "") for f in contract.required):
                    pr.missing_fields += 1
                if any(not rng.holds(rec.get(fld)) for fld, rng in contract.ranges.items()):
                    pr.out_of_range += 1
                day = parse_day(rec.get(contract.date_field))
                if day and (pr.newest is None or day > pr.newest):
                    pr.newest = day
        total += pr.records
        violations += pr.out_of_range
        if pr.missing_fields:
            report.breaches.append(f"{rel}: {pr.missing_fields} records miss a required field")
        if pr.newest is None:
            report.breaches.append(f"{rel}: no dated records")
        elif (as_of - pr.newest).days > contract.freshness_days:
            report.breaches.append(
                f"{rel}: stale, newest {pr.newest} is {(as_of - pr.newest).days} days old "
                f"(limit {contract.freshness_days})"
            )
    if total and violations / total > contract.max_violation_ratio:
        report.breaches.append(
            f"{violations} of {total} records out of range ({violations / total:.3%}, "
            f"limit {contract.max_violation_ratio:.3%})"
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", nargs="?", type=Path, help="Raw data root (e.g. ./data/raw)")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--as-of", type=date.fromisoformat, help="Reference date (default: today in Bogotá)")
    parser.add_argument("--recent", type=int, default=3, help="Newest files checked per path (default 3)")
    parser.add_argument("--all", action="store_true", help="Check every file (full history audit)")
    parser.add_argument("--only", help="Comma-separated contract names")
    parser.add_argument("--check-config", action="store_true", help="Only validate the contract file")
    args = parser.parse_args(argv)

    try:
        contracts = load_contracts(args.config)
    except (ContractError, tomllib.TOMLDecodeError) as exc:
        print(f"invalid contracts: {exc}", file=sys.stderr)
        return 1
    if args.check_config:
        print(f"{len(contracts)} contracts valid in {args.config}")
        return 0
    if args.root is None:
        parser.error("root is required unless --check-config is given")
    if args.only:
        wanted = set(args.only.split(","))
        unknown = wanted - {c.name for c in contracts}
        if unknown:
            parser.error(f"unknown contracts: {sorted(unknown)}")
        contracts = [c for c in contracts if c.name in wanted]

    as_of = args.as_of or datetime.now(BOGOTA).date()
    failed = 0
    out = io.StringIO()
    for contract in contracts:
        report = check(contract, args.root, as_of, None if args.all else args.recent)
        records = sum(p.records for p in report.paths)
        newest = min((p.newest for p in report.paths if p.newest), default=None)
        status = "OK  " if report.ok else "FAIL"
        out.write(f"{status} {contract.name:<22} files={sum(p.files for p in report.paths):>5} ")
        out.write(f"records={records:>9} oldest_newest={newest}\n")
        for breach in report.breaches:
            out.write(f"       - {breach}\n")
        failed += not report.ok
    print(out.getvalue(), end="")
    print(f"{len(contracts) - failed}/{len(contracts)} contracts hold (as of {as_of})")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
