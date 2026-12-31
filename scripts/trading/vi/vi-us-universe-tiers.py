#!/usr/bin/env python3
"""vi-us-universe-tiers.py — tiered US universe builder for the
survivorship-bias bound (card edge-exhaust-vi-us-universe-bound,
OPS-2544).

Extends scripts/trading/vi/vi-us-universe.py (S&P500 + Nasdaq-100) with the
S&P 400 and S&P 600 constituent lists from Wikipedia — same source
family, single fetch each, no auth. Tiers are nested supersets:

  t1 = incumbent vi-score.py US_TICKERS (~89-name large-cap list,
       verbatim — the universe the 2026-12-13 vi-backtest ran)
  t2 = t1 + rest of S&P 500 + Nasdaq-100  (~full S&P 500)
  t3 = t2 + S&P 400 mid caps             (~S&P 900)
  t4 = t3 + S&P 600 small caps           (~S&P 1500)

Liquidity screen (same as vi-us-universe.py): median daily DOLLAR
volume (close*volume) over trailing ~63 bars >= $25M, applied to
ADDED names only — t1 is kept verbatim so tier-1 results stay
comparable with the published vi-backtest-2026-12-13 US leg. Names
already in an earlier tier are never re-filtered.

PIT caveat (unchanged from vi-us-universe.py): CURRENT constituents
— delisted losers remain absent; this bounds breadth bias, not
survivorship per se. True PIT membership needs paid data (documented
residual in the edge-exhaust report).

Usage:
    vi-us-universe-tiers.py                  # fetch + filter -> JSONs
    vi-us-universe-tiers.py --no-bars        # constituents only
    vi-us-universe-tiers.py --refresh         # refetch pages + bars
    vi-us-universe-tiers.py --min-dollar-vol 10000000
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data" / "vi-us"
TIERS_JSON = DATA_DIR / "universe-tiers.json"
REPORTS = ROOT / "docs" / "reports" / "edge-exhaust"

SP400_URL = ("https://en.wikipedia.org/wiki/"
             "List_of_S%26P_400_companies")
SP600_URL = ("https://en.wikipedia.org/wiki/"
             "List_of_S%26P_600_companies")

INDEX_URLS = {
    "sp500": "https://en.wikipedia.org/wiki/"
             "List_of_S%26P_500_companies",
    "nasdaq100": "https://en.wikipedia.org/wiki/"
                 "List_of_NASDAQ-100_companies",
    "sp400": SP400_URL,
    "sp600": SP600_URL,
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fetch_all_constituents(refresh: bool) -> dict[str, list[str]]:
    """{index: [tickers]} for sp500/nasdaq100/sp400/sp600 — one fetch
    per index, cached at data/vi-us/constituents-tiers.json."""
    path = DATA_DIR / "constituents-tiers.json"
    if path.exists() and not refresh:
        try:
            d = json.loads(path.read_text())
            if all(k in d for k in INDEX_URLS):
                return {k: d[k] for k in INDEX_URLS}
        except (OSError, json.JSONDecodeError):
            pass
    viu = _load("vi_us_universe", ROOT / "scripts" / "trading" / "vi" / "vi-us-universe.py")
    out = {}
    for name, url in INDEX_URLS.items():
        html = viu._fetch(url)
        time.sleep(0.5)
        syms = viu._constituent_rows(html)
        seen, uniq = set(), []
        for s in syms:
            y = viu.yahoo_symbol(s)
            if y not in seen:
                seen.add(y)
                uniq.append(y)
        out[name] = uniq
        print(f"{name}: {len(uniq)} constituents", flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        {"fetched_at": datetime.now(timezone.utc).isoformat(), **out}))
    return out


def incumbent_tickers() -> list[str]:
    """The ~89-name list the published US backtest actually ran."""
    viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
    return list(viscore.US_TICKERS)


def build_tiers(cons: dict[str, list[str]],
                t1: list[str]) -> dict[str, list[str]]:
    """Nested supersets. Added names = index members not already in
    the running union (deduped, order = index order)."""
    tiers: dict[str, list[str]] = {"t1": list(t1)}
    running = set(t1)
    # t2 = rest of S&P500 + Nasdaq-100 (the incumbent universe.json
    # union the 89-name list was sampled from); t3 = +S&P400;
    # t4 = +S&P600. Dedupe via `running` — index overlap is expected
    # (most NDX100 names are also S&P500).
    prev_of = {"t2": "t1", "t3": "t2", "t4": "t3"}
    for tier, idxs in (
            ("t2", ["sp500", "nasdaq100"]),
            ("t3", ["sp400"]),
            ("t4", ["sp600"])):
        added = [s for s in
                 dict.fromkeys(s for i in idxs for s in cons[i])
                 if s not in running]
        tiers[tier] = tiers[prev_of[tier]] + added
        running.update(added)
    return tiers


def liquidity_pass(symbols: list[str], min_dv: float, days: int,
                   refresh: bool, workers: int) -> dict[str, dict]:
    """{sym: dollar_volume record} for symbols not already cached —
    parallel wrapper over vi-us-universe.dollar_volume."""
    viu = _load("vi_us_universe", ROOT / "scripts" / "trading" / "vi" / "vi-us-universe.py")
    out: dict[str, dict] = {}
    todo = list(symbols)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(viu.dollar_volume, s, days, refresh): s
                for s in todo}
        done = 0
        for fut in as_completed(futs):
            sym = futs[fut]
            done += 1
            try:
                out[sym] = fut.result()
            except Exception as e:  # noqa: BLE001
                out[sym] = {"symbol": sym, "error": str(e)[:120]}
            if done % 100 == 0:
                print(f"  liquidity {done}/{len(todo)}", flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--min-dollar-vol", type=float, default=25e6,
                    help="median daily $ volume floor for ADDED names "
                         "(default 25M, same as vi-us-universe.py)")
    ap.add_argument("--days", type=int, default=63)
    ap.add_argument("--no-bars", action="store_true",
                    help="skip liquidity filter (all constituents)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out-dir", type=Path,
                    default=REPORTS / "vi-us-universe-bound-2026-12-15",
                    help="dir for committed per-tier symbol files")
    args = ap.parse_args()

    cons = fetch_all_constituents(refresh=args.refresh)
    t1 = incumbent_tickers()
    tiers = build_tiers(cons, t1)
    for k, v in tiers.items():
        print(f"{k}: {len(v)} names (cumulative)", flush=True)

    # liquidity screen applies to names ADDED beyond t1 only
    added = [s for s in tiers["t4"] if s not in set(t1)]
    liq: dict[str, dict] = {}
    if not args.no_bars:
        print(f"liquidity screen: {len(added)} added names "
              f">= ${args.min_dollar_vol/1e6:.0f}M median $vol",
              flush=True)
        liq = liquidity_pass(added, args.min_dollar_vol, args.days,
                             args.refresh, args.workers)
        ok = sum(1 for r in liq.values()
                 if (r.get("median_dollar_vol") or 0)
                 >= args.min_dollar_vol)
        errs = sum(1 for r in liq.values() if r.get("error"))
        print(f"  pass={ok} fail={len(liq)-ok-errs} errors={errs}",
              flush=True)

    final: dict[str, list[str]] = {}
    prev = []
    for k in ("t1", "t2", "t3", "t4"):
        kept = []
        for s in tiers[k]:
            if s in set(t1) or k == "t1":
                kept.append(s)
            else:
                r = liq.get(s) or {}
                if (r.get("median_dollar_vol") or 0) >= args.min_dollar_vol:
                    kept.append(s)
        final[k] = kept
        print(f"{k}: {len(kept)} names after liquidity", flush=True)

    stamp = datetime.now(timezone.utc).isoformat()
    payload = {
        "generated_at": stamp,
        "method": {
            "sources": {k: INDEX_URLS[k] for k in INDEX_URLS},
            "constituents_cache": "data/vi-us/constituents-tiers.json",
            "t1": "vi-score.py US_TICKERS verbatim (89-name incumbent; "
                  "NOT liquidity re-screened — comparability with "
                  "vi-backtest-2026-12-13 US leg)",
            "added_names": "Wikipedia current constituents, union + "
                           "dedupe; t2=+S&P500 remainder, t3=+S&P400, "
                           "t4=+S&P600",
            "liquidity": (f"median daily dollar volume over trailing "
                          f"{args.days} bars >= "
                          f"${args.min_dollar_vol:,.0f} (added names "
                          f"only)" if not args.no_bars else "none"),
            "pit": "current-membership snapshot — survivorship caveat "
                   "stands; bounds breadth bias only",
        },
        "counts": {k: {"constituents": len(tiers[k]),
                       "passing": len(final[k])}
                   for k in final},
        "tiers": final,
        "liquidity": liq,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TIERS_JSON.write_text(json.dumps(payload, indent=1, default=str))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for k, syms in final.items():
        (args.out_dir / f"tier-{k}.json").write_text(json.dumps(
            {"tier": k, "generated_at": stamp, "symbols": syms}))
        print(f"wrote {args.out_dir / f'tier-{k}.json'} ({len(syms)})")
    print(f"wrote {TIERS_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
