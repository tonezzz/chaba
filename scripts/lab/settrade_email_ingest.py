#!/usr/bin/env python3
"""settrade_email_ingest.py — extract TNS Trade Settlement Alerts from
hotmail (MS Graph) + gmail into normalized trades JSONL.

Card: settrade-email-ingestion-extract-tns-tra-d10bbc (OPS-2209).
Runbook convention (docs/runbooks/investment-data-sources-kasset-set.md):
output stays local under ~/gold-eval/imports/ — personal financial data,
never committed.

Sources:
  hotmail  tonezzz@hotmail.com — index-driven from ~/hotmail-meta.jsonl
           (subject~settlement + from~settrade), live $search fallback for
           ids that 404 (folder-moved messages get new Graph ids).
  gmail    tonezzzz@gmail.com — gmail.py mail-search from:settrade.com,
           subject filtered client-side.

Email format (Thanachart Securities via SET TNS):
  doc rows:      CN<digits> | DN<digits>  trade_date settle_date net drcr status
                 CN = credit note (sale proceeds), DN = debit note (buy pay)
  contract rows: S-CN<digits> | B-DN<digits>  symbol qty price amount
                 comm trading clearing vat net   (DN nets are negative)
  One email may carry several docs and several fill rows per contract.

Usage:
  python3 scripts/lab/settrade_email_ingest.py [--hotmail-only|--gmail-only]
                                               [--out DIR]
"""
import argparse
import base64
import html as ihtml
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

CHABA = Path(__file__).resolve().parents[2]
OUT = Path.home() / "gold-eval/imports/settrade-email"
HOTMAIL_INDEX = Path.home() / "hotmail-meta.jsonl"


# ---------------------------------------------------------------- HTML tables
class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._in_table = 0
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._in_table += 1
            if self._in_table == 1:
                self.tables.append([])
        elif self._in_table and tag == "tr":
            self._row = []
        elif self._in_table and tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self._in_table:
            self._in_table -= 1
        elif self._in_table and tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
        elif self._in_table and tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("\xa0", " ").strip()
    if not s or s in ("-", "–"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


N = r"-?[\d,]+(?:\.\d+)?"
DOC_RE = re.compile(
    r"\b([A-Z]{2})(\d{6,})\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})"
    r"\s+(" + N + r")\s+([CD])\b")
CONTRACT_RE = re.compile(
    r"([A-Z])-([A-Z]{2})(\d+)\s+([A-Za-z0-9&.\-]+?)\s+"
    + N + r"\s+" + N + r"\s+" + N + r"\s+" + N + r"\s+" + N + r"\s+" + N + r"\s+" + N)


def regex_parse(text):
    docs, contracts = [], []
    for m in DOC_RE.finditer(text):
        docs.append({
            "doc_number": m.group(1) + m.group(2),
            "trade_date_raw": m.group(3),
            "settle_date_raw": m.group(4),
            "net_amount": num(m.group(5)),
            "drcr": m.group(6),
            "status": None,
            "raw_cells": list(m.groups()),
        })
    for m in CONTRACT_RE.finditer(text):
        g = m.groups()
        contracts.append({
            "contract": g[0] + "-" + g[1] + g[2],
            "security": g[3],
            "quantity": num(g[4]),
            "unit_price": num(g[5]),
            "amount": num(g[6]),
            "fee_comm": num(g[7]),
            "fee_trading": num(g[8]),
            "fee_clearing": num(g[9]),
            "vat": num(g[10]),
            "net_amount": num(g[11]),
            "raw_cells": list(g),
        })
    return docs, contracts


def extract_tables(html_text):
    docs, contracts = [], []
    p = TableParser()
    p.feed(html_text)
    for table in p.tables:
        for cells in table:
            if not cells:
                continue
            c0 = cells[0]
            if re.match(r"^[A-Z]-[A-Z]{2}\d+", c0):
                vals = [num(c) for c in cells[2:]]
                contracts.append({
                    "contract": c0,
                    "security": cells[1] if len(cells) > 1 else None,
                    "quantity": vals[0] if len(vals) > 0 else None,
                    "unit_price": vals[1] if len(vals) > 1 else None,
                    "amount": vals[2] if len(vals) > 2 else None,
                    "fee_comm": vals[3] if len(vals) > 3 else None,
                    "fee_trading": vals[4] if len(vals) > 4 else None,
                    "fee_clearing": vals[5] if len(vals) > 5 else None,
                    "vat": vals[6] if len(vals) > 6 else None,
                    "net_amount": vals[7] if len(vals) > 7 else None,
                    "raw_cells": cells,
                })
            elif re.match(r"^[A-Z]{2}\d+", c0):
                docs.append({
                    "doc_number": c0,
                    "trade_date_raw": cells[1] if len(cells) > 1 else None,
                    "settle_date_raw": cells[2] if len(cells) > 2 else None,
                    "net_amount": num(cells[3]) if len(cells) > 3 else None,
                    "drcr": cells[4] if len(cells) > 4 else None,
                    "status": cells[5] if len(cells) > 5 else None,
                    "raw_cells": cells,
                })
    return docs, contracts


def extract(html_text, plain_text, text_body):
    docs, contracts = extract_tables(html_text)
    if not docs and not contracts:
        docs, contracts = regex_parse(text_body or plain_text or "")
    account = None
    for src in (text_body, plain_text):
        m = re.search(r"หมายเลข\s*(\d{5,})", src or "")
        if m:
            account = m.group(1)
            break
    return docs, contracts, account


def dmy_to_iso(s):
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", str(s or ""))
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def strip_html(h):
    h = re.sub(r"<br\s*/?>", "\n", h, flags=re.I)
    h = re.sub(r"</(p|div|tr|td|table|li|h\d)>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", " ", h)
    h = ihtml.unescape(h).replace("&nbsp;", " ")
    return re.sub(r"[ \t]+", " ", h)


def gmail_bodies(payload):
    html, plain = "", ""

    def walk(part):
        nonlocal html, plain
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data:
            try:
                txt = base64.urlsafe_b64decode(data + "==").decode(
                    "utf-8", "replace")
            except Exception:
                txt = ""
            if mime == "text/html" and not html:
                html = txt
            elif mime == "text/plain" and not plain:
                plain = txt
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    return html, plain


def gmail_header(payload, name):
    for h in payload.get("headers", []) or []:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


# ------------------------------------------------------------------- emit
def emit(msg_meta, html_text, plain_text, text_body, state):
    mid = msg_meta["id"]
    src = msg_meta["source"]
    rawdir = state["raw"] / src
    rawdir.mkdir(parents=True, exist_ok=True)
    body = html_text or plain_text or text_body
    suffix = "html" if "<table" in (html_text or "") else "txt"
    (rawdir / f"{mid}.{suffix}").write_text(body)

    docs, contracts, account = extract(html_text, plain_text, text_body)
    rec = {"id": mid, "source": src, "subject": msg_meta.get("subject"),
           "date": msg_meta.get("date"), "from": msg_meta.get("from"),
           "account": account, "doc_count": len(docs),
           "contract_count": len(contracts), "parsed": bool(docs or contracts),
           "method": "table" if "<table" in (html_text or "") else "regex"}
    state["emails"].write(json.dumps(rec, ensure_ascii=False) + "\n")
    state["n_msg"] += 1
    for d in docs:
        key = d["doc_number"]
        if key in state["seen_docs"]:
            continue
        state["seen_docs"].add(key)
        state["n_doc"] += 1
        for ct in contracts:
            if not (key in ct["contract"] or
                    ct["contract"].endswith(key[2:])):
                continue
            state["n_contract"] += 1
            row = {
                "source": src, "mailbox_id": mid,
                "email_date": msg_meta.get("date"),
                "account": account,
                "doc_number": key,
                "doc_kind": "sell" if key.startswith("CN") else "buy",
                "contract": ct["contract"],
                "security": ct["security"],
                "trade_date": dmy_to_iso(d["trade_date_raw"]),
                "settle_date": dmy_to_iso(d["settle_date_raw"]),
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
            }
            state["trades"].write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"[{src}] {str(msg_meta.get('date',''))[:10]} "
          f"docs={len(docs)} contracts={len(contracts)} "
          f"acct={account} {str(msg_meta.get('subject',''))[:35]}", flush=True)


# ---------------------------------------------------------------- fetchers
def run(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, text=True,
                          cwd=CHABA, timeout=timeout)


def fetch_hotmail(state):
    """Index-driven; live-search fallback for ids that 404."""
    targets = []
    if HOTMAIL_INDEX.exists():
        for l in HOTMAIL_INDEX.open():
            try:
                m = json.loads(l)
            except Exception:
                continue
            if ("settlement" in str(m.get("subject", "")).lower()
                    and "settrade" in str(m.get("from", "")).lower()):
                targets.append(m)
    targets.sort(key=lambda m: m.get("date", ""))
    print(f"hotmail index targets: {len(targets)}")

    def read(mid):
        rr = run(["python3", str(CHABA / "scripts/hotmail-graph.py"),
                  "mail-read", mid, "--full", "--json"], timeout=60)
        try:
            return json.loads(rr.stdout)
        except Exception:
            return None

    missed = []
    for t in targets:
        m = read(t["id"])
        if m is None:
            missed.append(t)
            continue
        _emit_hotmail(m, t, state)
        time.sleep(0.25)

    # fallback: live search for index-404 messages (folder moves re-id them)
    if missed:
        wanted = {str(t.get("date", ""))[:10] for t in missed}
        r = run(["python3", str(CHABA / "scripts/hotmail-graph.py"),
                 "mail-search", "TNS Trade Settlement", "-n", "60",
                 "--json"], timeout=120)
        try:
            hits = json.loads(r.stdout)
        except Exception:
            hits = []
        cands = [h for h in hits
                 if h.get("subject") == "TNS Trade Settlement Alert"
                 and h.get("receivedDateTime", "")[:10] in wanted]
        got = set()
        for h in cands:
            dt = h["receivedDateTime"][:10]
            got.add(dt)
            m = read(h["id"])
            if m:
                _emit_hotmail(m, {"date": h.get("receivedDateTime"),
                                  "subject": h.get("subject"),
                                  "from": ((h.get("from") or {})
                                           .get("emailAddress") or {})
                                  .get("address")}, state)
            time.sleep(0.3)
        still = wanted - got
        if still:
            print("hotmail UNRECOVERED:", sorted(still))


def _emit_hotmail(m, fallback_meta, state):
    body = m.get("body") or {}
    content = body.get("content", "")
    if "<table" in content or "<html" in content[:500].lower():
        html_text, plain_text = content, ""
    else:
        html_text, plain_text = "", content
    text_body = strip_html(html_text) if html_text else plain_text
    emit({"id": m.get("id"), "source": "hotmail",
          "subject": m.get("subject") or fallback_meta.get("subject"),
          "date": m.get("receivedDateTime") or fallback_meta.get("date"),
          "from": ((m.get("from") or {}).get("emailAddress") or {})
                  .get("address") or fallback_meta.get("from")},
         html_text, plain_text, text_body, state)


def fetch_gmail(state):
    gmail_py = CHABA / "scripts/gmail.py"
    r = run(["python3", str(gmail_py), "mail-search",
             "from:settrade.com", "--max", "500", "--json"], timeout=180)
    try:
        gmsgs = json.loads(r.stdout)
    except Exception:
        print("gmail search failed:", r.stdout[:300], r.stderr[:300])
        gmsgs = []
    gmsgs = [m for m in gmsgs
             if "settlement" in (m.get("subject") or "").lower()]
    print(f"gmail settlement candidates: {len(gmsgs)}")
    for m in gmsgs:
        mid = m["id"]
        rr = run(["python3", str(gmail_py), "mail-read", mid,
                  "--full", "--json"], timeout=60)
        try:
            gm = json.loads(rr.stdout)
        except Exception:
            print("gmail read fail", mid, rr.stderr[:120])
            continue
        payload = gm.get("payload", {})
        html_text, plain_text = gmail_bodies(payload)
        text_body = strip_html(html_text) if html_text else plain_text
        emit({"id": mid, "source": "gmail",
              "subject": m.get("subject"),
              "date": time.strftime(
                  "%Y-%m-%dT%H:%M:%S%z",
                  time.localtime(int(gm.get("internalDate", 0)) / 1000)),
              "from": gmail_header(payload, "from")},
             html_text, plain_text, text_body, state)
        time.sleep(0.25)


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hotmail-only", action="store_true")
    ap.add_argument("--gmail-only", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--resume", action="store_true",
                    help="append to existing jsonl, dedupe by doc_number")
    args = ap.parse_args()

    out = Path(args.out)
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    mode = "a" if args.resume else "w"
    emails_f = open(out / "emails.jsonl", mode)
    trades_f = open(out / "trades.jsonl", mode)

    seen = set()
    if args.resume and (out / "trades.jsonl").exists():
        for l in open(out / "trades.jsonl"):
            try:
                seen.add(json.loads(l)["doc_number"])
            except Exception:
                pass
    state = {"emails": emails_f, "trades": trades_f, "seen_docs": seen,
             "raw": raw, "n_msg": 0, "n_doc": 0, "n_contract": 0}

    if not args.gmail_only:
        fetch_hotmail(state)
    if not args.hotmail_only:
        fetch_gmail(state)

    emails_f.close()
    trades_f.close()
    print(f"DONE msgs={state['n_msg']} docs={state['n_doc']} "
          f"contracts={state['n_contract']}")


if __name__ == "__main__":
    main()
