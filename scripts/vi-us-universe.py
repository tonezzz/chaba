#!/usr/bin/env python3
"""vi-us-universe.py — US equity universe builder for the VI-US extension.

Card vi-us-build-edgar-adapter-universe-secto-3c0d75 (design:
docs/reports/vi-us-extension-2026-12-14.md §1.3). Advisory only — the
output feeds vi-us-score.py; nothing here touches vi-score.py or the
paper book.

Pipeline:
  1. Constituents: S&P 500 + Nasdaq-100 ticker lists from Wikipedia
     (single fetch each, no auth). Union + dedupe.
  2. Liquidity filter: median daily DOLLAR VOLUME (close*volume) over
     the trailing ~3 months from candle-backtest.fetch_bars — the US
     analogue of the Thai siamchart turnover rank.
  3. Emit universe JSON + summary.

PIT membership — what was used and why (documented per card spec):
  v1 uses CURRENT constituents with a disclosed survivorship caveat.
  The alternatives considered:
    - Wayback Machine CDX snapshots of index constituent pages at
      quarter-end timestamps: real PIT membership, but the constituent
      pages change URL/format over time, CDX coverage of the specific
      pages is spotty, and each snapshot needs a parse+diff pipeline —
      ~1 dispatch unit of fragile work for marginal gain at this stage.
    - Paid index-constituent history (Sharadar/SPGlobal): accurate PIT
      but a paid feed — out of scope for a free-data build.
  Consequence: the universe is biased toward survivors — delisted/
  acquired names are absent, so historical score-vs-return validation
  will overstate. Acceptable for a v1 advisory scorecard whose output
  is a CURRENT candidate list, not a backtest. If the US leg ever goes
  live, revisit Wayback-CDX PIT membership before trusting any
  historical hit-rate claim.

Usage:
    vi-us-universe.py                      # build + filter -> data/vi-us/universe.json
    vi-us-universe.py --top 200 --min-dollar-vol 30000000
    vi-us-universe.py --no-bars            # constituents only, skip liquidity
    vi-us-universe.py --refresh            # refetch constituent pages + bars
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "vi-us"
UNIVERSE_JSON = DATA_DIR / "universe.json"
CONSTITUENTS_JSON = DATA_DIR / "constituents.json"
BARS_DIR = DATA_DIR / "bars"
UA = {"User-Agent": "chaba-vi-us research contact@tony.local"}

SP500_URL = ("https://en.wikipedia.org/wiki/"
             "List_of_S%26P_500_companies")
NDX100_URL = "https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies"

# Yahoo/chart symbols that are share classes or renamed — Wikipedia
# spells them with '.', Yahoo chart wants '-'.
def yahoo_symbol(wiki_symbol: str) -> str:
    return wiki_symbol.strip().replace(".", "-").upper()


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def _constituent_rows(html: str) -> list[str]:
    """Pull ticker symbols from the first wikitable's first column.

    Both source pages put the bare ticker in the first <td> of each
    body row (sometimes wrapped in an <a>). We take cells that look
    like tickers and dedupe, preserving page order."""
    # isolate the constituents table: from its <table ...> to </table>
    m = re.search(r'<table[^>]*class="[^"]*wikitable[^"]*"[^>]*>(.*?)'
                  r'</table>', html, re.S)
    if not m:
        # fallback: any wikitable
        m = re.search(r'<table[^>]*>(.*?)</table>', html, re.S)
    if not m:
        return []
    table = m.group(1)
    syms: list[str] = []
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', table, re.S):
        cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)
        if not cells:
            continue
        first = re.sub(r'<[^>]+>', '', cells[0]).strip()
        first = first.split()[0] if first else ""
        if re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,9}', first):
            syms.append(first)
    return syms


def fetch_constituents(refresh: bool = False) -> dict[str, list[str]]:
    """{index_name: [tickers]} — cached at data/vi-us/constituents.json."""
    if CONSTITUENTS_JSON.exists() and not refresh:
        try:
            d = json.loads(CONSTITUENTS_JSON.read_text())
            if d.get("sp500") and d.get("nasdaq100"):
                return {"sp500": d["sp500"], "nasdaq100": d["nasdaq100"]}
        except (OSError, json.JSONDecodeError):
            pass
    out = {}
    for name, url in (("sp500", SP500_URL), ("nasdaq100", NDX100_URL)):
        html = _fetch(url)
        time.sleep(0.5)
        syms = _constituent_rows(html)
        # dedupe preserving order
        seen, uniq = set(), []
        for s in syms:
            if s not in seen:
                seen.add(s)
                uniq.append(s)
        out[name] = uniq
        print(f"{name}: {len(uniq)} constituents", flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONSTITUENTS_JSON.write_text(json.dumps(
        {"fetched_at": datetime.now(timezone.utc).isoformat(), **out}))
    return out


def union_universe(cons: dict[str, list[str]]) -> list[str]:
    seen, out = set(), []
    for idx in ("sp500", "nasdaq100"):
        for s in cons.get(idx, []):
            y = yahoo_symbol(s)
            if y not in seen:
                seen.add(y)
                out.append(y)
    return out


def _load_cb():
    spec = importlib.util.spec_from_file_location(
        "candle_backtest", ROOT / "scripts" / "candle-backtest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dollar_volume(sym: str, days: int = 63,
                  refresh: bool = False) -> dict | None:
    """Median daily dollar volume over trailing `days` bars."""
    cb = _load_cb()
    end = datetime.now().strftime("%Y-%m-%d")
    start = (datetime.now() - timedelta(days=days * 2)).strftime("%Y-%m-%d")
    try:
        bars = cb.fetch_bars(sym, start, end, cache_dir=BARS_DIR,
                             refresh=refresh)
    except Exception as e:  # noqa: BLE001
        return {"symbol": sym, "error": str(e)[:120]}
    vals = [b.c * b.v for b in bars[-days:] if b.c and b.v]
    if len(vals) < 20:
        return {"symbol": sym, "error": "insufficient bars",
                "n_bars": len(bars)}
    return {"symbol": sym, "median_dollar_vol": statistics.median(vals),
            "n_bars": len(vals), "last_close": bars[-1].c}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--top", type=int, default=0,
                    help="keep top-N by dollar volume (0 = all passing)")
    ap.add_argument("--min-dollar-vol", type=float, default=25e6,
                    help="median daily $ volume floor (default 25M)")
    ap.add_argument("--days", type=int, default=63,
                    help="trailing window for median dollar volume")
    ap.add_argument("--no-bars", action="store_true",
                    help="skip the liquidity filter (constituents only)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--symbols", nargs="*", default=None,
                    help="override: score/filter just these tickers")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    cons = fetch_constituents(refresh=args.refresh)
    universe = args.symbols or union_universe(cons)
    print(f"union universe: {len(universe)} tickers", flush=True)

    records = []
    if args.no_bars:
        records = [{"symbol": s, "liquidity": "unfiltered"}
                   for s in universe]
    else:
        for i, sym in enumerate(universe):
            r = dollar_volume(sym, days=args.days,
                              refresh=args.refresh)
            records.append(r)
            if (i + 1) % 50 == 0:
                print(f"  liquidity {i+1}/{len(universe)}", flush=True)
            time.sleep(0.05)

    ok = [r for r in records if r.get("median_dollar_vol")]
    ok.sort(key=lambda r: -r["median_dollar_vol"])
    if args.no_bars:
        passing = [{"symbol": s} for s in universe]
    else:
        passing = [r for r in ok
                   if r["median_dollar_vol"] >= args.min_dollar_vol]
        if args.top:
            passing = passing[:args.top]

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": {
            "constituents": "Wikipedia S&P500 + Nasdaq-100 current "
                            "constituents",
            "pit": "current-membership snapshot — survivorship caveat "
                   "disclosed (see module docstring); no Wayback-CDX "
                   "PIT membership in v1",
            "liquidity": f"median daily dollar volume over trailing "
                         f"{args.days} bars >= ${args.min_dollar_vol:,.0f}",
        },
        "n_constituents": len(cons.get("sp500", []))
                          + len(cons.get("nasdaq100", [])),
        "n_union": len(universe),
        "n_liquidity_ok": len(ok),
        "n_errors": sum(1 for r in records if r.get("error")),
        "n_passing": len(passing),
        "universe": [r["symbol"] for r in passing],
        "liquidity": {r["symbol"]: r for r in ok},
    }
    out = args.json or UNIVERSE_JSON
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, default=str))
    print(f"universe: {len(passing)}/{len(universe)} pass liquidity "
          f"(>=${args.min_dollar_vol/1e6:.0f}M median $vol)")
    print(f"wrote {out}")
    errs = [r["symbol"] for r in records if r.get("error")]
    if errs:
        print(f"errors ({len(errs)}): {errs[:15]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
