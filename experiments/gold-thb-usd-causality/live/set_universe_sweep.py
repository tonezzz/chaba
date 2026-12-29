#!/usr/bin/env python3
"""Weekly SET universe sweep — tier-2/tier-3 factsheet coverage.

Card set-all-universe-expand / parent vi-value-investor. Companion to the
daily set50-factsheet-collect chain (live/set50_collect_daily.sh), which
stays unchanged for Tier-1 (data/set50_stocks csv tickers, 17 endpoints).

This job runs Sundays after the harvest lane and covers the REST of the
SET+MAI universe returned by /api/set/stock/list?lang=th, tiered by
securityType (Tony scope decision 2026-12-13: include EVERYTHING —
"expand on to other trade set provides too, just for curiosity"):

  tier2  securityType in {S, P} (operating companies, ~937 incl. SET100)
         -> 7 reduced endpoints weekly (factsheet_fin_{bs,is,cf},
            factsheet_ratio, factsheet_highlight, factsheet_submission,
            stock_latest_full). Skips priceperf/chart5y/trading/corpaction/
            divhist/board/shareholder/info/overview — heavy or low VI value.
  tier3  everything else (V funds/ETFs, F, X, W warrants, L, Q, U,
         isIFF, MAI, foreign listings) -> 2 probe endpoints
         (stock_latest_full + stock_overview) so every instrument has
         at least a presence row; "curiosity" coverage per Tony.
  tier1  data/set50_stocks csv tickers are skipped entirely — the daily
         job owns them. (SET100 members are NOT in that dir, so they
         land in tier2 here until the daily chain expands.)

UNIVERSE SNAPSHOT: the raw stock/list payload is appended to
data/set50_factsheets/universe/<YYYY-MM-DD>.json once per run —
append-only, so it doubles as a survivorship-drift / corporate-action
timeline (listings, delistings, index moves). A <date>.tiers.json sidecar
records tier counts + membership for comms/debugging.

RESUMABLE: per-file freshness — an api/<T>/<slug>.json younger than
REFRESH_DAYS is skipped, so a timeout just continues next run and the
weekly cadence re-pulls everything older than 6 days. HTTP 404/410
writes a <slug>.fail marker (also freshness-gated) so dead endpoints on
funds/warrants don't retry every week; challenge/5xx responses are NOT
marked and retry next run.

Runs under xvfb (Incapsula) exactly like fetch_set_bulk.py — reuses its
warmed-page api_fetch. Output lands in the SAME api/<T>/ dirs so
parse_set_factsheets.py (already universe-aware: globs api/*/) picks
everything up into fundamentals_panel.jsonl / fundamentals_latest.csv.

Usage:
  xvfb-run -a .venv/bin/python live/set_universe_sweep.py [--refresh]
  .venv/bin/python live/set_universe_sweep.py --dry-run   # classify only,
      # uses newest universe snapshot, no browser
"""
import json, os, re, sys, time, argparse, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_set_bulk import (  # noqa: E402
    API_DIR, DATA, INDEX_TICKERS, ENDPOINTS, api_fetch,
    is_json_body, slug_path, warm_set_page,
)

TPL_OF = {slug: tpl for slug, tpl in ENDPOINTS}

UNIVERSE_DIR = os.path.join(DATA, "universe")

# Reduced endpoint sets (slugs must exist in fetch_set_bulk.ENDPOINTS).
TIER2_SLUGS = [
    "factsheet_fin_bs", "factsheet_fin_is", "factsheet_fin_cf",
    "factsheet_ratio", "factsheet_highlight", "factsheet_submission",
    "stock_latest_full",
]
TIER3_SLUGS = ["stock_latest_full", "stock_overview"]

REFRESH_DAYS = 6          # weekly cadence: refetch files older than this
OPERATING_TYPES = {"S", "P"}

ISO_DATE = re.compile(r"20\d{2}-\d{2}-\d{2}")


def today():
    return datetime.date.today().isoformat()


def tier1_tickers():
    """Tickers owned by the daily set50 chain (data/set50_stocks csvs).

    Falls back to already-harvested api dirs if the price dir is absent
    (fresh checkout) so the sweep never double-fetches the daily set.
    """
    price_dir = os.path.join(os.path.dirname(DATA), "set50_stocks")
    out = set()
    if os.path.isdir(price_dir):
        for f in os.listdir(price_dir):
            if f.endswith(".csv"):
                t = f[:-4].upper()
                if t not in INDEX_TICKERS:
                    out.add(t)
    if out or not os.path.isdir(API_DIR):
        return out
    for d in os.listdir(API_DIR):
        tdir = os.path.join(API_DIR, d)
        if os.path.isdir(tdir) and os.path.exists(
                os.path.join(tdir, "factsheet_fin_is.json")):
            out.add(d.upper())
    return out


def extract_symbols(payload):
    """Pull the instrument list out of the stock/list response.

    The API returns securitySymbols[] per the card's verified probe, but
    be liberal: accept data/result/lists and common key spellings.
    """
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("securitySymbols", "data", "result", "stocks", "items"):
            v = payload.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                for k2 in ("securitySymbols", "data", "result", "stocks", "items"):
                    v2 = v.get(k2)
                    if isinstance(v2, list):
                        return v2
    return []


def sym_of(item):
    if not isinstance(item, dict):
        return None
    for k in ("symbol", "ticker", "secCode", "stockSymbol", "sym"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip().upper()
    return None


def classify(symbols, t1):
    """-> (tier2, tier3, skipped_tier1) symbol lists + per-item records."""
    t2, t3, skipped = [], [], []
    for it in symbols:
        s = sym_of(it)
        if not s:
            continue
        if s in t1:
            skipped.append(s)
            continue
        st = str(it.get("securityType") or it.get("type") or "").strip().upper()
        (t2 if st in OPERATING_TYPES else t3).append(s)
    return sorted(set(t2)), sorted(set(t3)), sorted(set(skipped))


def fetch_universe(pg):
    """Fetch + snapshot the raw stock/list payload. Returns parsed payload."""
    s, ct, body = api_fetch(pg, "/api/set/stock/list?lang=th")
    if not (s == 200 and is_json_body(ct, body)):
        raise RuntimeError("stock/list fetch failed: HTTP %s ct=%s" % (s, ct))
    payload = json.loads(body)
    os.makedirs(UNIVERSE_DIR, exist_ok=True)
    base = os.path.join(UNIVERSE_DIR, today() + ".json")
    fp = base
    n = 1
    while os.path.exists(fp):          # second run same day -> -2 suffix
        fp = os.path.join(UNIVERSE_DIR, "%s-%d.json" % (today(), n))
        n += 1
    with open(fp, "w") as f:
        f.write(body)
    return payload, fp


def latest_snapshot():
    files = sorted(f for f in os.listdir(UNIVERSE_DIR)
                   if re.match(r"20\d{2}-\d{2}-\d{2}(-\d+)?\.json$", f))
    if not files:
        return None, None
    fp = os.path.join(UNIVERSE_DIR, files[-1])
    try:
        return json.load(open(fp)), fp
    except Exception:
        return None, fp


def fresh(path, refresh=False):
    if refresh or not os.path.exists(path):
        return False
    return (time.time() - os.path.getmtime(path)) < REFRESH_DAYS * 86400


def endpoint_paths(t, slugs):
    """Yield (slug, json_path, fail_path) per endpoint."""
    for slug in slugs:
        yield slug, slug_path(t, slug), slug_path(t, slug) + ".fail"


def run_sweep(pg, tier_map, refresh=False, budget_min=150):
    """tier_map: {tier: [symbols]}. Fetches reduced endpoints per tier.

    When budget_min > 0, tier3 checks elapsed wall time between tickers and
    exits cleanly (return 0) before the systemd hard timeout so downstream
    parse_set_factsheets.py still runs on the completed tier2 payload.
    """
    t0 = time.monotonic()
    budget_sec = budget_min * 60.0 if budget_min and budget_min > 0 else 0.0
    stats = {"ok": 0, "skip": 0, "fail": 0, "marked": 0, "budget_stop": False}
    slugs_of = {2: TIER2_SLUGS, 3: TIER3_SLUGS}
    for tier, ts in sorted(tier_map.items()):
        slugs = slugs_of[tier]
        for i, t in enumerate(ts):
            if tier == 3 and budget_sec > 0 and (time.monotonic() - t0) >= budget_sec:
                stats["budget_stop"] = True
                print("tier3 budget reached (%s min) at %d/%d (%s) — exiting gracefully stats=%s"
                      % (budget_min, i, len(ts), t, json.dumps(stats)), flush=True)
                return stats
            tdir = os.path.join(API_DIR, t)
            os.makedirs(tdir, exist_ok=True)
            for slug, fp, ff in endpoint_paths(t, slugs):
                if fresh(fp, refresh):
                    stats["skip"] += 1
                    continue
                if fresh(ff, refresh):       # known-dead endpoint marker
                    stats["marked"] += 1
                    continue
                path = TPL_OF[slug].format(t=t.lower())
                try:
                    s, ct, body = api_fetch(pg, path)
                    if s == 200 and is_json_body(ct, body):
                        with open(fp, "w") as f:
                            f.write(body)
                        if os.path.exists(ff):
                            os.remove(ff)
                        stats["ok"] += 1
                    elif s in (404, 410):
                        open(ff, "w").write(str(s))
                        stats["marked"] += 1
                    else:
                        stats["fail"] += 1
                        print("%s %s: HTTP %s non-JSON" % (t, slug, s),
                              flush=True)
                except Exception as e:
                    stats["fail"] += 1
                    print("%s %s: %s %s" % (t, slug, type(e).__name__,
                                            str(e)[:80]), flush=True)
                time.sleep(0.3)
            if (i + 1) % 50 == 0 or i + 1 == len(ts):
                print("tier%d %d/%d %s stats=%s" % (tier, i + 1, len(ts), t,
                                                    json.dumps(stats)),
                      flush=True)
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="ignore file freshness (full re-pull)")
    ap.add_argument("--dry-run", action="store_true",
                    help="classify universe only; uses newest snapshot, "
                         "no browser, no fetches")
    ap.add_argument("--from-snapshot", default=None,
                    help="path to a stock/list JSON instead of fetching")
    ap.add_argument("--budget-min", type=int, default=150,
                    help="graceful wall-clock budget in minutes for tier3 "
                         "(default 150; 0 = unlimited)")
    a = ap.parse_args()

    t1 = tier1_tickers()

    if a.dry_run or a.from_snapshot:
        if a.from_snapshot:
            payload = json.load(open(a.from_snapshot))
            src = a.from_snapshot
        else:
            payload, src = latest_snapshot()
            if payload is None:
                sys.exit("no universe snapshot in %s — run once live first"
                         % UNIVERSE_DIR)
        symbols = extract_symbols(payload)
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                  headless=False, args=["--no-sandbox"])
            ctx = b.new_context(locale="th-TH")
            pg = ctx.new_page()
            warm_set_page(pg)
            payload, src = fetch_universe(pg)
            symbols = extract_symbols(payload)
            t2, t3, skipped = classify(symbols, t1)
            meta = {
                "date": today(), "snapshot": os.path.basename(src),
                "total_symbols": len(symbols),
                "tier1_daily": len(skipped), "tier2_weekly": len(t2),
                "tier3_probe": len(t3),
                "by_securityType": {}, "by_market": {},
            }
            for it in symbols:
                if not isinstance(it, dict):
                    continue
                st = str(it.get("securityType") or "?").upper()
                mk = str(it.get("market") or "?").upper()
                meta["by_securityType"][st] = \
                    meta["by_securityType"].get(st, 0) + 1
                meta["by_market"][mk] = meta["by_market"].get(mk, 0) + 1
            meta["tier2"] = t2
            meta["tier3"] = t3
            mfp = os.path.join(UNIVERSE_DIR,
                               os.path.basename(src).replace(".json",
                                                             ".tiers.json"))
            with open(mfp, "w") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
            print("universe: %d symbols -> tier1=%d tier2=%d tier3=%d "
                  "(%s)" % (len(symbols), len(skipped), len(t2), len(t3),
                            os.path.basename(src)), flush=True)
            stats = run_sweep(pg, {2: t2, 3: t3}, refresh=a.refresh,
                              budget_min=a.budget_min)
            print("sweep:", json.dumps(stats), flush=True)
            b.close()
            return

    # dry-run / from-snapshot path: classify + report only
    t2, t3, skipped = classify(symbols, t1)
    meta = {"source": src, "total_symbols": len(symbols),
            "tier1_daily": len(skipped), "tier2_weekly": len(t2),
            "tier3_probe": len(t3)}
    print(json.dumps(meta, ensure_ascii=False, indent=1))
    print("tier2 sample:", t2[:10])
    print("tier3 sample:", t3[:10])


if __name__ == "__main__":
    main()
