#!/usr/bin/env python3
"""contract_scan.py — match contract events to the watch universe and
emit the daily contract-intel report.

Card contract-intelligence-pipeline-governmen-b10102 (OPS-2449).
Advisory only — output informs verdicts/studies, never trades.

MATCHING (three paths, unioned into related_symbols):
  1. direct   — collector already tagged the symbol (SET news items
                carry symbol=; RSS/scan name-matching below)
  2. names    — event text (headline + winner + issuer) substring-
                matched against each universe symbol's EN core name
                and TH name (set_names.json cache filled by
                contract_set_news.py; Thai award-winner strings like
                'บริษัท ซีเค จำกัด' hit here)
  3. sectors  — events with no symbol match still aggregate into the
                sector-activity tables (the linkage-thesis feature)

Universe tiers (contract_universe.json):
  held         vi-paper-ledger positions
  verdict_*    human verdicts buy|watch in assessments
  watch_peer   watch_peers of verdict assessments
  assessed     remaining assessed names

OUTPUT:
  docs/reports/contract-intel-<date>.{md,json}   committed artifacts
  data/contract-intel/contract_events.jsonl      flat export (always)
  data/contract-intel/alert_state.json           inbox-alert dedupe

WATCH SURFACE: held/watch-verdict symbol hits with value_thb >=
--alert-min-thb (default 100M) in the last --alert-days (7) post ONE
deduped focus-inbox entry via board-api /inbox (same door as
vi-paper-monitor.py). --no-alert for dry runs.

Usage:
  python3 contract_scan.py [--days 45] [--alert-min-thb 100000000]
      [--no-alert] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_store as store  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
LIVE = Path(__file__).resolve().parent
REPORT_DIR = ROOT / "docs" / "reports"
UNIVERSE = LIVE / "contract_universe.json"
SOURCES = LIVE / "contract_sources.json"
NAMES_CACHE = store.HOME / "set_names.json"
PIT_SECTORS = (ROOT / "experiments" / "gold-thb-usd-causality" /
               "data" / "set_pit_sectors.csv")
ALERT_STATE = store.HOME / "alert_state.json"
INBOX_API = os.environ.get(
    "CHABA_BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")

LEGAL_SUFFIX = re.compile(
    r"\b(public company limited|pcl|plc|company limited|co\.,?\s*ltd\.?|"
    r"limited|ltd\.?|inc\.?|corp\.?|corporation)\b", re.I)


def load_universe():
    return json.loads(UNIVERSE.read_text())["symbols"]


def load_names():
    if NAMES_CACHE.exists():
        try:
            return json.loads(NAMES_CACHE.read_text())
        except Exception:
            pass
    return {}


def load_pit_sectors():
    """symbol -> {sector, industry} from the gold-thb PIT sectors CSV
    (exec-checkout data file; absent in worktrees — graceful)."""
    out = {}
    try:
        import csv
        with open(PIT_SECTORS, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                sym = (r.get("symbol") or "").strip().upper()
                if sym:
                    out[sym + ".BK" if not sym.endswith(".BK")
                        else sym] = {
                        "sector": r.get("sector"),
                        "industry": r.get("industry"),
                        "sector_th": r.get("sector_th"),
                    }
    except OSError:
        pass
    return out


def aliases_for(sym: str, info: dict, names: dict):
    """Match strings for one symbol: EN core name + TH name core."""
    out = []
    en = info.get("name_en") or ""
    en_core = LEGAL_SUFFIX.sub("", en).strip(" ,.-")
    if len(en_core) >= 5:
        out.append((en_core.lower(), "en"))
    # well-known short forms worth aliasing explicitly
    short = {"CPALL.BK": "cp all", "COM7.BK": "com7",
             "M.BK": "mk restaurant", "AP.BK": "ap (thailand)",
             "QH.BK": "quality houses", "HMPRO.BK": "home product",
             "ITC.BK": "i-tail", "TFG.BK": "thaifoods",
             "TLI.BK": "thai life", "TOP.BK": "thai oil",
             "PTT.BK": "ptt", "BH.BK": "bumrungrad",
             "BDMS.BK": "bangkok dusit", "FPT.BK": "frasers property",
             "GLOBAL.BK": "siam global", "PLANB.BK": "plan b"}
    if sym in short:
        out.append((short[sym], "en"))
    th = ((names.get(sym.replace(".BK", "")) or {}).get("name_th")
          or info.get("name_th") or "")
    # strip legal wrappers but keep the distinctive core
    th_core = re.sub(r"(บริษัท|มหาชน|จำกัด|มหาชนจำกัด)", " ", th)
    th_core = re.sub(r"\s+", " ", th_core).strip()
    # keep trailing "." — 'ปตท.' must stay distinct from 'ปตท.สำรวจ…'
    # (PTTEP); the boundary check rejects the latter for PTT.
    if len(th_core) >= 4:
        out.append((th_core, "th"))
    return out


THAI_CHAR = re.compile(r"[ก-๙a-zA-Z0-9]")


def _th_match(text: str, alias: str) -> bool:
    """Substring match with Thai-letter boundaries — 'ปตท.' must not
    match inside 'ปตท.สำรวจและผลิตน้ำมัน' (PTTEP is a different
    symbol). Alias edges must not touch Thai alnum on either side."""
    start = 0
    while True:
        i = text.find(alias, start)
        if i < 0:
            return False
        before = text[i - 1] if i > 0 else ""
        after_i = i + len(alias)
        after = text[after_i] if after_i < len(text) else ""
        if not (before and THAI_CHAR.match(before)) and \
                not (after and THAI_CHAR.match(after)):
            return True
        start = i + 1


def match_symbols(text: str, universe, names, alias_map):
    """Return set of .BK symbols whose aliases appear in text."""
    hits = set()
    low = text.lower()
    for sym, aliases in alias_map.items():
        for alias, _kind in aliases:
            if _kind == "en" and alias in low:
                hits.add(sym)
                break
            if _kind == "th" and alias and _th_match(text, alias):
                hits.add(sym)
                break
    return hits


def event_text(ev):
    parts = [ev.get("headline") or "", ev.get("issuer") or "",
             ev.get("winner") or "", ev.get("agency") or ""]
    bidders = ev.get("bidders") or []
    parts.extend(bidders if isinstance(bidders, list) else [])
    return " ".join(str(p) for p in parts if p)


def enrich_events(events, universe, names, pit):
    """Fill related_symbols via name matching; attach sector tags from
    PIT sector map where a symbol is known."""
    alias_map = {s: aliases_for(s, info, names)
                 for s, info in universe.items()}
    stats = {"name_matched": 0, "pit_sector": 0}
    for ev in events:
        syms = set(ev.get("related_symbols") or [])
        text = event_text(ev)
        if text:
            syms |= match_symbols(text, universe, names, alias_map)
        if syms != set(ev.get("related_symbols") or []):
            stats["name_matched"] += 1
            ev["related_symbols"] = sorted(syms)
        # sector refinement from SET classification
        if pit:
            add = []
            for s in ev["related_symbols"]:
                sec = pit.get(s) or {}
                for t in (sec.get("sector"), sec.get("industry")):
                    if t and t != "UNKNOWN":
                        add.append(str(t).lower())
            if add:
                stats["pit_sector"] += 1
                ev["sector_tags"] = sorted(
                    set(ev.get("sector_tags") or []) | set(add))
    return stats


def quarter_of(d: str):
    try:
        y, m, _ = d.split("-")
        return f"{y}Q{(int(m) - 1) // 3 + 1}"
    except Exception:
        return "unknown"


def fmt_thb(v):
    if v is None:
        return "—"
    if v >= 1e9:
        return f"{v / 1e9:,.2f}B"
    if v >= 1e6:
        return f"{v / 1e6:,.1f}M"
    return f"{v:,.0f}"


def post_inbox(text: str) -> bool:
    body = {"text": text, "label": "Contract intel alert",
            "priority": "high",
            "tags": ["contract-intel", "vi", "contracts"],
            "owner": "tony"}
    req = urllib.request.Request(
        INBOX_API + "/inbox", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:  # noqa: BLE001
        print(f"inbox post failed: {e}", file=sys.stderr)
        return False


def load_alert_state():
    try:
        return json.loads(ALERT_STATE.read_text())
    except Exception:
        return {"alerted": []}


def save_alert_state(st):
    ALERT_STATE.parent.mkdir(parents=True, exist_ok=True)
    ALERT_STATE.write_text(json.dumps(st, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=45,
                    help="report window (days back from today)")
    ap.add_argument("--alert-min-thb", type=float, default=100e6)
    ap.add_argument("--alert-days", type=int, default=7)
    ap.add_argument("--no-alert", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="don't write report files or alert state")
    a = ap.parse_args()

    today = date.today().isoformat()
    since = (date.today() - timedelta(days=a.days)).isoformat()
    conn = store.connect()
    n_export = store.export_jsonl()
    events = list(store.iter_events(conn, since=since))
    conn.close()

    universe = load_universe()
    names = load_names()
    pit = load_pit_sectors()
    mstats = enrich_events(events, universe, names, pit)

    # ---- watchlist hits ----
    watch_syms = {s for s, i in universe.items()
                  if any(r.startswith(("held", "verdict"))
                         for r in i.get("roles", []))}
    hits = []
    for ev in events:
        touch = sorted(set(ev.get("related_symbols") or []) & watch_syms)
        if touch:
            hits.append({"event": ev, "symbols": touch})
    hits.sort(key=lambda h: (h["event"].get("event_date") or "",
                             h["event"].get("value_thb") or 0),
              reverse=True)

    # ---- sector aggregation (all events in window) ----
    sec_q = {}
    sec_n = {}
    for ev in events:
        q = quarter_of(ev.get("event_date") or "")
        for t in (ev.get("sector_tags") or ["other"]):
            sec_q.setdefault(t, {}).setdefault(q, 0.0)
            sec_n.setdefault(t, {}).setdefault(q, 0)
            sec_q[t][q] += ev.get("value_thb") or 0
            sec_n[t][q] += 1

    # ---- recent awards (who's winning) + open bids (top value) ----
    awards = [e for e in events if e["type"] == "award"]
    awards.sort(key=lambda e: e.get("value_thb") or 0, reverse=True)
    bids = [e for e in events if e["type"] == "bid_notice"]
    bids.sort(key=lambda e: e.get("value_thb") or 0, reverse=True)

    by_type = {}
    by_source = {}
    for e in events:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
        by_source[e["source"]] = by_source.get(e["source"], 0) + 1

    src_status = {s["id"]: s["status"] for s in
                  json.loads(SOURCES.read_text())["sources"]}

    # ---- inbox alert on material held-name events ----
    alert_days_ago = (date.today() - timedelta(days=a.alert_days)
                      ).isoformat()
    st = load_alert_state()
    alerted = set(st.get("alerted") or [])
    new_alerts = []
    if not a.no_alert and not a.dry_run:
        for h in hits:
            ev = h["event"]
            if (ev.get("event_date") or "") < alert_days_ago:
                continue
            if (ev.get("value_thb") or 0) < a.alert_min_thb:
                continue
            if ev["event_id"] in alerted:
                continue
            new_alerts.append(ev)
        if new_alerts:
            lines = [f"Contract intel: {len(new_alerts)} material "
                     f"event(s) on held/watch names ("
                     f">={fmt_thb(a.alert_min_thb)} THB, last "
                     f"{a.alert_days}d):"]
            for ev in new_alerts[:10]:
                syms = ",".join(
                    s for h in hits if h["event"]["event_id"]
                    == ev["event_id"] for s in h["symbols"])
                lines.append(
                    f"- {ev.get('event_date')} {ev['type']} "
                    f"{fmt_thb(ev.get('value_thb'))}THB "
                    f"[{','.join(ev.get('sector_tags') or [])}] "
                    f"{syms}: {(ev.get('headline') or '')[:110]}")
            if post_inbox("\n".join(lines)):
                alerted.update(e["event_id"] for e in new_alerts)
                st["alerted"] = sorted(alerted)[-500:]
                save_alert_state(st)

    # ---- report ----
    lines = []
    lines.append(f"# Contract intel scan — {today}")
    lines.append("")
    lines.append(f"Window: last {a.days} days (since {since}). "
                 f"Catalog total: {n_export} events "
                 f"(exported {n_export} to contract_events.jsonl).")
    lines.append("")
    lines.append("Advisory only — contract events inform verdicts and "
                 "the industry-linkage study; nothing here trades.")
    lines.append("")
    lines.append("## Coverage")
    lines.append("")
    lines.append("| source | status | events in window |")
    lines.append("|---|---|---|")
    for sid, stt in src_status.items():
        n = by_source.get(
            {"govradar-egp": "govradar", "set-news": "set_news",
             "rss-thestandard": "rss_thestandard",
             "rss-bangkokpost": "rss_bangkokpost"}.get(sid, sid), 0)
        lines.append(f"| {sid} | {stt} | {n} |")
    lines.append("")
    lines.append(f"Match pass: {mstats['name_matched']} events "
                 f"name-matched to universe symbols, "
                 f"{mstats['pit_sector']} got SET-sector tags.")
    lines.append("")

    lines.append("## Watchlist hits (held + buy/watch verdicts)")
    lines.append("")
    if hits:
        lines.append("| date | type | value THB | symbols | headline |")
        lines.append("|---|---|---|---|---|")
        for h in hits[:40]:
            ev = h["event"]
            headline = (ev.get("headline") or "").replace("|", "/")
            url = ev.get("source_url") or ""
            cell = f"[{headline[:90]}]({url})" if url else headline[:90]
            lines.append(
                f"| {ev.get('event_date')} | {ev['type']} | "
                f"{fmt_thb(ev.get('value_thb'))} | "
                f"{', '.join(h['symbols'])} | {cell} |")
        if len(hits) > 40:
            lines.append(f"| … | | | | +{len(hits) - 40} more |")
    else:
        lines.append("_No contract events touching held/watch names "
                     "in window._")
    lines.append("")

    lines.append("## Sector contract activity (value THB per quarter)")
    lines.append("")
    quarters = sorted({q for t in sec_q.values() for q in t})
    lines.append("| sector | " + " | ".join(quarters) + " | total |")
    lines.append("|---|" + "---|" * (len(quarters) + 1))
    for t in sorted(sec_q, key=lambda x: -sum(sec_q[x].values())):
        tot = sum(sec_q[t].values())
        cells = " | ".join(
            f"{fmt_thb(sec_q[t].get(q))} ({sec_n[t].get(q, 0)})"
            for q in quarters)
        lines.append(f"| {t} | {cells} | {fmt_thb(tot)} |")
    lines.append("")

    lines.append("## Top awards (who is winning contracts)")
    lines.append("")
    if awards:
        lines.append("| date | value THB | winner | project | agency |")
        lines.append("|---|---|---|---|---|")
        for e in awards[:20]:
            headline = (e.get("headline") or "").replace("|", "/")
            lines.append(
                f"| {e.get('event_date')} | {fmt_thb(e.get('value_thb'))}"
                f" | {(e.get('winner') or '—')[:40]} | "
                f"{headline[:80]} | {(e.get('agency') or '')[:40]} |")
    else:
        lines.append("_No award events yet — gov-radar award stage "
                     "populates as notices close._")
    lines.append("")

    lines.append("## Largest open bid notices")
    lines.append("")
    if bids:
        lines.append("| date | value THB | agency | project |")
        lines.append("|---|---|---|---|")
        for e in bids[:20]:
            headline = (e.get("headline") or "").replace("|", "/")
            lines.append(
                f"| {e.get('event_date')} | {fmt_thb(e.get('value_thb'))}"
                f" | {(e.get('agency') or '')[:40]} | "
                f"{headline[:90]} |")
    else:
        lines.append("_None._")
    lines.append("")

    lines.append("## Method")
    lines.append("")
    lines.append("- Catalog: `data/contract-intel/contract_events.db` "
                 "(SQLite, upsert on date|type|issuer|value|source_url) "
                 "+ `contract_events.jsonl` export.")
    lines.append("- Collectors: `experiments/contract-intel/live/"
                 "contract_{govradar,set_news,rss}.py` — jobs in "
                 "ssot.jobs.yml (`contract-intel-*`).")
    lines.append("- Sources/coverage/gaps: `live/contract_sources.json` "
                 "(registry — extend coverage by adding rows).")
    lines.append("- Known gaps: official e-GP blocked by F5 ASM "
                 "(gov-radar mirror used; bidder lists Pro-gated); "
                 "SET value_thb not extracted from filing PDFs yet; "
                 "sector tags are keyword+SET-classification "
                 "approximations.")
    lines.append("")

    md = "\n".join(lines)
    js = {
        "generated": today,
        "window_days": a.days,
        "since": since,
        "catalog_total": n_export,
        "events_in_window": len(events),
        "by_type": by_type, "by_source": by_source,
        "match": mstats,
        "watchlist_hits": [
            {"date": h["event"].get("event_date"),
             "type": h["event"]["type"],
             "value_thb": h["event"].get("value_thb"),
             "symbols": h["symbols"],
             "headline": h["event"].get("headline"),
             "source_url": h["event"].get("source_url")}
            for h in hits],
        "sector_activity": {t: {"by_quarter": sec_q[t],
                                "counts": sec_n[t],
                                "total_thb": sum(sec_q[t].values())}
                            for t in sec_q},
        "top_awards": [
            {"date": e.get("event_date"), "type": e["type"],
             "value_thb": e.get("value_thb"), "winner": e.get("winner"),
             "agency": e.get("agency"), "headline": e.get("headline"),
             "source_url": e.get("source_url")}
            for e in awards[:50]],
        "top_bids": [
            {"date": e.get("event_date"), "type": e["type"],
             "value_thb": e.get("value_thb"), "agency": e.get("agency"),
             "headline": e.get("headline"),
             "source_url": e.get("source_url")}
            for e in bids[:50]],
        "alerts_sent": len(new_alerts),
    }

    if a.dry_run:
        print(md[:4000])
        print(f"... [dry-run] hits={len(hits)} events={len(events)} "
              f"alerts={len(new_alerts)}")
        return 0

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stem = REPORT_DIR / f"contract-intel-{today}"
    stem.with_suffix(".md").write_text(md + "\n")
    stem.with_suffix(".json").write_text(
        json.dumps(js, ensure_ascii=False, indent=1))
    print(f"report -> {stem}.md/.json  hits={len(hits)} "
          f"events={len(events)} alerts={len(new_alerts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
