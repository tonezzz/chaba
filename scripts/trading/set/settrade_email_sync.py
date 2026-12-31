#!/usr/bin/env python3
"""settrade-email-sync — TNS Trade Settlement Alert -> live SET positions

Card OPS-2547 (portfolio-pulse Phase B, Tony 2026-12-15: "build now").
Continuous counterpart of the one-time scripts/lab/settrade_email_ingest.py
(OPS-2209): scans tonezzz@hotmail.com via scripts/hotmail-graph.py (Graph
OAuth2, ~/.config/secrets/hotmail-graph.env) for TNS settlement mail and
keeps ~/set-eval/set_positions_live.json honest between monthly
TTB Wealth e-statements.

Signals (same as ingest):
  from ~settrade.com, subject ~"settlement" — "TNS Trade Settlement
  Alert" carries doc rows (CN<digits>=sell proceeds / DN<digits>=buy
  debit) + contract fill rows (S-CN..../B-DN.... symbol qty price ...).
  Confirmed 2026-12: settlement alerts arrive on trade days only —
  last observed trade 2025-10-14, so a quiet scan is NORMAL, not a
  stall. Scan stats are still recorded so silence stays distinguishable
  from a dead feed.

Position merge contract (statement is authoritative baseline):

  baseline   ~/bank-harvest/tns_positions.json — positions as-of the
             statement period end (as_of_month -> last day). Written by
             scripts/tns-estatement-positions.py (~monthly via
             portfolio-pulse job --if-new).
  adjustments  every parsed fill (sync fills.jsonl PLUS the historical
             imports/settrade-email/trades.jsonl) with trade_date AFTER
             the statement period end moves qty: buy +qty, sell -qty.
             Fills on/before period end are already inside the
             statement — ignored.
  marks      qty_live x latest px from the set50_stock_screen.json
             stock table when covered, else Yahoo .BK quote (~15-30min
             delayed, px_src="yahoo-bk"), else statement mkt_price
             (flagged px_src="statement-stale").
  output     ~/set-eval/set_positions_live.json in tns_positions.json
             shape + "sync" provenance block, so consumers can prefer it
             transparently.

Accounts are MERGED across statement sub-accounts (01-203979-0/-1):
email account ids don't map cleanly to statement sub-accounts and the
collateral account holds no securities. Disclosed in coverage.

NOT captured (disclosed, accepted v1): corporate actions between
statements (dividends/splits — dividend notices are a separate mail
class), fills in the gap if the mailbox lost mail, non-SETtrade
brokers.

State: ~/.local/state/settrade-email-sync/state.json — scan watermark,
processed message ids, seen doc_numbers (dedup), run stats.
Off switch: touch ~/.config/settrade-email-sync.off
Env: SETSYNC_GRAPH_PY, SETSYNC_INGEST, SETSYNC_STATE_DIR,
     SETSYNC_OUT_DIR, SETSYNC_GOLD_EVAL, SETSYNC_BANK_HARVEST,
     SETSYNC_SCAN_DAYS (bootstrap window, default 120 — covers the
     post-statement gap), SETSYNC_OVERLAP_H (default 48),
     SETSYNC_MAX_PAGES (default 40).

Runs on tony-dell via settrade-email-sync.timer (ssot.jobs.yml).
Stdlib only; reuses settrade_email_ingest.extract() for parsing.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "SETSYNC_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
INGEST_PY = Path(os.environ.get(
    "SETSYNC_INGEST", REPO / "scripts" / "lab" / "settrade_email_ingest.py"))
STATE_DIR = Path(os.environ.get(
    "SETSYNC_STATE_DIR", HOME / ".local/state/settrade-email-sync"))
STATE_PATH = STATE_DIR / "state.json"
OUT_DIR = Path(os.environ.get("SETSYNC_OUT_DIR", HOME / "set-eval"))
FILLS_PATH = OUT_DIR / "settrade-sync" / "fills.jsonl"
EMAILS_PATH = OUT_DIR / "settrade-sync" / "emails.jsonl"
LIVE_PATH = OUT_DIR / "set_positions_live.json"
GOLD_EVAL = Path(os.environ.get(
    "SETSYNC_GOLD_EVAL", HOME / "gold-eval"))
IMPORT_TRADES = (GOLD_EVAL / "imports" / "settrade-email" / "trades.jsonl")
BANK = Path(os.environ.get(
    "SETSYNC_BANK_HARVEST", HOME / "bank-harvest"))
TNS_PATH = BANK / "tns_positions.json"
SCREEN_JSON = (REPO / "experiments" / "gold-thb-usd-causality" / "data"
               / "set50_stock_screen.json")
OFF_FILE = Path(os.environ.get(
    "SETSYNC_OFF_FILE", HOME / ".config/settrade-email-sync.off"))

ICT = timezone(timedelta(hours=7))
BOOTSTRAP_DAYS = int(os.environ.get("SETSYNC_SCAN_DAYS", "120"))
OVERLAP_H = float(os.environ.get("SETSYNC_OVERLAP_H", "48"))
MAX_PAGES = int(os.environ.get("SETSYNC_MAX_PAGES", "40"))
PAGE_SIZE = 50
MAX_PROCESSED = 2000
MAX_RETRIES = 5

SENDER_RE = re.compile(r"settrade", re.I)
SUBJ_RE = re.compile(r"settlement", re.I)


def say(msg):
    print(f"{datetime.now(ICT):%Y-%m-%d %H:%M} {msg}", flush=True)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_state() -> dict:
    try:
        st = json.loads(STATE_PATH.read_text())
    except Exception:
        st = {}
    st.setdefault("processed", [])
    st.setdefault("seen_docs", [])
    st.setdefault("watermark", None)
    st.setdefault("stats", {"runs": 0, "msgs": 0, "fills": 0,
                            "last_run": None, "last_error": None})
    return st


def save_state(st: dict):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    st["processed"] = st["processed"][-MAX_PROCESSED:]
    st["seen_docs"] = st["seen_docs"][-MAX_PROCESSED:]
    st.pop("seen_docs_set", None)   # derived set — not JSON-safe
    STATE_PATH.write_text(json.dumps(st, indent=1))


# ---- mail scan ------------------------------------------------------------

def scan_inbox(hg, env, since_iso):
    """Page inbox newest->oldest; return (candidate msgs, covered_from).
    covered_from is the oldest receivedDateTime listed when the page cap
    cut the scan, else None."""
    params = urllib.parse.urlencode({
        "$filter": f"receivedDateTime ge {since_iso}",
        "$orderby": "receivedDateTime desc",
        "$top": str(PAGE_SIZE),
        "$select": "id,subject,from,receivedDateTime"})
    url = "me/mailFolders/inbox/messages?" + params
    msgs, covered_from, pages = [], None, 0
    while url and pages < MAX_PAGES:
        if url.startswith("http"):
            data = hg._get_json(url, hg.get_access_token(env))
        else:
            data = hg.graph(env, url)
        batch = data.get("value", [])
        if not batch:
            break
        pages += 1
        msgs.extend(batch)
        oldest = batch[-1].get("receivedDateTime", "")
        if oldest and oldest < since_iso:
            break
        url = data.get("@odata.nextLink")
        if url and pages >= MAX_PAGES:
            covered_from = oldest
    return msgs, covered_from


def fetch_body(hg, env, mid):
    msg = hg.graph(env, "me/messages/" + urllib.parse.quote(
        mid, safe="") + "?$select=body,subject,from,receivedDateTime")
    body = (msg.get("body") or {}).get("content", "")
    return msg, body


# ---- emit -----------------------------------------------------------------

def emit_fills(st: dict, meta: dict, html_text: str, plain_text: str,
               text_body: str, ingest) -> int:
    """Parse one message -> append new fill rows. Returns n_new."""
    docs, contracts, account = ingest.extract(
        html_text, plain_text, text_body)
    rec = {"id": meta["id"], "subject": meta.get("subject"),
           "date": meta.get("date"), "from": meta.get("from"),
           "account": account, "doc_count": len(docs),
           "contract_count": len(contracts),
           "parsed": bool(docs or contracts)}
    EMAILS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with EMAILS_PATH.open("a") as ef:
        ef.write(json.dumps(rec, ensure_ascii=False) + "\n")

    n_new = 0
    new_rows = []
    for d in docs:
        key = d["doc_number"]
        if key in st["seen_docs_set"]:
            continue
        for ct in contracts:
            if not (key in ct["contract"]
                    or ct["contract"].endswith(key[2:])):
                continue
            new_rows.append({
                "source": "hotmail-sync",
                "mailbox_id": meta["id"],
                "email_date": meta.get("date"),
                "account": account,
                "doc_number": key,
                "doc_kind": "sell" if key.startswith("CN") else "buy",
                "contract": ct["contract"],
                "security": ct["security"],
                "trade_date": ingest.dmy_to_iso(d["trade_date_raw"]),
                "settle_date": ingest.dmy_to_iso(d["settle_date_raw"]),
                "quantity": ct["quantity"],
                "unit_price": ct["unit_price"],
                "amount_thb": ct["amount"],
                "fee_comm": ct["fee_comm"],
                "fee_trading": ct["fee_trading"],
                "fee_clearing": ct["fee_clearing"],
                "fee_vat": ct["vat"],
                "net_amount_thb": ct["net_amount"],
                "drcr": d["drcr"],
                "direction": {"C": "sell", "D": "buy"}.get(
                    (d["drcr"] or "").strip().upper()),
            })
    # mark docs seen only when at least the parse ran (doc-level dedup
    # like ingest — a doc with no matching contract still counts as seen)
    for d in docs:
        st["seen_docs_set"].add(d["doc_number"])
        if d["doc_number"] not in st["seen_docs"]:
            st["seen_docs"].append(d["doc_number"])
    if new_rows:
        FILLS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with FILLS_PATH.open("a") as tf:
            for r in new_rows:
                tf.write(json.dumps(r, ensure_ascii=False) + "\n")
        n_new = len(new_rows)
    return n_new


# ---- positions ------------------------------------------------------------

def _iter_fills():
    """All known fills: one-time import + sync fills."""
    for path in (IMPORT_TRADES, FILLS_PATH):
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            try:
                yield json.loads(line)
            except Exception:
                continue


def period_end(as_of_month: str) -> str | None:
    try:
        y, m = (int(x) for x in as_of_month.split("-"))
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        return (nxt - timedelta(days=1)).isoformat()
    except Exception:
        return None


def build_live_positions() -> dict:
    """tns_positions baseline + post-period fills -> live book."""
    tns = {}
    try:
        tns = json.loads(TNS_PATH.read_text())
    except Exception:
        pass
    accounts = tns.get("accounts") or []
    if not accounts:
        return {"ok": False, "reason": "no tns_positions.json baseline"}

    as_of = tns.get("as_of_month")
    pend = period_end(as_of or "")

    # baseline qty per ticker (merged across sub-accounts)
    base = {}
    for a in accounts:
        for p in a.get("positions") or []:
            t = p.get("ticker")
            if not t:
                continue
            e = base.setdefault(t, {"qty": 0.0, "avg_cost": None,
                                    "mkt_price": None, "mkt_value": 0.0,
                                    "stmt_value": 0.0})
            e["qty"] += float(p.get("qty_cf") or 0)
            e["_had_stmt"] = True
            e["mkt_price"] = p.get("mkt_price")
            e["mkt_value"] += float(p.get("mkt_value") or 0)
            e["stmt_value"] += float(p.get("mkt_value") or 0)
            if e["avg_cost"] is None and p.get("avg_cost") is not None:
                e["avg_cost"] = float(p["avg_cost"])

    # screen prices for live marks
    px_map = {}
    try:
        scr = json.loads(SCREEN_JSON.read_text())
        for s in scr.get("stocks") or []:
            if s.get("t") and s.get("px"):
                px_map[s["t"]] = {"px": float(s["px"]),
                                  "zone": s.get("zone"),
                                  "dist_sma": s.get("dist_sma")}
    except Exception:
        pass

    fills_applied = []
    new_ticker_buys = {}   # sec -> [qty, thb] for post-statement buys
    if pend:
        net = {}
        for f in _iter_fills():
            td = f.get("trade_date") or ""
            if not td or td <= pend:
                continue
            sec = f.get("security")
            q = float(f.get("quantity") or 0)
            if not sec or not q:
                continue
            direction = f.get("direction")
            if direction not in ("buy", "sell"):
                direction = ("buy" if f.get("doc_kind") == "buy"
                             else "sell")
            sign = 1.0 if direction == "buy" else -1.0
            net[sec] = net.get(sec, 0.0) + sign * q
            if sign > 0:
                b = new_ticker_buys.setdefault(sec, [0.0, 0.0])
                b[0] += q
                b[1] += q * float(f.get("unit_price") or 0)
            fills_applied.append({"date": td, "ticker": sec,
                                  "dir": direction, "qty": q,
                                  "px": f.get("unit_price"),
                                  "src": f.get("source")})
        for sec, dq in net.items():
            e = base.setdefault(sec, {"qty": 0.0, "avg_cost": None,
                                      "mkt_price": None, "mkt_value": 0.0,
                                      "stmt_value": 0.0})
            e["qty"] += dq
            # avg_cost: statement value stands for baseline names;
            # brand-new tickers get buy-VWAP (approximation disclosed)
            b = new_ticker_buys.get(sec)
            if b and b[0] > 0 and not e.get("_had_stmt"):
                e["avg_cost"] = b[1] / b[0]

    positions = []
    total_mv = 0.0
    n_live_px = 0
    n_yahoo_px = 0
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        from lib import yahoo_quote
    except Exception:
        yahoo_quote = None
    for ticker in sorted(base):
        e = base[ticker]
        q = e["qty"]
        if abs(q) < 0.5:
            continue
        px_info = px_map.get(ticker)
        if px_info:
            px, src = px_info["px"], "screen-eod"
            n_live_px += 1
        elif yahoo_quote is not None and \
                os.environ.get("SETSYNC_NO_YAHOO") != "1":
            # no-login mark fallback: Yahoo .BK (~15-30min delayed in
            # session, last close off-hours) beats a months-stale
            # statement price for names outside the SET50 screen.
            yq = yahoo_quote.last_price(ticker)
            if yq:
                px, src = yq["px"], "yahoo-bk"
                n_yahoo_px += 1
            elif e["mkt_price"]:
                px, src = float(e["mkt_price"]), "statement-stale"
            else:
                px, src = None, "none"
        elif e["mkt_price"]:
            px, src = float(e["mkt_price"]), "statement-stale"
        else:
            px, src = None, "none"
        mv = q * px if px else (e["stmt_value"] if q > 0 else 0.0)
        total_mv += mv
        positions.append({
            "ticker": ticker, "qty": q,
            "avg_cost": e["avg_cost"],
            "mkt_price": px, "px_src": src,
            "mkt_value": mv,
            "status": "S" if q > 0 else "covered",
        })

    n_sync_fills = sum(1 for f in _iter_fills()
                       if f.get("source") == "hotmail-sync")
    return {
        "ok": True,
        "as_of_month": as_of,
        "statement_period_end": pend,
        "generated_at": datetime.now(ICT).isoformat(),
        "accounts": [{
            "account": "merged", "account_type": "all",
            "n_positions": len(positions),
            "mkt_value_thb": total_mv,
            "positions": positions,
        }],
        "total_mkt_value_thb": total_mv,
        "sync": {
            "baseline": "tns_positions.json",
            "fills_applied": len(fills_applied),
            "sync_fills_total": n_sync_fills,
            "live_px_names": n_live_px,
            "yahoo_px_names": n_yahoo_px,
            "fills": fills_applied[-50:],
            "coverage": "statement baseline + settlement fills after "
                        f"{pend}; accounts merged; corporate actions "
                        "not captured; px from set50 screen where "
                        "covered, else Yahoo .BK, else statement marks",
        },
    }


# ---- main -----------------------------------------------------------------

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--positions-only", action="store_true",
                    help="skip mail scan; just rebuild live positions")
    ap.add_argument("--bootstrap-days", type=int, default=None)
    args = ap.parse_args()

    if OFF_FILE.exists():
        say("off-file present — exit")
        return 0

    st = load_state()
    st["seen_docs_set"] = set(st["seen_docs"])
    st["stats"]["runs"] += 1
    st["stats"]["last_run"] = datetime.now(ICT).isoformat()

    n_msg = n_fill = 0
    if not args.positions_only:
        try:
            hg = load_module(GRAPH_PY, "hotmail_graph")
            ingest = load_module(INGEST_PY, "settrade_email_ingest")
            env = hg.load_env()
        except Exception as exc:
            st["stats"]["last_error"] = f"module/env: {exc}"
            say(f"FATAL load: {exc}")
            save_state(st)
            return 1

        days = args.bootstrap_days or BOOTSTRAP_DAYS
        now = datetime.now(timezone.utc)
        if st["watermark"]:
            since = (datetime.fromisoformat(st["watermark"])
                     - timedelta(hours=OVERLAP_H)).strftime(
                         "%Y-%m-%dT%H:%M:%SZ")
        else:
            since = (now - timedelta(days=days)).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        try:
            msgs, covered_from = scan_inbox(hg, env, since)
        except Exception as exc:
            st["stats"]["last_error"] = f"scan: {exc}"
            say(f"scan failed: {exc}")
            save_state(st)
            return 1

        cands = []
        for m in msgs:
            frm = ((m.get("from") or {}).get("emailAddress") or {})
            addr = frm.get("address", "")
            if SENDER_RE.search(addr) and SUBJ_RE.search(
                    m.get("subject") or ""):
                cands.append(m)
        say(f"scan {since} -> {len(msgs)} msgs, {len(cands)} settlement")

        processed = set(st["processed"])
        retries = 0
        for m in cands:
            mid = m.get("id")
            if not mid or mid in processed:
                continue
            try:
                full, html_text = fetch_body(hg, env, mid)
                if "<table" in html_text or "<html" in html_text[:500].lower():
                    ht, pt = html_text, ""
                else:
                    ht, pt = "", html_text
                text_body = ingest.strip_html(ht) if ht else pt
                n = emit_fills(st, {
                    "id": mid,
                    "subject": full.get("subject") or m.get("subject"),
                    "date": full.get("receivedDateTime")
                            or m.get("receivedDateTime"),
                    "from": ((full.get("from") or {})
                             .get("emailAddress") or {}).get("address"),
                }, ht, pt, text_body, ingest)
                n_msg += 1
                n_fill += n
                st["stats"]["msgs"] += 1
                st["stats"]["fills"] += n
                processed.add(mid)
                st["processed"].append(mid)
                time.sleep(0.3)
            except Exception as exc:
                retries += 1
                say(f"msg {mid[:20]}.. failed ({retries}/{MAX_RETRIES}): "
                    f"{exc}")
                if retries >= MAX_RETRIES:
                    processed.add(mid)   # stop retrying poison mail
                    st["processed"].append(mid)
                time.sleep(1.0)

        # watermark: fully covered -> now; page-capped -> oldest seen
        if covered_from is None:
            st["watermark"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            st["watermark"] = covered_from

    live = build_live_positions()
    if live.get("ok"):
        LIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        LIVE_PATH.write_text(json.dumps(live, indent=1,
                                        ensure_ascii=False))
        say(f"positions: {live['accounts'][0]['n_positions']} names, "
            f"~฿{live['total_mkt_value_thb']:,.0f} "
            f"(fills applied={live['sync']['fills_applied']}, "
            f"live-px={live['sync']['live_px_names']} "
            f"yahoo-px={live['sync']['yahoo_px_names']})")
    else:
        say(f"positions FAILED: {live.get('reason')}")

    st["stats"]["last_error"] = None
    save_state(st)
    say(f"done msgs={n_msg} new_fills={n_fill}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
