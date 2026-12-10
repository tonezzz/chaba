#!/usr/bin/env python3
"""Normalize manual KAsset / SET-TSD exports into canonical JSONL (OPS-2072).

No network. No external deps. Handles generic CSV exports with best-effort
header mapping; unknown columns are preserved in `raw`.

Usage:
  python3 scripts/lab/kasset_set_ingest.py kasset --input in.csv --out out.jsonl
  python3 scripts/lab/kasset_set_ingest.py set-tsd --input in.csv --out out.jsonl
  python3 scripts/lab/kasset_set_ingest.py validate --kind kasset --input out.jsonl
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

KASSET_ALIASES = {
    "date": {"date", "transaction_date", "trade_date", "วันที่", "วันที่ทำรายการ", "วัน/เดือน/ปี"},
    "fund": {"fund", "fund_name", "fund_code", "account", "ชื่อกองทุน", "กองทุน", "บัญชี"},
    "tx_type": {"tx_type", "type", "transaction_type", "transaction", "ประเภท", "ประเภทรายการ"},
    "amount_thb": {"amount_thb", "amount", "net_amount", "value", "จำนวนเงิน", "มูลค่า", "ยอดเงิน"},
    "units": {"units", "unit", "volume", "จำนวนหน่วย", "หน่วย"},
    "nav": {"nav", "price", "nav_price", "ราคาต่อหน่วย"},
    "currency": {"currency", "ccy", "สกุลเงิน"},
}

SET_TSD_ALIASES = {
    "date": {"date", "as_of_date", "trade_date", "วันที่", "วันที่ข้อมูล"},
    "symbol": {"symbol", "ticker", "security", "หลักทรัพย์", "ชื่อย่อ"},
    "security_name": {"security_name", "name", "company", "ชื่อหลักทรัพย์", "ชื่อบริษัท"},
    "quantity": {"quantity", "qty", "volume", "shares", "จำนวน", "จำนวนหุ้น"},
    "price": {"price", "close", "market_price", "ราคา", "ราคาตลาด"},
    "value_thb": {"value_thb", "value", "market_value", "amount", "มูลค่า", "มูลค่าตลาด"},
    "currency": {"currency", "ccy", "สกุลเงิน"},
}

REQUIRED = {
    "kasset": ["date", "source", "fund", "tx_type", "amount_thb", "units", "nav", "currency", "raw"],
    "set-tsd": ["date", "source", "symbol", "security_name", "quantity", "price", "value_thb", "currency", "raw"],
}


def _norm_header(h: str) -> str:
    return " ".join(h.strip().lower().replace("\ufeff", "").split())


def _pick(row: dict[str, str], aliases: dict[str, set[str]], key: str) -> str | None:
    wanted = aliases.get(key, {key})
    for k, v in row.items():
        if _norm_header(k) in wanted:
            val = v.strip()
            if val != "":
                return val
    return None


def parse_number(v: str | None) -> float | None:
    if v is None:
        return None
    s = v.strip().replace(",", "").replace(" ", "")
    if s == "" or s.lower() in {"-", "na", "n/a", "null", "none"}:
        return None
    # handle parentheses as negative
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return float(s)
    except ValueError:
        return None


def parse_date_iso(v: str | None) -> str | None:
    if v is None:
        return None
    s = v.strip()
    if not s:
        return None
    # ISO
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    # dd/mm/yyyy or d/m/yyyy (supports BE years > 2400)
    for sep in ("/", "-", "."):
        parts = s.split(sep)
        if len(parts) == 3:
            a, b, c = parts
            if len(a) == 4 and a.isdigit():  # yyyy/mm/dd
                y, m, d = int(a), int(b), int(c)
            elif len(c) == 4 and c.isdigit():
                d, m, y = int(a), int(b), int(c)
            else:
                continue
            if y > 2400:  # Buddhist Era
                y -= 543
            if 1900 <= y <= 2200 and 1 <= m <= 12 and 1 <= d <= 31:
                return f"{y:04d}-{m:02d}-{d:02d}"
    return None


def normalize_row(row: dict[str, str], kind: str) -> dict[str, Any]:
    aliases = KASSET_ALIASES if kind == "kasset" else SET_TSD_ALIASES
    raw = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
    if kind == "kasset":
        return {
            "date": parse_date_iso(_pick(row, aliases, "date")),
            "source": "kasset",
            "fund": _pick(row, aliases, "fund"),
            "tx_type": _pick(row, aliases, "tx_type"),
            "amount_thb": parse_number(_pick(row, aliases, "amount_thb")),
            "units": parse_number(_pick(row, aliases, "units")),
            "nav": parse_number(_pick(row, aliases, "nav")),
            "currency": (_pick(row, aliases, "currency") or "THB").upper(),
            "raw": raw,
        }
    return {
        "date": parse_date_iso(_pick(row, aliases, "date")),
        "source": "set_tsd",
        "symbol": _pick(row, aliases, "symbol"),
        "security_name": _pick(row, aliases, "security_name"),
        "quantity": parse_number(_pick(row, aliases, "quantity")),
        "price": parse_number(_pick(row, aliases, "price")),
        "value_thb": parse_number(_pick(row, aliases, "value_thb")),
        "currency": (_pick(row, aliases, "currency") or "THB").upper(),
        "raw": raw,
    }


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def validate_rows(rows: list[dict[str, Any]], kind: str) -> list[str]:
    errs = []
    required = REQUIRED[kind]
    for i, row in enumerate(rows, 1):
        for key in required:
            if key not in row:
                errs.append(f"row {i}: missing key {key}")
        if not row.get("date") or not isinstance(row.get("date"), str):
            errs.append(f"row {i}: invalid date")
        if row.get("source") != ("kasset" if kind == "kasset" else "set_tsd"):
            errs.append(f"row {i}: invalid source")
        if row.get("currency") != "THB":
            errs.append(f"row {i}: currency must be THB")
        # kind-specific non-null identity
        if kind == "kasset" and not row.get("fund"):
            errs.append(f"row {i}: fund required")
        if kind == "set-tsd" and not row.get("symbol"):
            errs.append(f"row {i}: symbol required")
    return errs


def cmd_ingest(kind: str, input_path: Path, out_path: Path) -> int:
    rows = [normalize_row(r, kind) for r in read_csv_rows(input_path)]
    errs = validate_rows(rows, kind)
    write_jsonl(rows, out_path)
    print(f"wrote {len(rows)} rows -> {out_path}")
    if errs:
        print(f"validation warnings/errors: {len(errs)}")
        for e in errs[:20]:
            print(" -", e)
        return 2
    print("validation: ok")
    return 0


def cmd_validate(kind: str, input_path: Path) -> int:
    rows = load_jsonl(input_path)
    errs = validate_rows(rows, kind)
    if errs:
        print(f"INVALID ({len(errs)} issues)")
        for e in errs[:50]:
            print(" -", e)
        return 2
    print(f"OK ({len(rows)} rows)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("kasset", "set-tsd"):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True)
        p.add_argument("--out", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--kind", choices=["kasset", "set-tsd"], required=True)
    v.add_argument("--input", required=True)
    args = ap.parse_args()

    if args.cmd in ("kasset", "set-tsd"):
        return cmd_ingest(args.cmd, Path(args.input), Path(args.out))
    return cmd_validate(args.kind, Path(args.input))


if __name__ == "__main__":
    raise SystemExit(main())
