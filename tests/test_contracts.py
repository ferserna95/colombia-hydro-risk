import gzip
import json
from datetime import date
from pathlib import Path

import pytest

from hydro_quality import contracts as qc

AS_OF = date(2026, 12, 15)


def contract(**overrides) -> qc.Contract:
    base = dict(
        name="t",
        format="xm_daily",
        paths=("xm/M/Sistema",),
        date_field="Date",
        required=("Date", "Id", "Value"),
        ranges={"Value": qc.Range(0.0, 1.05)},
        freshness_days=5,
    )
    base.update(overrides)
    return qc.Contract(**base)


def write_xm(root: Path, rel: str, items: list[tuple[str, object]]) -> None:
    path = root / rel / "2026" / f"{items[0][0]}_{items[-1][0]}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "source": "xm",
        "response": {"Items": [{"Date": d, "DailyEntities": [{"Id": "Sistema", "Value": v}]} for d, v in items]},
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_real_config_is_valid():
    loaded = qc.load_contracts()
    assert len(loaded) >= 10
    assert len({c.name for c in loaded}) == len(loaded)
    assert qc.main(["--check-config"]) == 0


def test_holds_for_fresh_clean_data(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-13", "0.74"), ("2026-12-14", 0.743)])
    report = qc.check(contract(), tmp_path, AS_OF)
    assert report.ok, report.breaches
    assert report.paths[0].records == 2
    assert report.paths[0].newest == date(2026, 12, 14)


def test_stale_source_breaches(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-01", "0.7")])
    report = qc.check(contract(), tmp_path, AS_OF)
    assert any("stale" in b and "14 days old" in b for b in report.breaches)


def test_range_and_text_values_count_as_violations(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-12", "1.49"), ("2026-12-13", "n/a"), ("2026-12-14", "0.7")])
    report = qc.check(contract(), tmp_path, AS_OF)
    assert report.paths[0].out_of_range == 2
    assert any("2 of 3 records out of range" in b for b in report.breaches)


def test_violation_ratio_tolerates_known_defects(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-10", "1.2")] + [(f"2026-12-1{i}", "0.7") for i in range(1, 5)])
    assert not qc.check(contract(max_violation_ratio=0.1), tmp_path, AS_OF).ok
    assert qc.check(contract(max_violation_ratio=0.25), tmp_path, AS_OF).ok


def test_missing_required_field_and_missing_path(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-14", None)])
    report = qc.check(contract(paths=("xm/M/Sistema", "xm/M/Rio")), tmp_path, AS_OF)
    assert any("miss a required field" in b for b in report.breaches)
    assert any(b == "xm/M/Rio: no files" for b in report.breaches)


def test_recent_limits_files_checked(tmp_path):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-11-01", "9.9")])
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-14", "0.7")])
    assert qc.check(contract(), tmp_path, AS_OF, recent=1).ok
    assert not qc.check(contract(), tmp_path, AS_OF, recent=None).ok


def test_unreadable_file_is_a_breach(tmp_path):
    bad = tmp_path / "xm/M/Sistema/2026/broken.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{not json", encoding="utf-8")
    report = qc.check(contract(), tmp_path, AS_OF)
    assert any("unreadable" in b for b in report.breaches)


def test_reads_simem_ideam_and_lists(tmp_path):
    simem = tmp_path / "s.json"
    simem.write_text(json.dumps({"result": {"records": [{"Fecha": "2026-12-14", "Valor": 1.0}]}}), encoding="utf-8")
    assert list(qc.read_records("simem", simem)) == [{"Fecha": "2026-12-14", "Valor": 1.0}]

    ideam = tmp_path / "i.csv.gz"
    ideam.write_bytes(
        gzip.compress(b"codigoestacion,fechaobservacion,valorobservado\n0025,2026-12-14T10:00:00.000,2.1\n")
    )
    rows = list(qc.read_records("ideam_csv", ideam))
    assert rows[0]["valorobservado"] == "2.1"
    assert qc.parse_day(rows[0]["fechaobservacion"]) == date(2026, 12, 14)

    lst = tmp_path / "l.json"
    item = {"Date": "2026-12-15", "ListEntities": [{"Id": "Sistema", "Values": {"Code": "PRADO", "Name": "PRADO"}}]}
    lst.write_text(json.dumps({"response": {"Items": [item]}}), encoding="utf-8")
    assert list(qc.read_records("xm_list", lst)) == [{"Date": "2026-12-15", "Code": "PRADO", "Name": "PRADO"}]


@pytest.mark.parametrize(
    "body, message",
    [
        ("", "no [[contract]] tables"),
        ('[[contract]]\nname="a"\nformat="xm_daily"\npaths=["x"]\ndate_field="D"\nrequired=["D"]\n', "freshness_days"),
        (
            '[[contract]]\nname="a"\nformat="csv"\npaths=["x"]\ndate_field="D"\nrequired=["D"]\nfreshness_days=1\n',
            "unknown format",
        ),
        (
            '[[contract]]\nname="a"\nformat="simem"\npaths=["x"]\ndate_field="D"\nrequired=["E"]\nfreshness_days=1\n',
            "date_field must be listed",
        ),
        (
            '[[contract]]\nname="a"\nformat="simem"\npaths=["x"]\ndate_field="D"\nrequired=["D"]\nfreshness_days=1\n'
            "ranges = { V = { min = 2.0, max = 1.0 } }\n",
            "min > max",
        ),
        (
            '[[contract]]\nname="a"\nformat="simem"\npaths=["x"]\ndate_field="D"\nrequired=["D"]\nfreshness_days=1\n'
            "typo = 1\n",
            "unknown keys",
        ),
    ],
)
def test_invalid_config_is_rejected(tmp_path, body, message):
    cfg = tmp_path / "c.toml"
    cfg.write_text(body, encoding="utf-8")
    with pytest.raises(qc.ContractError, match=message.replace("[", r"\[")):
        qc.load_contracts(cfg)


def test_cli_exit_codes(tmp_path, capsys):
    write_xm(tmp_path, "xm/M/Sistema", [("2026-12-14", "0.7")])
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        '[[contract]]\nname="m"\nformat="xm_daily"\npaths=["xm/M/Sistema"]\ndate_field="Date"\n'
        'required=["Date","Value"]\nfreshness_days=5\n',
        encoding="utf-8",
    )
    assert qc.main([str(tmp_path), "--config", str(cfg), "--as-of", "2026-12-15"]) == 0
    assert qc.main([str(tmp_path), "--config", str(cfg), "--as-of", "2026-12-31"]) == 1
    assert "0/1 contracts hold" in capsys.readouterr().out


def test_truncated_gzip_is_reported_not_raised(tmp_path):
    bad = tmp_path / "ideam/precipitacion/2026/12/2026-12-14.csv.gz"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(gzip.compress(b"codigoestacion,fechaobservacion,valorobservado\n" * 50)[:-20])
    c = contract(
        format="ideam_csv",
        paths=("ideam/precipitacion",),
        date_field="fechaobservacion",
        required=("fechaobservacion",),
        ranges={},
    )
    report = qc.check(c, tmp_path, AS_OF)
    assert any("unreadable" in b for b in report.breaches)


@pytest.mark.parametrize(
    "extra, message",
    [
        ('paths="xm/A"', "'paths' must be a list of strings"),
        ('paths=["x"]\nranges = 3', "'ranges' must be a table"),
        ('paths=["x"]\nranges = { V = { min = "0" } }', "must be numeric"),
    ],
)
def test_config_types_are_validated(tmp_path, extra, message):
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        f'[[contract]]\nname="a"\nformat="simem"\n{extra}\ndate_field="D"\nrequired=["D"]\nfreshness_days=1\n',
        encoding="utf-8",
    )
    with pytest.raises(qc.ContractError, match=message):
        qc.load_contracts(cfg)
