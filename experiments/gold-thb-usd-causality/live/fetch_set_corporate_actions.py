#!/usr/bin/env python3
"""Harvest SET corporate-action + dividend-history endpoints for an
explicit ticker list -> data/set50_factsheets/api/<T>/*.json.

Focused sibling of fetch_set_bulk.py (card
trading-corporate-action-total-return): the bulk harvester covers only
the set50_stocks universe; this one takes any symbol list so the SET100
+ point-in-time (delisted) names get the same cache. Only two endpoints
are fetched per ticker:

  stock_corpaction  /api/set/stock/{t}/corporate-action?lang=th
                    (all CA types: XD cash div, XD(ST) stock div,
                     XB/XR/XW rights & warrants, XM meetings)
  stock_divhist     /api/set/stock/{t}/corporate-action/historical
                    ?caType=XD&lang=th  (XD-only history; cross-check
                    + fallback when corporate-action is thin)

Same warmed-page Incapsula path and resumable per-ticker JSON layout as
fetch_set_bulk.py — existing api/<T>/ files are skipped unless
--refresh. Delisted symbols may 404/empty: failures are logged per
ticker and the run continues.

Run on tony-dell (playwright + xvfb + google-chrome live in the lab
venv):

  xvfb-run -a .venv/bin/python live/fetch_set_corporate_actions.py \
      --tickers-file /tmp/ca_tickers.txt

  # or derive the list from a stocks dir (CSV stems, index rows excl.):
  xvfb-run -a .venv/bin/python live/fetch_set_corporate_actions.py \
      --symbols-dir data/set_pit_stocks
"""
import argparse
import json
import sys
import time
from pathlib import Path

INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}

CA_ENDPOINTS = [
    ("stock_corpaction", "/api/set/stock/{t}/corporate-action?lang=th"),
    ("stock_divhist",    "/api/set/stock/{t}/corporate-action/historical?caType=XD&lang=th"),
]


def ticker_list(args):
    if args.tickers:
        return [t.strip().upper() for t in args.tickers.split(",")
                if t.strip()]
    if args.tickers_file:
        return [ln.strip().upper() for ln in
                Path(args.tickers_file).read_text().splitlines()
                if ln.strip() and not ln.startswith("#")]
    if args.symbols_dir:
        d = Path(args.symbols_dir)
        return sorted(p.stem.upper() for p in d.glob("*.csv")
                      if p.stem.upper() not in INDEX_TICKERS)
    raise SystemExit("need --tickers, --tickers-file, or --symbols-dir")


def load_bulk(args):
    """Import fetch_set_bulk from --live-dir, the script's own dir, or
    <cwd>/live (covers repo runs and scp'd remote runs)."""
    cands = []
    if args.live_dir:
        cands.append(Path(args.live_dir))
    cands += [Path(__file__).resolve().parent, Path.cwd() / "live",
              Path.cwd()]
    for c in cands:
        if (c / "fetch_set_bulk.py").exists():
            sys.path.insert(0, str(c))
            import fetch_set_bulk as fb
            return fb
    raise SystemExit("fetch_set_bulk.py not found — pass --live-dir")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default=None, help="comma list")
    ap.add_argument("--tickers-file", default=None)
    ap.add_argument("--symbols-dir", default=None,
                    help="dir of <T>.csv price files")
    ap.add_argument("--api-dir", default=None,
                    help="api cache dir (default <cwd>/data/set50_factsheets/api "
                         "or <script-tree>/data/set50_factsheets/api)")
    ap.add_argument("--live-dir", default=None,
                    help="dir containing fetch_set_bulk.py (remote runs)")
    ap.add_argument("--refresh", action="store_true",
                    help="re-fetch even when a non-empty JSON exists")
    ap.add_argument("--sleep", type=float, default=0.3)
    args = ap.parse_args()

    fb = load_bulk(args)

    api_dir = Path(args.api_dir) if args.api_dir else (
        Path.cwd() / "data" / "set50_factsheets" / "api"
        if (Path.cwd() / "data" / "set50_factsheets" / "api").is_dir()
        else Path(__file__).resolve().parent.parent
        / "data" / "set50_factsheets" / "api")
    api_dir.mkdir(parents=True, exist_ok=True)

    ts = ticker_list(args)
    stats = {"ok": 0, "skip": 0, "fail": 0, "empty": 0}
    fails = []
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        fb.warm_set_page(pg)
        for i, t in enumerate(ts):
            tdir = api_dir / t
            tdir.mkdir(parents=True, exist_ok=True)
            tl = t.lower()
            ticker_fail = False
            for slug, tpl in CA_ENDPOINTS:
                fp = tdir / (slug + ".json")
                if not args.refresh and fp.exists() and fp.stat().st_size > 4:
                    stats["skip"] += 1
                    continue
                path = tpl.format(t=tl)
                try:
                    s, ct, body = fb.api_fetch(pg, path)
                    if s == 200 and fb.is_json_body(ct, body):
                        stripped = body.strip()
                        if stripped in ("[]", "null", "{}"):
                            stats["empty"] += 1
                            fp.write_text(stripped)
                        else:
                            fp.write_text(body)
                            stats["ok"] += 1
                    else:
                        stats["fail"] += 1
                        ticker_fail = True
                        print(f"[{i+1}/{len(ts)}] {t} {slug}: HTTP {s} "
                              f"non-JSON", flush=True)
                except Exception as e:
                    stats["fail"] += 1
                    ticker_fail = True
                    print(f"[{i+1}/{len(ts)}] {t} {slug}: "
                          f"{type(e).__name__} {str(e)[:80]}", flush=True)
                time.sleep(args.sleep)
            if ticker_fail:
                fails.append(t)
            if (i + 1) % 10 == 0 or i + 1 == len(ts):
                print(f"[{i+1}/{len(ts)}] {t} "
                      f"stats={json.dumps(stats)}", flush=True)
        b.close()
    print("CA harvest:", json.dumps(stats), flush=True)
    if fails:
        print("tickers with >=1 failed endpoint:", ",".join(fails),
              flush=True)


if __name__ == "__main__":
    main()
