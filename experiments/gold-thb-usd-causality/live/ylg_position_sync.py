#!/usr/bin/env python3
"""ylg_position_sync — OPS-2201: YLG daily statement -> gold_position.json.

Polls Tony's Hotmail for new YLG "Daily Statement" PDFs (authoritative
per-day gold balances + txn rows), auto-applies the ending YLGBGUSD
balance to position_bg in ~/gold-eval/gold_position.json, appends buy
lots, logs every txn to ~/gold-eval/ylg_ledger.jsonl, and posts a note
to the ChabaGold TG group (tg_send) only when something changed.

Auto-apply mode (Tony 2026-12-12): the daily statement balance wins.
Never touches asks[] (not derivable from mail), usd_lots (fiat rail is
Krungthai FX slips, not YLG mail) or recent_* (manual lot semantics).
State: ~/gold-eval/ylg_sync_state.json {last_stmt: YYYYMMDD}.

Run: .venv/bin/python live/ylg_position_sync.py   (stdlib + pdftotext)
"""
import base64
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
EVAL = HOME / "gold-eval"
POS_PATH = EVAL / "gold_position.json"
LEDGER_PATH = EVAL / "ylg_ledger.jsonl"
STATE_PATH = EVAL / "ylg_sync_state.json"
HG_PATH = HOME / "bank-harvest" / "hotmail-graph.py"
ICT = timezone(timedelta(hours=7))
SENDER = "ylggoldwallet@"
ORDER_RE = re.compile(r"\b([BS]-\d{8}-\d+)\b")
BAL_RE = re.compile(r"YLGBGUSD\s*\(BG\)\s+([\d,]+(?:\.\d+)?)")
NUM_RE = re.compile(r"^-?\$?[\d,]+(?:\.\d+)?$")
MAX_BG = 1000.0   # sanity bound — YLG wallet is tens of BG, not thousands


def load_hg():
    spec = importlib.util.spec_from_file_location("hotmail_graph", HG_PATH)
    hg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hg)
    return hg


def list_daily_statements(hg, env, limit=60):
    """Return [(stmt_yyyymmdd, message_id)] for YLG daily statements,
    sorted ascending. stmt date comes from the PDF filename attachment."""
    q = urllib.parse.quote('"Daily Statement"')
    path = ("me/messages?$search=" + q + "&$top=" + str(limit) +
            "&$select=id,subject,from,receivedDateTime")
    msgs = hg.graph_list(env, path, limit)
    out = []
    for m in msgs:
        frm = ((m.get("from") or {}).get("emailAddress") or {})
        if SENDER not in (frm.get("address") or ""):
            continue
        if "daily statement" not in (m.get("subject") or "").lower():
            continue
        atts = hg.graph(env, "me/messages/" + urllib.parse.quote(m["id"]) +
                        "/attachments")
        for a in atts.get("value", []):
            mm = re.search(r"daily_(\d{8})_\d+\.pdf", a.get("name") or "")
            if mm:
                out.append((mm.group(1), m["id"]))
                break
    return sorted(set(out))


def fetch_stmt_pdf(hg, env, msg_id):
    atts = hg.graph(env, "me/messages/" + urllib.parse.quote(msg_id) +
                    "/attachments")
    for a in atts.get("value", []):
        if "pdf" in (a.get("contentType") or ""):
            return base64.b64decode(a["contentBytes"])
    return None


def parse_daily_stmt(text):
    """Parse pdftotext -layout output -> (ending_bg, [txn dicts])."""
    m = BAL_RE.search(text)
    if not m:
        return None, []
    balance = float(m.group(1).replace(",", ""))
    txns = []
    for line in text.splitlines():
        om = ORDER_RE.search(line)
        if not om:
            continue
        nums = re.findall(r"[\d,]+\.\d+", line)
        # row shape: ORDER | price_usd | usd_total | qty_bg
        if len(nums) >= 3:
            txns.append({
                "order_id": om.group(1),
                "price_usd_bg": float(nums[0].replace(",", "")),
                "usd_total": float(nums[1].replace(",", "")),
                "qty_bg": float(nums[2].replace(",", "")),
            })
    return balance, txns


def load_json(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def ledger_seen():
    seen = set()
    if LEDGER_PATH.exists():
        for line in LEDGER_PATH.read_text().splitlines():
            try:
                seen.add(json.loads(line)["order_id"])
            except Exception:
                pass
    return seen


def main():
    EVAL.mkdir(exist_ok=True)
    state = load_json(STATE_PATH, {})
    last_stmt = state.get("last_stmt") or ""

    hg = load_hg()
    env = hg.load_env()
    stmts = list_daily_statements(hg, env)
    new = [(d, mid) for d, mid in stmts if d > last_stmt]
    if not new:
        print(f"{datetime.now(ICT):%F %T} ICT no new YLG statements "
              f"(last={last_stmt or 'none'})")
        return 0

    pos = load_json(POS_PATH, {})
    seen = ledger_seen()
    changes = []
    max_stmt = last_stmt
    for stmt_date, msg_id in new:
        pdf = fetch_stmt_pdf(hg, env, msg_id)
        if not pdf:
            print(f"stmt {stmt_date}: no PDF attachment, skipped")
            continue
        with tempfile.NamedTemporaryFile(suffix=".pdf",
                                         delete=False) as tf:
            tf.write(pdf)
            pdf_path = tf.name
        try:
            txt = subprocess.run(["pdftotext", "-layout", pdf_path, "-"],
                                 capture_output=True, text=True,
                                 timeout=30).stdout
        finally:
            Path(pdf_path).unlink(missing_ok=True)
        balance, txns = parse_daily_stmt(txt)
        if balance is None or not (0 <= balance <= MAX_BG):
            print(f"stmt {stmt_date}: parse failed or implausible "
                  f"balance={balance}, skipped")
            continue

        iso = f"{stmt_date[:4]}-{stmt_date[4:6]}-{stmt_date[6:]}"
        new_txns = [t for t in txns if t["order_id"] not in seen]
        changes.append(
            f"stmt {iso}: position {pos.get('position_bg')} -> {balance} BG"
            + (f"; {len(new_txns)} txn(s)" if new_txns else ""))

        # apply authoritative balance
        if pos.get("position_bg") != balance:
            POS_PATH.with_suffix(".json.bak-ylg-sync").write_text(
                POS_PATH.read_text())
            pos["position_bg"] = balance
        # buy lots -> buy_lots provenance (dedupe by date+bg+price)
        lots = pos.setdefault("buy_lots", [])
        for t in new_txns:
            if t["order_id"].startswith("B"):
                dup = any(l.get("date") == iso and
                          abs((l.get("bg") or 0) - t["qty_bg"]) < 0.01 and
                          abs((l.get("usd_bg") or 0) - t["price_usd_bg"]) < 0.01
                          for l in lots)
                if not dup:
                    lots.append({"date": iso, "bg": t["qty_bg"],
                                 "usd_bg": t["price_usd_bg"],
                                 "usd_total": t["usd_total"],
                                 "status": "held",
                                 "evidence": f"YLG stmt {stmt_date} "
                                             f"{t['order_id']}"})
        # ledger log (dedupe by order id)
        with LEDGER_PATH.open("a") as fh:
            for t in new_txns:
                fh.write(json.dumps({
                    "stmt_date": iso, "order_id": t["order_id"],
                    "side": "sell" if t["order_id"].startswith("S")
                            else "buy",
                    "bg": t["qty_bg"], "usd_bg": t["price_usd_bg"],
                    "usd_total": t["usd_total"]},
                    ensure_ascii=False) + "\n")
                seen.add(t["order_id"])
        max_stmt = max(max_stmt, stmt_date)

    if changes:
        POS_PATH.write_text(json.dumps(pos, indent=2, ensure_ascii=False))
        state.update({"last_stmt": max_stmt,
                      "last_run": datetime.now(ICT).isoformat()})
        STATE_PATH.write_text(json.dumps(state, indent=2))
        # notify: ChabaGold group, fallback Tony's Ada DM :8911
        # (same chain as watch.send_tg — a bot outage never silences)
        try:
            sys.path.insert(0, str(Path(__file__).parent))
            import tg_send
            msg = ("YLG auto-sync " + " | ".join(changes))
            resp = tg_send.send_gold_bot(msg)
            ok = bool(resp and resp.get("ok"))
            if not ok:
                r = tg_send.send_relay(8911, msg)
                ok = bool(r and r.get("ok"))
            print(f"applied: {' | '.join(changes)} notify={ok}")
        except Exception as e:
            print(f"applied: {' | '.join(changes)} notify failed: {e}")
    else:
        state.update({"last_stmt": max_stmt,
                      "last_run": datetime.now(ICT).isoformat()})
        STATE_PATH.write_text(json.dumps(state, indent=2))
        print("statements seen but nothing new to apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
