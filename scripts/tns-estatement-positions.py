#!/usr/bin/env python3
"""tns-estatement-positions.py — TTB Wealth (ex-TNS) monthly statement
holdings parser -> ~/bank-harvest/tns_positions.json (OPS-2547).

The settrade-email trades.jsonl import (127 settlement alerts,
2011->2025-10) cannot reconstruct current SET equity — pre-2011 opening
lots are invisible and net qty goes phantom-short. The authoritative
source is the monthly e-statement Securities Statement table, already
decrypted in gdrive:bank-statements/thanachart-sec/.

Parses every account section's "Securities Statement" table:
  ticker status B/F IN OUT C/F avg_cost mkt_price mkt_value
skipping "*** ไม่มียอดหุ้นคงเหลือ ***" (no holdings) markers and
"รวม / Total" footer rows. Account header gives acct no + type
(Cash Balance / Cash Collateral / ...). Month parsed from
"สำหรับเดือน For the Month of MM/YYYY".

--if-new: compare the newest remote statement filename against
state.json; exit 0 without work when unchanged (daily-chain safe —
remote lsf is ~1-2s). Otherwise download -> pdftotext -layout ->
parse -> write tns_positions.json + state.json.

Local-only output (personal financial data never enters the repo);
this script is generic parsing logic.

Usage:
    tns-estatement-positions.py              # force refresh
    tns-estatement-positions.py --if-new     # skip when remote unchanged
    tns-estatement-positions.py --file X.pdf # parse a local PDF
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REMOTE_DIR = "gdrive:bank-statements/thanachart-sec/"
# canonical monthly statement for the 203979 account family;
# prefix-garbage duplicates (qQAAAA- etc.) sort later on tie anyway
MONTHLY_RE = re.compile(r"^(\d{6})-TNS_M00[78]_(\d{8})_01_203979_\d+\.pdf$")
ICT = timezone.utc

BANK = Path.home() / "bank-harvest"
OUT = BANK / "tns_positions.json"
STATE = BANK / "tns_positions_state.json"

# account header: "เลขที่บัญชี     01-203979-1    ประเภทบัญชี   Cash Collateral"
ACCT_RE = re.compile(
    r"เลขที่บัญชี\s+([\d\-]+)\s+ประเภทบัญชี\s+(\S+(?:\s+\S+)?)")
MONTH_RE = re.compile(r"For the Month of\s+(\d{2})/(\d{4})")
# holding row: TICKER STATUS B/F IN OUT C/F COST MKT_PX MKT_VAL
# tickers: uppercase alnum/dot/dash, 2-15 chars; status S|NS|other short
ROW_RE = re.compile(
    r"^\s*([A-Z][A-Z0-9.\-]{1,14})\s+"
    r"([A-Z]{1,3})\s+"
    r"([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+"
    r"([\d,]+\.\d+|[\d,]+)\s+([\d,]+\.\d+|[\d,]+)\s+"
    r"([\d,]+\.\d+|[\d,]+)\s*$")
NO_HOLDINGS = "ไม่มียอดหุ้นคงเหลือ"
TOTAL_MARK = "รวม / Total"


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def latest_remote() -> str | None:
    out = subprocess.run(
        ["rclone", "lsf", REMOTE_DIR, "--include", "*TNS_M00[78]*203979*.pdf"],
        capture_output=True, text=True, timeout=120)
    names = [l.strip() for l in out.stdout.splitlines() if l.strip()]
    best = None
    for n in names:
        m = MONTHLY_RE.match(n)
        if m:
            key = (m.group(1), n)
            if best is None or key > best[0]:
                best = (key, n)
    return best[1] if best else None


def parse_text(text: str) -> dict:
    """Parse pdftotext -layout output into per-account positions."""
    lines = text.splitlines()
    month = None
    m = MONTH_RE.search(text)
    if m:
        month = f"{m.group(2)}-{m.group(1)}"

    accounts = []
    cur = None          # {"account","account_type","positions":[]}
    in_sec = False      # inside Securities Statement table
    sec_seen = False

    def flush():
        nonlocal cur, in_sec, sec_seen
        if cur is not None:
            accounts.append(cur)
        cur, in_sec, sec_seen = None, False, False

    for line in lines:
        am = ACCT_RE.search(line)
        if am:
            flush()
            cur = {"account": am.group(1).strip(),
                   "account_type": am.group(2).strip(),
                   "positions": []}
            continue
        if cur is None:
            continue
        if "Securities Statement" in line:
            in_sec, sec_seen = True, True
            continue
        if not in_sec:
            continue
        if NO_HOLDINGS in line:
            in_sec = False
            continue
        if TOTAL_MARK in line or "การให้ยืมหรือยืม" in line \
                or "Securities Lending" in line:
            in_sec = False
            continue
        rm = ROW_RE.match(line)
        if rm:
            cur["positions"].append({
                "ticker": rm.group(1), "status": rm.group(2),
                "qty_bf": _num(rm.group(3)), "qty_in": _num(rm.group(4)),
                "qty_out": _num(rm.group(5)), "qty_cf": _num(rm.group(6)),
                "avg_cost": _num(rm.group(7)),
                "mkt_price": _num(rm.group(8)),
                "mkt_value": _num(rm.group(9))})
    flush()
    return {"as_of_month": month, "accounts": accounts}


def refresh(remote_name: str | None = None, pdf_path: Path | None = None):
    tmp = Path(tempfile.mkdtemp(prefix="tns-stmt-"))
    if pdf_path is None:
        if remote_name is None:
            remote_name = latest_remote()
        if not remote_name:
            print("tns-estimate-positions: no monthly statement found",
                  file=sys.stderr)
            return 1
        local = tmp / remote_name
        r = subprocess.run(["rclone", "copyto",
                            f"{REMOTE_DIR}{remote_name}", str(local)],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0 or not local.exists():
            print(f"tns-estimate-positions: rclone copy failed: "
                  f"{r.stderr.strip()[:200]}", file=sys.stderr)
            return 1
    else:
        local = pdf_path
        remote_name = pdf_path.name

    txt = tmp / "stmt.txt"
    r = subprocess.run(["pdftotext", "-layout", str(local), str(txt)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not txt.exists():
        print(f"tns-estimate-positions: pdftotext failed on {remote_name}",
              file=sys.stderr)
        return 1

    parsed = parse_text(txt.read_text(errors="replace"))
    parsed["statement_file"] = remote_name
    parsed["generated_at"] = datetime.now(ICT).isoformat()
    OUT.write_text(json.dumps(parsed, indent=1, ensure_ascii=False))
    STATE.write_text(json.dumps(
        {"remote_name": remote_name,
         "fetched_at": parsed["generated_at"]}))
    n_pos = sum(len(a["positions"]) for a in parsed["accounts"])
    n_acct = len(parsed["accounts"])
    print(f"tns-estimate-positions: {remote_name} -> {OUT} "
          f"({n_acct} accounts, {n_pos} positions, "
          f"month {parsed['as_of_month']})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--if-new", action="store_true")
    ap.add_argument("--file", type=Path, default=None)
    args = ap.parse_args()

    if args.file:
        return refresh(pdf_path=args.file)

    if args.if_new:
        try:
            state = json.loads(STATE.read_text())
        except Exception:
            state = {}
        remote = latest_remote()
        if remote and remote == state.get("remote_name") \
                and OUT.exists():
            print("tns-estimate-positions: unchanged "
                  f"({remote}) — skip")
            return 0
        return refresh(remote_name=remote)

    return refresh()


if __name__ == "__main__":
    sys.exit(main())
