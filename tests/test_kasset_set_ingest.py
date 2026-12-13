import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "lab" / "kasset_set_ingest.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True)


def test_kasset_csv_normalizes_to_canonical_jsonl(tmp_path: Path):
    src = tmp_path / "kasset.csv"
    src.write_text(
        "วันที่,ชื่อกองทุน,ประเภทรายการ,จำนวนเงิน,จำนวนหน่วย,ราคาต่อหน่วย,สกุลเงิน\n"
        "04/12/2569,K-Gold,Buy,10000,123.45,81.0,THB\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.jsonl"
    r = run("kasset", "--input", str(src), "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 1
    row = rows[0]
    assert row["date"] == "2026-12-04"  # BE year
    assert row["source"] == "kasset"
    assert row["fund"] == "K-Gold"
    assert row["tx_type"] == "Buy"
    assert row["amount_thb"] == 10000.0
    assert row["units"] == 123.45
    assert row["nav"] == 81.0
    assert row["currency"] == "THB"
    assert row["raw"]["ชื่อกองทุน"] == "K-Gold"


def test_set_tsd_csv_normalizes_to_canonical_jsonl(tmp_path: Path):
    src = tmp_path / "set.csv"
    src.write_text(
        "date,symbol,security_name,quantity,price,market_value,currency\n"
        "2026-12-04,PTT,PTT PCL,100,32.5,3250,THB\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.jsonl"
    r = run("set-tsd", "--input", str(src), "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    row = json.loads(out.read_text(encoding="utf-8").strip())
    assert row["source"] == "set_tsd"
    assert row["symbol"] == "PTT"
    assert row["quantity"] == 100.0
    assert row["value_thb"] == 3250.0


def test_validate_accepts_valid_jsonl(tmp_path: Path):
    p = tmp_path / "ok.jsonl"
    p.write_text(json.dumps({
        "date": "2026-12-04", "source": "kasset", "fund": "K-Gold", "tx_type": "Buy",
        "amount_thb": 1.0, "units": 1.0, "nav": 1.0, "currency": "THB", "raw": {}
    }) + "\n", encoding="utf-8")
    r = run("validate", "--kind", "kasset", "--input", str(p))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout


def test_validate_rejects_missing_required_identity(tmp_path: Path):
    p = tmp_path / "bad.jsonl"
    p.write_text(json.dumps({
        "date": "2026-12-04", "source": "kasset", "fund": None, "tx_type": "Buy",
        "amount_thb": 1.0, "units": 1.0, "nav": 1.0, "currency": "THB", "raw": {}
    }) + "\n", encoding="utf-8")
    r = run("validate", "--kind", "kasset", "--input", str(p))
    assert r.returncode != 0
    assert "fund required" in (r.stdout + r.stderr)
