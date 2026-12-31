#!/usr/bin/env python3
"""vi-us-paper.py — VI-US shadow book (mark-only evidence tracker).

Card vi-us-shadow-book-start-accumulating-us-7dcd7a (OPS-2440), Tony
directive 2026-12-14 (option 4): start accumulating US paper-track
evidence while the TH book runs its quarters. Pure shadow — NO real
money, NO promotion path; a future card decides if/when the US sleeve
gets real weight.

Mirrors the vi-paper.py shadow-book pattern, but as its own pipeline:
scoring is scripts/trading/vi/vi-us-score.py (SEC EDGAR fundamentals + Yahoo
prices + sector overrides: Financials neutral legs, REITs excluded,
Utilities degraded-FCF flag) over the validated 85-name OPS-2425 set
(run-2 US overlap, run2_us_symbols()). US names NEVER enter the TH
paper book; vi-score.py's TH path is untouched.

Selection each refresh — same gate semantics as the TH book:
  score >= 60 AND price <= 0.77 * IV, ranked by score; degenerate-
  flagged names (OPS-2440 sanity rules in vi-us-score.py) are
  ineligible. If fewer than MIN_GATE pass, widen to the top quintile
  of the eligible scored universe (same fallback as TH). The rule
  that fired is recorded per refresh.

Book: equal-weight hypothetical USD NAV, mark-only — no cash, no
costs. Each refresh the NAV grows by the equal-weight mean total
return of LAST refresh's picks since then (same convention as
vi-paper.py's shadow books / benchmark), then the book resets to
today's picks. Benchmark: equal-weight mean of ALL scored US names
(same names, same dates) — not cap-weighted, gross.

State: docs/reports/vi-us-paper-ledger.json (committed).
Per-refresh report: docs/reports/vi-us-paper-<date>.{json,md}.
Env overrides for smoke runs: VI_US_PAPER_LEDGER,
VI_US_PAPER_REPORT_DIR.

Usage:
    vi-us-paper.py refresh    # score -> select -> mark -> report
    vi-us-paper.py status     # mark-to-market print, no writes
    vi-us-paper.py --limit 10 # smoke: first 10 universe names
    vi-us-paper.py --refresh  # ignore ALL caches
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LEDGER_PATH = Path(os.environ.get(
    "VI_US_PAPER_LEDGER",
    str(ROOT / "docs" / "reports" / "vi-us-paper-ledger.json")))
REPORT_DIR = Path(os.environ.get(
    "VI_US_PAPER_REPORT_DIR", str(ROOT / "docs" / "reports")))

GATE_SCORE = 60.0
MOS_RATIO = 0.77
MIN_GATE = 5
QUINTILE = 0.20
NAV0_DEFAULT = 100_000.0     # USD shadow NAV
BAR_START = "2025-06-01"     # same window as vi-us-score.py
WORKERS = 6


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ------------------------------------------------------------- bars utils --
# US shadow marks need TOTAL RETURN — Yahoo chart `adjclose` (dividends +
# splits), not the raw close that candle-backtest.Bar carries. Self-
# contained fetcher; cache under data/vi-us/adjbars/ (gitignored).

ADJ_CACHE_DIR = ROOT / "data" / "vi-us" / "adjbars"
# query2 + the chaba UA: query1 + a browser UA drew 429s on this host
# (2026-12-14); candle-backtest's plain UA on query1/2 is unthrottled.
CHART_API = "https://query2.finance.yahoo.com/v8/finance/chart/"
USER_AGENT = "chaba-vi-us-paper/1.0"
CHUNK_DAYS = 400


def _iso_to_ts(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(
        tzinfo=timezone.utc).timestamp())


def _adj_cache_path(symbol: str) -> Path:
    return ADJ_CACHE_DIR / (urllib.parse.quote(symbol, safe="")
                            + ".json")


def _fetch_adj_chunk(symbol: str, p1: int, p2: int,
                     retries: int = 4) -> list[list]:
    url = (CHART_API + urllib.parse.quote(symbol, safe="")
           + f"?period1={p1}&period2={p2}&interval=1d"
             "&events=div%2Csplit")
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = json.load(r)
            chart = payload.get("chart") or {}
            if chart.get("error"):
                raise RuntimeError(f"{symbol}: {chart['error']}")
            result = (chart.get("result") or [None])[0]
            if not result:
                return []
            ts = result.get("timestamp") or []
            ind = result.get("indicators") or {}
            adj = ((ind.get("adjclose") or [{}])[0]).get("adjclose") \
                or []
            close = ((ind.get("quote") or [{}])[0]).get("close") or []
            out = []
            for i, t in enumerate(ts):
                a = adj[i] if i < len(adj) else None
                c = close[i] if i < len(close) else None
                px = a if a else c
                if px:
                    out.append([int(t), float(px)])
            return out
        except Exception as e:  # noqa: BLE001 — retry then surface
            last = e
            time.sleep(4.0 * (attempt + 1))
    raise last


def fetch_adj_bars(symbol: str, start: str, end: str,
                   refresh: bool = False) -> list[list]:
    """[[unix_ts, adjclose], ...] cached per symbol under
    data/vi-us/adjbars/."""
    path = _adj_cache_path(symbol)
    start_ts, end_ts = _iso_to_ts(start), _iso_to_ts(end)
    if path.exists() and not refresh:
        try:
            meta = json.loads(path.read_text())
            if meta.get("symbol") == symbol:
                bars = meta.get("bars") or []
                if bars and bars[0][0] <= start_ts \
                        and bars[-1][0] >= end_ts - 4 * 86400:
                    return bars
        except (OSError, json.JSONDecodeError):
            pass
    merged = {}
    p1 = start_ts
    while p1 < end_ts:
        p2 = min(p1 + CHUNK_DAYS * 86400, end_ts)
        try:
            for b in _fetch_adj_chunk(symbol, p1, p2):
                merged[b[0]] = b
        except Exception as e:  # noqa: BLE001
            print(f"  adjbars chunk fail {symbol}: {e}",
                  file=sys.stderr)
        p1 = p2
        time.sleep(0.4)
    bars = [merged[t] for t in sorted(merged)]
    if not bars:
        raise RuntimeError(f"{symbol}: no adj bars in [{start},{end}]")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "symbol": symbol, "start": start, "end": end,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "bars": bars}))
    return bars


def _bars_arrays(rec: dict):
    """-> (times, adjclose) from a fetch_adj_bars result."""
    bars = rec or []
    if not bars:
        return None, None
    return [b[0] for b in bars], [b[1] for b in bars]


def adj_on_or_before(times, adj, datestr: str):
    import bisect
    if not times:
        return None
    ts = int(datetime.fromisoformat(datestr).replace(
        hour=23, minute=59, second=59,
        tzinfo=timezone.utc).timestamp())
    i = bisect.bisect_right(times, ts) - 1
    return adj[i] if i >= 0 else None


def total_return_since(rec: dict, from_date: str):
    times, adj = _bars_arrays(rec)
    if not times or len(adj) < 2:
        return None
    a0 = adj_on_or_before(times, adj, from_date)
    if not a0 or a0 <= 0:
        return None
    return adj[-1] / a0 - 1.0


# ------------------------------------------------------------- ledger ------

def load_ledger() -> dict | None:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text())
        except (OSError, json.JSONDecodeError) as e:
            print(f"warn: ledger unreadable ({e}); starting fresh",
                  file=sys.stderr)
    return None


def new_ledger(nav0: float) -> dict:
    return {
        "version": 1,
        "created_at": _now(),
        "currency": "USD",
        "nav0": nav0,
        "book": {"nav0": nav0, "nav": nav0, "date": None, "names": []},
        "bench": {"nav0": nav0, "nav": nav0, "date": None, "names": []},
        "periods": [],
        "method": {
            "universe": "85-name OPS-2425 US overlap (vi-us-score.py "
                        "run2_us_symbols) — mark-only shadow, no TH "
                        "book contamination",
            "scorer": "vi-us-score.py v1 via EDGAR adapter + sector "
                      "overrides (Financials neutral, REITs excluded, "
                      "Utilities degraded-FCF)",
            "selection": "gate score>=60 & px<=0.77*IV; degenerate-"
                         "flagged names ineligible; <5 gated -> top "
                         "quintile of eligible scored names",
            "weighting": "equal-weight, mark-only — no cash, no costs",
            "benchmark": "equal-weight mean of all scored US names, "
                         "gross",
            "promotion": "NONE — evidence accumulation only; a "
                         "future card decides US weight",
        },
    }


def mark_book(state: dict, names: list[str], bars_map: dict,
              today: str) -> dict:
    """Mark-only book update (same convention as vi-paper.py
    update_shadow): NAV grows by the equal-weight mean total return of
    the previous picks since the previous mark, then the book resets
    to today's picks at equal weight."""
    prev_nav = state.get("nav")
    prev_date = state.get("date")
    prev_names = state.get("names") or []
    period_ret = None
    if prev_nav is not None and prev_date and prev_names:
        rets = [r for r in (total_return_since(bars_map.get(s),
                                               prev_date)
                            for s in prev_names)
                if r is not None]
        period_ret = sum(rets) / len(rets) if rets else 0.0
        nav = prev_nav * (1.0 + period_ret)
    else:
        nav = state.get("nav0") or NAV0_DEFAULT
    nav0 = state.get("nav0") or NAV0_DEFAULT
    state.update({"nav0": nav0, "nav": round(nav, 2), "date": today,
                  "names": list(names)})
    return {"nav": state["nav"], "period_ret": period_ret,
            "cum_ret": (nav / nav0 - 1.0) if nav0 else None,
            "n_prev": len(prev_names)}


# ------------------------------------------------------------- scoring ----

def fetch_scores(us, ed, vi, cb, y, symbols: list[str],
                 args) -> list[dict]:
    """Score the US universe through vi-us-score.score_one — EDGAR
    facts (21d cache), Yahoo bars + quoteSummary secondary fill."""
    score_args = argparse.Namespace(
        refresh=args.refresh, asof=args.asof, no_yahoo=args.no_yahoo,
        include_reits=args.include_reits, scorer="v1")
    rows = []
    for i, sym in enumerate(symbols):
        rec = us.score_one(sym, ed, vi, cb, y, score_args)
        rows.append(rec)
        if "score" in rec:
            tag = "DEGEN" if rec.get("degenerate") else (
                "GATE" if rec.get("gate_eligible") else "    ")
            print(f"[{i+1}/{len(symbols)}] {tag} {sym:6s} "
                  f"score={rec['score']:5.1f} px={rec.get('price')} "
                  f"iv={rec.get('iv') and round(rec['iv'], 2)} "
                  f"sec={rec.get('sector')}", flush=True)
        elif rec.get("excluded"):
            print(f"[{i+1}/{len(symbols)}] EXCL  {sym:6s} "
                  f"{rec.get('sector', '?')} — {rec.get('excluded')}",
                  flush=True)
        else:
            print(f"[{i+1}/{len(symbols)}] ERR  {sym:6s} "
                  f"{rec.get('error', '')[:90]}", flush=True)
        time.sleep(0.1)
    return rows


def fetch_adj_bars_map(symbols: list[str], start: str, end: str,
                       refresh: bool) -> dict:
    """sym -> [[ts, adjclose], ...], serial (Yahoo 429s on bursts)."""
    out = {}
    # Yahoo rate-limits bursts hard (429s observed at 2-6 workers) —
    # serial fetch with per-chunk retry/backoff. ~85 names x ~2 chunks
    # is a few minutes; well inside the job timeout.
    for i, s in enumerate(symbols):
        try:
            out[s] = fetch_adj_bars(s, start, end, refresh)
        except Exception as e:  # noqa: BLE001
            print(f"  adjbars fail {s}: {e}", file=sys.stderr)
        if (i + 1) % 20 == 0:
            print(f"  adjbars {i + 1}/{len(symbols)}", flush=True)
        time.sleep(0.3)
    return out


def select_portfolio(scored: list[dict], bars_map: dict):
    """TH gate semantics over US rows. scored rows carry score,
    gate_eligible (gate AND not degenerate), price, iv. Returns
    (rule, selected, notes)."""
    tradable = [r for r in scored
                if r.get("score") is not None
                and not r.get("degenerate")
                and _bars_arrays(bars_map.get(r["symbol"]))[0]]
    gated = [r for r in tradable if r.get("gate_eligible")]
    notes = []
    if len(gated) >= MIN_GATE:
        return "gate", sorted(gated, key=lambda r: -r["score"]), notes
    k = max(3, math.ceil(QUINTILE * len(tradable)))
    sel = sorted(tradable, key=lambda r: -r["score"])[:k]
    notes.append(
        f"gate produced {len(gated)} eligible name(s) (<{MIN_GATE}) "
        f"-> widened to top quintile: top {len(sel)} of "
        f"{len(tradable)} non-degenerate scored US names by score")
    return "top-quintile", sel, notes


# ------------------------------------------------------------- report ------

def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def _pctf(x):
    return "—" if x is None else f"{x * 100:.1f}%"


def write_report(path_json: Path, path_md: Path, payload: dict) -> None:
    per = payload["period"]
    picks = per.get("picks") or []
    scored = payload.get("scored") or []
    degenerate = {r["symbol"]: r["degenerate"] for r in scored
                  if r.get("degenerate")}
    lines = [
        f"# VI-US paper shadow — {payload['date']}",
        "",
        "Mark-only US shadow book (card "
        "vi-us-shadow-book-start-accumulating-us-7dcd7a / OPS-2440, "
        "Tony directive 2026-12-14 option 4). Scores via "
        "`vi-us-score.py` (EDGAR + sector overrides) over the 85-name "
        "OPS-2425 overlap; selection = TH gate semantics "
        "(score≥60 AND px≤0.77×IV) with degenerate-flagged names "
        "ineligible, top-quintile fallback when <5 gated. "
        "**Advisory only — no promotion path, no TH book "
        "contamination.**",
        "",
        f"- pit_mode: **{payload.get('pit_mode')}**"
        + (f" (asof={payload.get('asof')}; Yahoo quoteSummary fill "
           f"stays current — fundamentals-PIT only)"
           if payload.get('asof') else ""),
        f"- rule fired: **{per.get('rule')}** ({'; '.join(per.get('notes') or []) or 'gate'})",
        f"- book NAV: ${per.get('nav'):,.2f} (cum {_pctf(per.get('cum_ret'))})",
        f"- period return: {_pctf(per.get('period_ret'))} | bench: {_pctf(per.get('bench_ret'))} (cum {_pctf(per.get('bench_cum_ret'))})",
        f"- universe: {per.get('n_scored')} scored, {per.get('n_gate')} gate-eligible, {per.get('n_degenerate')} degenerate, {per.get('n_excluded')} excluded, {per.get('n_errors')} errors",
        "",
        "## Selected book (equal weight, mark-only)",
        "",
        "| Sym | Sector | Score | Px | IV | P/IV |",
        "|---|---|---|---|---|---|",
    ]
    pick_rows = {r["symbol"]: r for r in picks}
    for r in sorted(pick_rows.values(), key=lambda x: -x["score"]):
        lines.append(
            f"| {r['symbol']} | {r.get('sector','?')} | {r['score']:.0f} | "
            f"{_f(r.get('price'))} | {_f(r.get('iv'))} | "
            f"{_f(r.get('p_iv'),2)} |")
    lines += ["", "## Degenerate flags this refresh", ""]
    if degenerate:
        lines += ["| Sym | Reasons |", "|---|---|"]
        for sym in sorted(degenerate):
            lines.append(f"| {sym} | {'; '.join(degenerate[sym])} |")
    else:
        lines.append("None.")
    lines += ["", "## Recent periods", "",
              "| Date | Rule | Nav | Period | Cum | Bench cum |",
              "|---|---|---|---|---|---|"]
    for p in (payload.get("recent_periods") or [])[-8:]:
        lines.append(
            f"| {p.get('date')} | {p.get('rule')} | "
            f"${p.get('nav'):,.0f} | {_pctf(p.get('period_ret'))} | "
            f"{_pctf(p.get('cum_ret'))} | "
            f"{_pctf(p.get('bench_cum_ret'))} |")
    path_json.write_text(json.dumps(payload, indent=1, default=str))
    path_md.write_text("\n".join(lines) + "\n")


# ------------------------------------------------------------- commands ----

def cmd_refresh(us, args) -> int:
    today = _today()
    ledger = load_ledger() or new_ledger(NAV0_DEFAULT)
    symbols = us.run2_us_symbols()
    if args.limit:
        symbols = symbols[:args.limit]
    print(f"vi-us-paper refresh: {len(symbols)} names "
          f"(ledger={LEDGER_PATH})", flush=True)

    ed, vi, cb = us.load_modules()
    y = None if args.no_yahoo else vi.Yahoo()
    rows = fetch_scores(us, ed, vi, cb, y, symbols, args)
    all_syms = [r["symbol"] for r in rows
                if "score" in r and not r.get("excluded")]
    bars_map = fetch_adj_bars_map(
        sorted(set(all_syms) | set(symbols)), BAR_START, today,
        args.refresh)

    scored = [r for r in rows if "score" in r]
    rule, sel, notes = select_portfolio(scored, bars_map)
    sel_syms = [r["symbol"] for r in sel]

    book_mark = mark_book(ledger["book"], sel_syms, bars_map, today)
    bench_mark = mark_book(ledger["bench"], all_syms, bars_map, today)
    # bench period return vs book period return are computed inside
    # mark_book identically; keep both for the period record.

    period = {
        "date": today,
        "pit_mode": us.pit_mode(args.asof),
        "asof": args.asof,
        "rule": rule,
        "notes": notes,
        "n_scored": len(scored),
        "n_gate": sum(1 for r in scored if r.get("gate_eligible")),
        "n_degenerate": sum(1 for r in scored if r.get("degenerate")),
        "n_excluded": sum(1 for r in rows if r.get("excluded")),
        "n_errors": sum(1 for r in rows if r.get("error")),
        "nav": book_mark["nav"],
        "period_ret": book_mark["period_ret"],
        "cum_ret": book_mark["cum_ret"],
        "bench_ret": bench_mark["period_ret"],
        "bench_cum_ret": bench_mark["cum_ret"],
        "picks": [{k: r.get(k) for k in
                   ("symbol", "sector", "score", "price", "iv", "p_iv",
                    "roe", "dividend_yield")}
                  for r in sel],
        "degenerate": {r["symbol"]: r["degenerate"] for r in scored
                       if r.get("degenerate")},
    }
    ledger.setdefault("periods", []).append(period)
    ledger["last_refresh"] = _now()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": today,
        "generated_at": _now(),
        "pit_mode": us.pit_mode(args.asof),
        "asof": args.asof,
        "card": "vi-us-shadow-book-start-accumulating-us-7dcd7a",
        "period": period,
        "scored": [{k: r.get(k) for k in
                    ("symbol", "sector", "score", "price", "iv", "p_iv",
                     "roe", "dividend_yield", "degenerate",
                     "gate_eligible")}
                   for r in scored],
        "recent_periods": ledger["periods"][-8:],
    }
    jpath = REPORT_DIR / f"vi-us-paper-{today}.json"
    mpath = REPORT_DIR / f"vi-us-paper-{today}.md"
    write_report(jpath, mpath, payload)
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, default=str))
    print(f"\nwrote {jpath}\nwrote {mpath}\nledger -> {LEDGER_PATH}")
    print(f"rule={rule} picks={len(sel_syms)} nav=${book_mark['nav']:,.2f} "
          f"cum={book_mark['cum_ret']}")
    return 0


def cmd_status(args) -> int:
    ledger = load_ledger()
    if not ledger:
        print("no ledger yet — run `vi-us-paper.py refresh` first")
        return 1
    today = _today()
    names = set()
    for st in ("book", "bench"):
        names.update((ledger.get(st) or {}).get("names") or [])
    bars_map = fetch_adj_bars_map(sorted(names), BAR_START, today,
                                  refresh=True)
    for st in ("book", "bench"):
        s = ledger.get(st) or {}
        m = mark_book(dict(s), s.get("names") or [], bars_map, today)
        print(f"{st}: nav=${m['nav']:,.2f} date={s.get('date')} "
              f"names={len(s.get('names') or [])} "
              f"period_ret={m['period_ret']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="refresh",
                    choices=("refresh", "status"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--asof", default=None,
                    help="PIT refresh date — scores use EDGAR facts "
                         "filed<=date and the close on/before date; "
                         "Yahoo fill stays current "
                         "(pit_mode=fundamentals_pit_only)")
    ap.add_argument("--no-yahoo", action="store_true")
    ap.add_argument("--include-reits", action="store_true")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore ALL caches (fundamentals+bars)")
    args = ap.parse_args()

    if args.cmd == "status":
        return cmd_status(args)
    us = _load("vi_us_score", ROOT / "scripts" / "trading" / "vi" / "vi-us-score.py")
    return cmd_refresh(us, args)


if __name__ == "__main__":
    raise SystemExit(main())
