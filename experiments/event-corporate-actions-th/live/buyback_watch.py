#!/usr/bin/env python3
"""Live corporate-action announcement watcher + CAR resolver (BEN-2588).

Scans the board-api /news-candidates pool for SET newswire disclosures
(feed=="set" — the same surface the catalog study harvested) matching
buyback / rights-issue announcement patterns, appends new events to
~/gold-eval/forecast/buyback_live/events.jsonl, and maintains CARs vs
the SET index + same-sector peer basket as event windows mature.

Conventions mirror experiments/event-corporate-actions-th so the live
cohort is comparable to the study: EW group log-return minus index
log-return, summed over day0 / m5p5 (-5..5) / m5p20 (-5..20) /
m5p60 (-5..60). Anchor = first trading day >= disclosure date, shifted
one day when the disclosure timestamp is >= 16:30 ICT (after the SET
close — the study's date-only anchor counted the pre-announcement day
for evening filings; the live cohort uses the economically correct day).

Run daily on tony-dell (job buyback-watch in ssot.jobs.yml):
  python3 buyback_watch.py [--since YYYY-MM-DD] [--dry-run] [--no-notify]

State (all under --state-dir, default ~/gold-eval/forecast/buyback_live):
  events.jsonl   append-only detections
  car_state.json event_id -> {cars:{window:val|null}, resolved, updated}
  state.json     {last_scan, n_events}
  latest.md      human-readable summary of the run
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

# --- paths -----------------------------------------------------------------
REPO = os.path.expanduser("~/CascadeProjects/chaba")
EXP = os.path.join(REPO, "experiments", "gold-thb-usd-causality")
DATA = os.path.join(EXP, "data")
# chaba-data mirror is canonical for some hosts; prefer it when present.
DATA_ALT = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if os.path.isdir(os.path.join(DATA_ALT, "set_pit_stocks")):
    DATA = DATA_ALT
SECTORS_CSV = os.path.join(DATA, "set_pit_sectors.csv")
INDEX_CSV = os.path.join(DATA, "set.csv")
PIT_DIR = os.path.join(DATA, "set_pit_stocks")

DEFAULT_STATE = os.path.expanduser("~/gold-eval/forecast/buyback_live")
DEFAULT_BOARD_API = "https://idc03.taila0626a.ts.net:10000"
NOTIFY_CARD = os.environ.get("BUYBACK_WATCH_CARD", "BEN-2588")

WINDOWS = {"day0": (0, 0), "m5p5": (-5, 5), "m5p20": (-5, 20),
           "m5p60": (-5, 60)}
CLUSTER_DAYS = 45          # same ticker+type inside this = one program
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
MAX_PEERS = 15
ICT = timezone(timedelta(hours=7))
CLOSE_MIN = 16 * 60 + 30   # 16:30 ICT — disclosures at/after anchor next day

# --- announcement patterns (mirrors harvest_corporate_actions.py) -----------
BUYBACK_ANN = re.compile(r"ซื้อหุ้นคืน")
BUYBACK_EXCL = re.compile(
    r"รายงานผล|ผลการซื้อ|สิ้นสุด|เพิ่มเติม|เลิกโครงการ|ซื้อหุ้นคืนแล้วเสร็จ|"
    r"แต่งตั้ง|ผู้ได้รับมอบ|รายชื่อ|ปิดตลาด|ราคาซื้อ|ช่วงเวลาซื้อ|ผลประกอบ")
RIGHTS_ANN = re.compile(
    r"เสนอขายหุ้นสามัญเพิ่มทุน|อนุมัติ.{0,20}เพิ่มทุน|เพิ่มทุนต่อประชาชน|"
    r"กำหนดสิทธิ|สิทธิในการซื้อหุ้นเพิ่ม|หนังสือเชิญชวน|pro-rata|"
    r"private placement|เสนอขายหุ้นแก่")
RIGHTS_EXCL = re.compile(
    r"เริ่มซื้อขาย|รายงานการใช้เงิน|ใช้เงินเพิ่มทุน|แบบรายงาน|ผลการใช้|"
    r"เงินเพิ่มทุนที่ได้รับ|สิ้นสุด|แบบฟอร์ม|หนังสือชี้แจง")


def classify(title):
    """-> 'buyback' | 'rights' | None (announcement types only)."""
    if BUYBACK_ANN.search(title) and not BUYBACK_EXCL.search(title):
        return "buyback"
    if RIGHTS_ANN.search(title) and not RIGHTS_EXCL.search(title):
        return "rights"
    return None


# --- board-api candidate pool ------------------------------------------------
def fetch_candidates(board_api, since, max_pages=20):
    """Page GET /news-candidates?market=th&state=all&since=..."""
    out = []
    offset = 0
    for _ in range(max_pages):
        q = urllib.parse.urlencode({
            "market": "th", "state": "all", "since": since,
            "limit": 500, "offset": offset})
        url = f"{board_api.rstrip('/')}/news-candidates?{q}"
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))
        cands = body.get("candidates") or []
        out.extend(cands)
        total = body.get("total") or 0
        offset += len(cands)
        if not cands or offset >= total:
            break
        time.sleep(0.3)
    return out


def post_comment(board_api, card, text):
    url = f"{board_api.rstrip('/')}/comment"
    body = json.dumps({"id": card, "from": "chaba", "text": text}).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except Exception as e:  # notification must never kill the run
        print(f"[notify] comment failed: {e}", file=sys.stderr)
        return None


# --- event detection ---------------------------------------------------------
def load_state(state_dir):
    os.makedirs(state_dir, exist_ok=True)
    ev_path = os.path.join(state_dir, "events.jsonl")
    events = []
    seen_cids = set()
    if os.path.exists(ev_path):
        with open(ev_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                events.append(e)
                if e.get("cid"):
                    seen_cids.add(e["cid"])
    st_path = os.path.join(state_dir, "state.json")
    st = {"last_scan": "", "n_events": len(events)}
    if os.path.exists(st_path):
        try:
            st.update(json.load(open(st_path)))
        except ValueError:
            pass
    return events, seen_cids, st


def disclosure_anchor(pub, cand_date):
    """Return (event_date, t0_rule). t0_rule: 'same' | 'next' trading day.

    SET newswire items carry an RFC-2822 pub built from the +07 API
    datetime. Disclosures at/after 16:30 ICT land after the close, so the
    reaction day is the NEXT trading day.
    """
    d = (cand_date or "")[:10]
    try:
        dt = parsedate_to_datetime(pub) if pub else None
    except (TypeError, ValueError):
        dt = None
    if dt is not None:
        try:
            local = dt.astimezone(ICT)
            d = local.date().isoformat()
            if (local.hour * 60 + local.minute) >= CLOSE_MIN:
                return d, "next"
            return d, "same"
        except Exception:
            pass
    return d, "same"


def detect_events(cands, events, seen_cids):
    """Filter candidates -> new event dicts (cluster-deduped)."""
    new = []
    for c in cands:
        # SET newswire disclosures only — authoritative, study-matched.
        if c.get("feed") != "set":
            continue
        title = (c.get("title") or "").strip()
        kind = classify(title)
        if not kind:
            continue
        tickers = [t.upper() for t in (c.get("ticker_hint") or [])]
        ticker = next((t for t in tickers if t not in INDEX_TICKERS), "")
        if not ticker:
            continue
        cid = c.get("cid") or ""
        if cid and cid in seen_cids:
            continue
        event_date, anchor = disclosure_anchor(c.get("pub"), c.get("date"))
        if not re.match(r"\d{4}-\d{2}-\d{2}", event_date or ""):
            continue
        # 45-day program cluster: same ticker+type already recorded?
        dup = False
        ed = date.fromisoformat(event_date)
        for e in events + new:
            if e.get("ticker") != ticker or e.get("type") != kind:
                continue
            try:
                if abs((ed - date.fromisoformat(e["event_date"])).days) \
                        <= CLUSTER_DAYS:
                    dup = True
                    break
            except ValueError:
                continue
        if dup:
            continue
        new.append({
            "id": "", "detected_at": datetime.now(ICT).isoformat(
                timespec="seconds"),
            "event_date": event_date, "anchor": anchor,
            "ticker": ticker, "type": kind, "title": title,
            "url": c.get("url") or "", "cid": cid,
            "status": "open", "cars": {}, "resolved": False,
        })
    return new


# --- CAR engine ---------------------------------------------------------------
def load_index():
    dates, closes = [], []
    with open(INDEX_CSV) as f:
        for r in csv.DictReader(f):
            try:
                dates.append(r["date"])
                closes.append(float(r["close"]))
            except (KeyError, ValueError):
                continue
    rets = [None] + [__import__("math").log(closes[i] / closes[i - 1])
                     for i in range(1, len(closes))]
    return dates, rets


def load_sector_map():
    sec = {}
    try:
        with open(SECTORS_CSV) as f:
            for r in csv.DictReader(f):
                s = (r.get("symbol") or "").strip().upper()
                c = (r.get("sector") or "").strip().upper()
                if s and c:
                    sec[s] = c
    except OSError:
        pass
    return sec


def stock_rets(ticker):
    """date -> log return for one PIT stock file."""
    import math
    path = os.path.join(PIT_DIR, ticker + ".csv")
    if not os.path.exists(path):
        return {}
    out = {}
    prev = None
    with open(path) as f:
        for r in csv.DictReader(f):
            try:
                c = float(r["close"])
            except (KeyError, ValueError):
                continue
            d = (r.get("date") or "")[:10]
            if prev is not None and c > 0 and prev > 0:
                out[d] = math.log(c / prev)
            prev = c
    return out


def group_xs(dates, irets, members_rets):
    """EW mean member log-ret minus index log-ret per index date.
    Returns list aligned to `dates` (None where not computable)."""
    n = len(dates)
    xs = []
    for i, d in enumerate(dates):
        vals = [mr.get(d) for mr in members_rets]
        vals = [v for v in vals if v is not None]
        if not vals or irets[i] is None:
            xs.append(None)
            continue
        xs.append(sum(vals) / len(vals) - irets[i])
    return xs


def window_car(xs, t0, lo, hi, n_dates):
    """Sum xs over [t0+lo, t0+hi]; None if window not fully present."""
    a, b = t0 + lo, t0 + hi
    if a < 0 or b >= n_dates:
        return None, False          # not mature yet
    seg = xs[a:b + 1]
    if any(v is None for v in seg):
        return None, True           # mature but gapped -> null forever
    return sum(seg), True


def update_cars(events, state_dir):
    dates, irets = load_index()
    idate_set = set(dates)
    sectors = load_sector_map()
    by_sector = {}
    for s, c in sectors.items():
        by_sector.setdefault(c, []).append(s)
    have_prices = {t for t in os.listdir(PIT_DIR)
                   if t.endswith(".csv")} if os.path.isdir(PIT_DIR) else set()
    have_prices = {t[:-4] for t in have_prices}

    ret_cache = {}
    car_path = os.path.join(state_dir, "car_state.json")
    car_state = {}
    if os.path.exists(car_path):
        try:
            car_state = json.load(open(car_path))
        except ValueError:
            car_state = {}

    changed = False
    for e in events:
        eid = e.get("id")
        if not eid:
            continue
        # anchor: first index date >= event_date, +1 day if after close
        fut = [i for i, d in enumerate(dates) if d >= e["event_date"]]
        if not fut:
            continue
        t0 = fut[0]
        if e.get("anchor") == "next":
            t0 += 1
            if t0 >= len(dates):
                continue
        # members: affected + sector peers (priced only)
        members = {"affected": [e["ticker"]]}
        peers = [t for t in sorted(by_sector.get(sectors.get(
            e["ticker"], ""), []))
            if t != e["ticker"] and t in have_prices][:MAX_PEERS]
        members["sector_peers"] = peers
        entry = car_state.setdefault(eid, {"cars": {}, "resolved": False})
        entry["t0_date"] = dates[t0] if t0 < len(dates) else None
        entry["n_peers"] = len(peers)
        all_resolved = True
        for gname, tickers in members.items():
            if not tickers:
                continue
            for t in tickers:
                if t not in ret_cache:
                    ret_cache[t] = stock_rets(t)
            mrets = [ret_cache[t] for t in tickers]
            xs = group_xs(dates, irets, mrets)
            for w, (lo, hi) in WINDOWS.items():
                key = f"{gname}.{w}"
                if key in entry["cars"] and entry["cars"][key] is not None:
                    continue
                val, mature = window_car(xs, t0, lo, hi, len(dates))
                if val is not None:
                    entry["cars"][key] = round(val, 6)
                    changed = True
                elif mature:
                    entry["cars"].setdefault(key, None)
                else:
                    all_resolved = False
            # a group with an immature window keeps event unresolved
            for w, (lo, hi) in WINDOWS.items():
                if f"{gname}.{w}" not in entry["cars"]:
                    all_resolved = False
        if all_resolved:
            entry["resolved"] = True
        entry["updated"] = datetime.now(ICT).isoformat(timespec="seconds")
        changed = True
    if changed or True:
        tmp = car_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(car_state, f, ensure_ascii=False, indent=1)
        os.replace(tmp, car_path)
    return car_state


def summarize(events, car_state, new_ids):
    lines = ["# buyback-watch run", ""]
    open_ev = [e for e in events if not e.get("resolved")]
    lines.append(f"events tracked: {len(events)} "
                 f"(open {len(open_ev)}, new this run {len(new_ids)})")
    lines.append("")
    lines.append("| event | date | ticker | type | day0 aff | m5p20 aff | "
                 "m5p20 peers | paired |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for e in events[-15:]:
        c = car_state.get(e.get("id"), {}).get("cars", {})

        def g(k):
            v = c.get(k)
            return f"{v*100:+.2f}%" if isinstance(v, float) else "—"
        aff = c.get("affected.m5p20")
        pea = c.get("sector_peers.m5p20")
        paired = (f"{(aff-pea)*100:+.2f}%"
                  if isinstance(aff, float) and isinstance(pea, float)
                  else "—")
        lines.append(
            f"| {e.get('id','?')} | {e.get('event_date','?')} | "
            f"{e.get('ticker','?')} | {e.get('type','?')} | "
            f"{g('affected.day0')} | {g('affected.m5p20')} | "
            f"{g('sector_peers.m5p20')} | {paired} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", default=DEFAULT_STATE)
    ap.add_argument("--board-api",
                    default=os.environ.get("BOARD_API", DEFAULT_BOARD_API))
    ap.add_argument("--since", default="",
                    help="override scan window start (YYYY-MM-DD)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-notify", action="store_true")
    args = ap.parse_args()

    events, seen_cids, st = load_state(args.state_dir)
    since = args.since or (
        (date.fromisoformat(st["last_scan"]) - timedelta(days=5)
         ).isoformat() if st.get("last_scan") else
        (date.today() - timedelta(days=30)).isoformat())

    cands = fetch_candidates(args.board_api, since)
    print(f"[scan] since={since} candidates={len(cands)}")

    new = detect_events(cands, events, seen_cids)
    if args.dry_run:
        for e in new:
            print("NEW", e["event_date"], e["ticker"], e["type"],
                  e["title"][:70])
        print(f"[dry-run] {len(new)} new events; no writes")
        return

    if new:
        seq = len(events) + 1
        ev_path = os.path.join(args.state_dir, "events.jsonl")
        with open(ev_path, "a") as f:
            for e in new:
                seq += 0
                e["id"] = f"LIVE-{seq:04d}"
                seq += 1
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
                seen_cids.add(e["cid"])
        events.extend(new)
        print(f"[events] +{len(new)} appended")

        if not args.no_notify and os.environ.get("BUYBACK_WATCH_CARD",
                                                 NOTIFY_CARD):
            card = os.environ.get("BUYBACK_WATCH_CARD", NOTIFY_CARD)
            for e in new:
                txt = (f"buyback-watch: new {e['type']} announcement — "
                       f"{e['ticker']} {e['event_date']} "
                       f"(anchor {e['anchor']}): {e['title'][:120]}")
                post_comment(args.board_api, card, txt)

    car_state = update_cars(events, args.state_dir)

    today = date.today().isoformat()
    st["last_scan"] = today
    st["n_events"] = len(events)
    with open(os.path.join(args.state_dir, "state.json"), "w") as f:
        json.dump(st, f, indent=1)

    summary = summarize(events, car_state, {e["id"] for e in new})
    with open(os.path.join(args.state_dir, "latest.md"), "w") as f:
        f.write(summary)
    print(summary)


if __name__ == "__main__":
    main()
