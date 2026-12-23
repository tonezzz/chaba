#!/usr/bin/env python3
"""Harvest KAsset/KBank fund transaction confirmations from Hotmail.

Sources (tonezzz@hotmail.com via Graph, hotmail-graph.py plumbing):
  - ka.cyberinvest@kasikornasset.com  "Confirming investment unit transactions"
    (bilingual table: DD/MM/YYYY BE | Purchase|Redemption | fund name |
     masked account | units | amount | NAV | channel) — authoritative fills
  - ka.cyberinvest Thai acks (ตอบรับคำสั่งซื้อ/ขายคืน/สับเปลี่ยน) — order-level
  - wealthplus@kasikornbank.com confirmations + order acks
  - KPLUS@kasikornbank.com "Acknowledging redemption order" — order-level

Output: kasset_trades.jsonl — one JSON per parsed row/event.

Modes: --delta (daily timer) fetches only mail received since the last
run via Graph $filter; --search refreshes the persistent $search caches
in ~/bank-harvest/kasset-search/ and reprocesses all cached candidates;
no flag reads the caches as-is (legacy).
"""
import glob
import html
import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

ICT = timezone(timedelta(hours=7))
# Outputs + sibling infra live in the bank-harvest data dir, never in
# the repo checkout this script may be run from.
HERE = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
HG_PATH = HERE / "hotmail-graph.py"
SEARCH_DIR = Path("/tmp")
OUT = HERE / "kasset_trades.jsonl"
REPORT = HERE / "kasset_trades_report.txt"
DELTA_STATE = HERE / "kasset-delta-state.json"
SEARCH_DIR_PERSIST = HERE / "kasset-search"
DELTA_OVERLAP = timedelta(minutes=30)
DELTA_FALLBACK = timedelta(days=14)
CACHE_REFRESH_AGE = timedelta(days=7)

spec = importlib.util.spec_from_file_location("hotmail_graph", HG_PATH)
hg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hg)

ICT_EPOCH = 543  # Buddhist era offset


def be_to_ce(y):
    return y - ICT_EPOCH if y > 2400 else y


def norm_text(body_html):
    text = re.sub(r"<[^>]+>", " ", body_html or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_body(env, mid):
    q = urllib.parse.quote(mid, safe="")
    msg = hg.graph(env, "me/messages/" + q +
                   "?$select=subject,from,receivedDateTime,body")
    fr = (msg.get("from") or {}).get("emailAddress", {})
    return {
        "id": msg.get("id"),
        "subject": msg.get("subject") or "",
        "from": (fr.get("address") or "").lower(),
        "date": msg.get("receivedDateTime"),
        "text": norm_text((msg.get("body") or {}).get("content")),
    }


# ---------- parsers ----------
# Each returns list of record dicts. role: confirm|order|ack

RE_CYBER_ROW = re.compile(
    r"(\d{2}/\d{2}/\d{4})\s+(Purchase|Redemption)\s+"
    r"(.+?)\s+([0-9Xx-]+/\d+)\s+"
    r"([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+"
    r"(.+?)(?=\s+\d{2}/\d{2}/\d{4}\s+(?:Purchase|Redemption)|\s+Warning|$)")


def parse_cyber_confirm(text):
    """Bilingual cyberinvest table — English rows: DD/MM/YYYY BE."""
    out = []
    for m in RE_CYBER_ROW.finditer(text):
        d, mth, y = m.group(1).split("/")
        fund, acct, units, amount, nav, channel = (
            m.group(3).strip(), m.group(4), m.group(5), m.group(6),
            m.group(7), m.group(8).strip())
        out.append({
            "role": "confirm", "channel": "k-cyber-invest",
            "date": f"{be_to_ce(int(y)):04d}-{int(mth):02d}-{int(d):02d}",
            "type": m.group(2).lower(), "fund": fund, "account": acct,
            "units": float(units.replace(",", "")),
            "amount": float(amount.replace(",", "")),
            "nav": float(nav.replace(",", "")),
            "pay_channel": channel,
        })
    return out


RE_WP_ROW = re.compile(
    r"(\d{4}-\d{2}-\d{2})\s+(Purchase|Redemption)\s+"
    r"([A-Z][A-Z0-9-]{2,})\s+(\S+)\s+([0-9Xx-]+)\s+"
    r"([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+(\d+)")


def parse_wp_confirm(text):
    """Wealth PLUS confirm: YYYY-MM-DD Type FUND_CODE CHANNEL ACCT
    units amount nav ref. Account may lack the /NN suffix."""
    out = []
    for m in RE_WP_ROW.finditer(text):
        out.append({
            "role": "confirm", "channel": "wealth-plus",
            "date": m.group(1), "type": m.group(2).lower(),
            "fund": m.group(3), "pay_channel": m.group(4),
            "account": m.group(5),
            "units": float(m.group(6).replace(",", "")),
            "amount": float(m.group(7).replace(",", "")),
            "nav": float(m.group(8).replace(",", "")),
            "ref": m.group(9),
        })
    return out


# Unified Thai-table confirm row — covers Thai-only cyberinvest confirms
# AND the Thai section layout shared by Wealth PLUS:
#   date(DD/MM/YYYY BE | YYYY-MM-DD) type(TH|EN) fund+channel account
#   units amount nav
RE_TH_ROW = re.compile(
    r"(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\s+"
    r"(ซื้อ|ขายคืน|Purchase|Redemption)\s+"
    r"(.+?)\s+([0-9Xx]+(?:-[0-9Xx]+){2,}(?:/\d+)?)\s+"
    r"([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)")

TH_TYPE = {"ซื้อ": "buy", "ขายคืน": "sell", "purchase": "buy",
           "redemption": "sell"}
CHANNEL_TAIL = ("K-Cyber Invest", "K PLUS", "KBANK", "ROBO Advisory",
                "Mobile Banking", "K-My Funds")


def _split_fund_channel(blob):
    """'K-WPBALANCED K PLUS' -> ('K-WPBALANCED','K PLUS');
    Thai fund names kept whole when no code found."""
    blob = blob.strip()
    for ch in sorted(CHANNEL_TAIL, key=len, reverse=True):
        if blob.endswith(ch):
            fund = blob[: -len(ch)].strip()
            return fund, ch
    m = re.search(r"([A-Z0-9][A-Z0-9-]*)$", blob)
    if m and len(blob) > len(m.group(1)) + 2:
        fund = blob[: m.start()].strip()
        if fund:
            return fund, m.group(1)
    return blob, None


def _th_date(s):
    if "-" in s:
        return s
    d, mth, y = s.split("/")
    return f"{be_to_ce(int(y)):04d}-{int(mth):02d}-{int(d):02d}"


def parse_th_rows(text, channel):
    out = []
    for m in RE_TH_ROW.finditer(text):
        fund, chan = _split_fund_channel(m.group(3))
        out.append({
            "role": "confirm", "channel": channel,
            "date": _th_date(m.group(1)),
            "type": TH_TYPE.get(m.group(2).lower(), m.group(2).lower()),
            "fund": fund, "pay_channel": chan,
            "account": m.group(4),
            "units": float(m.group(5).replace(",", "")),
            "amount": float(m.group(6).replace(",", "")),
            "nav": float(m.group(7).replace(",", "")),
        })
    return out


# 2013-2014 English confirm rows — different layout:
#   DD/MM/YYYY(BE) Type-phrase FundCode Channel... Account units amount nav
# Type is multi-word ("Auto Redeem", "Switching out"); fund code is the
# first ALL-CAPS token after it.
RE_EN_OLD = re.compile(
    r"(\d{2}/\d{2}/\d{4})\s+([A-Za-z][A-Za-z -]*?)\s+"
    r"([A-Z0-9][A-Z0-9-]{3,})\s+(.+?)\s+"
    r"([0-9Xx]+(?:-[0-9Xx]+){2,}/\d+)\s+"
    r"([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)")

EN_OLD_TYPE = {
    "purchase": "buy", "buy": "buy",
    "redemption": "sell", "redeem": "sell", "auto redeem": "sell",
    "switching out": "switch_out", "switching in": "switch_in",
    "switch out": "switch_out", "switch in": "switch_in",
    "switch-out": "switch_out", "switch-in": "switch_in",
}


def parse_en_old(text):
    out = []
    for m in RE_EN_OLD.finditer(text):
        d, mth, y = m.group(1).split("/")
        t = re.sub(r"\s+", " ", m.group(2)).strip().lower()
        out.append({
            "role": "confirm", "channel": "k-cyber-invest",
            "date": f"{be_to_ce(int(y)):04d}-{int(mth):02d}-{int(d):02d}",
            "type": EN_OLD_TYPE.get(t, t), "type_raw": m.group(2).strip(),
            "fund": m.group(3), "pay_channel": m.group(4).strip(),
            "account": m.group(5),
            "units": float(m.group(6).replace(",", "")),
            "amount": float(m.group(7).replace(",", "")),
            "nav": float(m.group(8).replace(",", "")),
        })
    return out


RE_FIELD = re.compile(r"(Transaction Type|Fund Code|Fund Account Number|"
                      r"Transaction Date|Amount(?: \(Baht\)| \(THB\))?|"
                      r"Total Amount \(Baht\)|Price as of|"
                      r"Transaction Number):\s*([^\n]+?)(?=\s+[A-Z][a-zA-Z ]+:|$)")

RE_SWITCH = re.compile(
    r"Switch out Fund.*?Fund Code:\s*(\S+).*?"
    r"Switch in Fund.*?Fund Code:\s*(\S+).*?"
    r"Amount:\s*([\d,]+\.\d+)", re.S)


def parse_order_ack(text):
    """K PLUS / Wealth PLUS order acks — field-style English section."""
    fields = {}
    for m in RE_FIELD.finditer(text):
        fields.setdefault(m.group(1), m.group(2).strip())
    ttype = fields.get("Transaction Type", "")
    if not ttype:
        return []
    tdate = fields.get("Transaction Date", "")
    dm = re.match(r"(\d{2}/\d{2}/\d{4})", tdate)
    date = (f"{dm.group(1)[6:]}-{dm.group(1)[3:5]}-{dm.group(1)[:2]}"
            if dm else None)
    amt = None
    for k in ("Amount (Baht)", "Amount (THB)", "Total Amount (Baht)",
              "Amount"):
        if k in fields:
            am = re.search(r"([\d,]+\.\d+)", fields[k])
            if am:
                amt = float(am.group(1).replace(",", ""))
                break
    side = ("buy" if re.search(r"purchase|subscription|buy", ttype, re.I)
            else "sell" if re.search(r"redeem|redemption|sell", ttype, re.I)
            else None)
    chan = ("k-plus" if "Acknowledging" in text or "K PLUS" in ttype
            else "wealth-plus")
    if not (side and date):
        return []
    return [{
        "role": "order", "channel": chan, "date": date,
        "type": side, "fund": fields.get("Fund Code"),
        "txn_no": fields.get("Transaction Number"),
        "amount": amt, "order_type": ttype,
    }]


def _ack_fields(text):
    fields = {}
    for m in RE_FIELD.finditer(text):
        fields.setdefault(m.group(1), m.group(2).strip())
    return fields


def _ack_date(fields):
    dm = re.match(r"(\d{2}/\d{2}/\d{4})", fields.get("Transaction Date", ""))
    return (f"{dm.group(1)[6:]}-{dm.group(1)[3:5]}-{dm.group(1)[:2]}"
            if dm else None)


# Thai-language K PLUS switch ack (seen 2026-12-22): labels run
# inline in one normalized blob — วันที่ทำรายการ / เลขที่รายการ /
# กองทุนที่สับเปลี่ยนออก|เข้า sections / จำนวนหน่วย. No baht amount
# is stated; units are the out-leg quantity.
RE_TH_SWITCH = re.compile(
    r"วันที่ทำรายการ:\s*(\d{2}/\d{2}/\d{4})"
    r".*?เลขที่รายการ:\s*(\S+)"
    r".*?สับเปลี่ยนออก.*?กองทุน:\s*(K-[A-Z0-9-]+)"
    r".*?สับเปลี่ยนเข้า.*?กองทุน:\s*(K-[A-Z0-9-]+)"
    r"(?:.*?จำนวนหน่วย:\s*([\d,]+\.\d+))?", re.S)


def _parse_switch_ack_th(text):
    m = RE_TH_SWITCH.search(text)
    if not m:
        return []
    d, mth, y = m.group(1).split("/")
    return [{
        "role": "order", "channel": "k-plus",
        "date": f"{be_to_ce(int(y)):04d}-{int(mth):02d}-{int(d):02d}",
        "type": "switch",
        "fund_out": m.group(3), "fund_in": m.group(4),
        "txn_no": m.group(2),
        "units": (float(m.group(5).replace(",", ""))
                  if m.group(5) else None),
        "amount": None,
        "order_type": "สับเปลี่ยนกองทุน", "lang": "th",
    }]


def parse_switch_ack(text):
    """K PLUS 'Acknowledging fund switching order'."""
    # NB: RE_FIELD truncates multi-word Transaction Type values — the
    # subject-routed dispatch already guarantees this is a switch ack.
    fields = _ack_fields(text)
    m = RE_SWITCH.search(text)
    if m:
        return [{
            "role": "order", "channel": "k-plus",
            "date": _ack_date(fields), "type": "switch",
            "fund_out": m.group(1), "fund_in": m.group(2),
            "amount": float(m.group(3).replace(",", "")),
            "txn_no": fields.get("Transaction Number"),
            "order_type": fields.get("Transaction Type"),
        }]
    return _parse_switch_ack_th(text)


def parse_open_ack(text):
    """K PLUS 'Acknowledging of new fund opening'."""
    # NB: RE_FIELD truncates multi-word Transaction Type values — the
    # subject-routed dispatch already guarantees this is an open ack.
    fields = _ack_fields(text)
    if not (fields.get("Fund Code") or fields.get("Transaction Number")):
        return []
    return [{
        "role": "order", "channel": "k-plus",
        "date": _ack_date(fields), "type": "open",
        "fund": fields.get("Fund Code"),
        "txn_no": fields.get("Transaction Number"),
        "order_type": fields.get("Transaction Type"),
    }]


def parse_thai_ack(text, subject):
    """Best-effort order-ack extraction across 2013-2017 layout variants.
    Everything flagged review — confirms carry the authoritative data."""
    out = []
    dm = re.search(r"(\d{2}/\d{2}/\d{4})", text)
    if not dm:
        return out
    d, mth, y = dm.group(1).split("/")
    date = f"{be_to_ce(int(y)):04d}-{int(mth):02d}-{int(d):02d}"
    accts = re.findall(r"[0-9Xx]+(?:-[0-9Xx]+){2,}(?:/\d+)?", text)
    nums = re.findall(r"[\d,]+\.\d+", text)
    stype = ("switch" if "สับเปลี่ยน" in subject
             else "buy" if "ซื้อ" in subject
             else "sell" if "ขายคืน" in subject else None)
    if not stype:
        return out
    out.append({
        "role": "order", "channel": "k-cyber-invest", "date": date,
        "type": stype, "account": accts[0] if accts else None,
        "nums": nums[:4], "n_accounts": len(accts),
        "review": True, "raw": subject,
    })
    return out


def classify(msg):
    s = msg["subject"]
    fr = msg["from"]
    if isinstance(fr, dict):      # raw Graph message shape
        fr = ((fr.get("emailAddress") or {}).get("address") or ""
              ).lower()
    else:
        fr = str(fr).lower()
    if "cyberinvest" in fr or "kasikornasset.com" in fr:
        if "Confirming investment" in s:
            return "cyber_confirm"
        return "thai_ack"
    if "wealthplus" in fr:
        if "Confirming investment" in s:
            return "wp_confirm"
        return "wp_ack"
    if "kplus@" in fr:
        sl = (msg.get("subject") or "").lower()
        if "switching" in sl:
            return "kplus_switch"
        if "opening" in sl:
            return "kplus_open"
        if "purchase" in sl:
            return "kplus_purchase"
        return "kplus_ack"
    return None


SEARCH_QUERIES = [
    "from:kasikornasset.com",
    "from:wealthplus@kasikornbank.com",
    "from:kplus@kasikornbank.com",
    "K-Cyber Invest",
    "Confirming investment unit transactions",
]


def run_searches(env):
    """Refresh Graph search caches into BANK_HARVEST_DIR/kasset-search/.

    The ad-hoc /tmp/kasset_*.json caches are ephemeral; the weekly job
    needs persistent, self-refreshing ones.
    """
    outdir = HERE / "kasset-search"
    outdir.mkdir(exist_ok=True)
    for q in SEARCH_QUERIES:
        slug = re.sub(r"[^A-Za-z0-9]+", "_", q)[:40]
        path = ("me/messages?$search=" + urllib.parse.quote(f'"{q}"') +
                "&$top=100&$select=id,subject,from,receivedDateTime,isRead")
        try:
            msgs = hg.graph_list(env, path, 100)
        except BaseException as e:   # hg sys.exits on HTTP errors
            print(f"  search {q!r} failed: {e}", file=sys.stderr)
            continue
        (outdir / f"kasset_{slug}.json").write_text(json.dumps(msgs))
        print(f"  search {q!r}: {len(msgs)} msgs")
    return outdir


def load_cached_msgs():
    """Union of persistent search caches + legacy /tmp caches."""
    msgs = {}
    for f in (glob.glob(str(SEARCH_DIR_PERSIST / "kasset_*.json")) +
              glob.glob(str(SEARCH_DIR / "kasset_*.json"))):
        try:
            for m in json.load(open(f)):
                msgs[m["id"]] = m
        except Exception:
            pass
    return msgs


def _delta_since():
    """Watermark for the delta query: last successful run minus overlap.

    Falls back to DELTA_FALLBACK when no state exists (first delta run
    after the weekly->daily switch) so recent mail is still caught.
    """
    try:
        last = datetime.fromisoformat(
            json.loads(DELTA_STATE.read_text())["last_run"])
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except Exception:
        last = datetime.now(timezone.utc) - DELTA_FALLBACK
    return last - DELTA_OVERLAP


def fetch_delta(env):
    """Messages received since the last delta run, via $filter — no
    $search, no body refetch of the whole candidate pool."""
    since = _delta_since()
    params = urllib.parse.urlencode({
        "$filter": f"receivedDateTime ge {since.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "$top": "200",
        "$select": "id,subject,from,receivedDateTime,isRead",
        "$orderby": "receivedDateTime asc",
    })
    found = hg.graph_list(env, "me/messages?" + params, 1000)
    msgs = {m["id"]: m for m in found if m.get("id")}
    print(f"  delta since {since.isoformat()}: {len(msgs)} msgs")
    return msgs


def refresh_searches_if_stale(env):
    """Weekly cache refresh: the persistent $search caches feed the
    abort-guard and manual --search runs; refresh when >7d old so the
    daily delta run stays cheap."""
    caches = list(SEARCH_DIR_PERSIST.glob("kasset_*.json"))
    newest = max((c.stat().st_mtime for c in caches), default=0)
    if time.time() - newest > CACHE_REFRESH_AGE.total_seconds():
        print("  search caches stale (>7d) — refreshing")
        run_searches(env)


def save_delta_state(run_started):
    DELTA_STATE.write_text(json.dumps(
        {"last_run": run_started.strftime("%Y-%m-%dT%H:%M:%SZ")}))


def merge_existing(recs):
    """Multiset union of fresh recs with existing OUT — never lose rows
    when a search returns fewer hits, and preserve legitimately repeated
    rows (one email can yield identical rows from two body tables)."""
    if not OUT.exists():
        return recs
    key = lambda r: (r.get("src_id"), r.get("date"), r.get("fund"),
                     r.get("type"), r.get("units"), r.get("nav"),
                     r.get("amount"))
    pools = {}
    for line in OUT.read_text().splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        pools.setdefault(key(r), []).append(r)
    new_by_key = {}
    for r in recs:
        new_by_key.setdefault(key(r), []).append(r)
    merged = []
    for k, olds in pools.items():
        take = olds[:]
        extra = new_by_key.get(k, [])
        if len(extra) > len(take):
            take = extra          # fresh parse saw more copies
        merged.extend(take)
    for k, rs in new_by_key.items():
        if k not in pools:
            merged.extend(rs)
    return sorted(merged,
                  key=lambda r: (r.get("date") or "",
                                 r.get("fund") or ""))


def main():
    run_started = datetime.now(timezone.utc)
    env = hg.load_env()
    args = set(sys.argv[1:])
    search = "--search" in args
    delta = "--delta" in args
    if search:
        sdir = run_searches(env)
        msgs = load_cached_msgs()
    elif delta:
        refresh_searches_if_stale(env)
        msgs = fetch_delta(env)
    else:
        msgs = load_cached_msgs()

    # filter candidates: fund-trade senders, drop newsletters/apps
    DROP_SUBJ = ("Fun Fun", "ปิดปรับปรุง", "เลื่อนกำหนดการ", "Statement",
                 "Account Application", "e-Newsletter")
    cands = []
    for m in msgs.values():
        fr = ((m.get("from") or {}).get("emailAddress", {})
              .get("address") or "").lower()
        subj = m.get("subject") or ""
        if not any(d in fr for d in
                   ("kasikornasset.com", "wealthplus@kasikornbank.com",
                    "kplus@kasikornbank.com")):
            continue
        if "enews" in fr or any(d in subj for d in DROP_SUBJ):
            continue
        cands.append(m)
    print(f"candidates: {len(cands)}")
    if not cands and not delta and OUT.exists() \
            and OUT.stat().st_size > 0:
        print(f"ABORT: 0 candidates but {OUT} has data — "
              "search caches missing/stale; refusing to overwrite. "
              "Re-run with --search to refresh.", file=sys.stderr)
        sys.exit(2)

    recs, failures = [], []
    for i, m in enumerate(sorted(cands, key=lambda x: x["receivedDateTime"])):
        kind = classify(m)
        try:
            msg = fetch_body(env, m["id"])
        except Exception as e:
            failures.append((m.get("receivedDateTime", "")[:10] + " " +
                             (m.get("subject") or ""), str(e)[:80]))
            continue
        msg["kind"] = kind
        parsed = []
        if kind == "cyber_confirm":
            parsed = (parse_cyber_confirm(msg["text"])
                      or parse_en_old(msg["text"])
                      or parse_th_rows(msg["text"], "k-cyber-invest"))
        elif kind == "wp_confirm":
            parsed = (parse_wp_confirm(msg["text"])
                      or parse_th_rows(msg["text"], "wealth-plus"))
        elif kind == "kplus_switch":
            parsed = parse_switch_ack(msg["text"])
        elif kind == "kplus_open":
            parsed = parse_open_ack(msg["text"])
        elif kind in ("wp_ack", "kplus_ack", "kplus_purchase"):
            parsed = parse_order_ack(msg["text"])
        elif kind == "thai_ack":
            parsed = parse_thai_ack(msg["text"], msg["subject"])
        for r in parsed:
            if r.get("fund"):
                f = r["fund"]
                for tail in (" K-Cyber Invest", " K PLUS", " KBANK",
                             " Internet", " Mobile Banking"):
                    if f.endswith(tail):
                        f = f[: -len(tail)]
                r["fund"] = f.strip() or r["fund"]
            r.update({"src_subject": msg["subject"],
                      "src_date": msg["date"], "src_id": m["id"]})
        if not parsed:
            failures.append((m.get("receivedDateTime", "")[:10] + " " +
                             msg["subject"], f"[{kind}] no rows parsed"))
        recs.extend(parsed)
        if (i + 1) % 20 == 0:
            print(f"  {i+1}/{len(cands)}...")

    # merge with existing OUT — a partial search must never drop rows
    merged = merge_existing(recs)
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                             for r in merged) + "\n")
    if delta:
        save_delta_state(run_started)
    print(f"\nwrote {len(merged)} records ({len(recs)} new) -> {OUT}")
    print(f"unparsed/failed: {len(failures)}")
    for s, why in failures[:30]:
        print(f"  FAIL {s[:60]} :: {why}")


if __name__ == "__main__":
    main()
