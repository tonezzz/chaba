#!/usr/bin/env python3
"""Wave-2 global index/FX ingest — card global-markets-wave-2 (OPS-2427,
2026-12-14). Extends the OPS-2426 (global-index-macro-bars-ingest) symbol
list with the wide-net Asia/Europe/LatAm panel.

Sibling note: OPS-2426's live/fetch_global_indexes.py lands the wave-1
US/macro set (^GSPC ^DJI ^IXIC ^RUT ^VIX DX.F US10Y via stooq). This
script is deliberately standalone (own SERIES table, own filenames) so
the two dispatches do not race on the same file; a follow-up can fold
both tables into one fetcher.

Source: Yahoo chart API, chunked 2y period1/period2 windows — reuses
fetch_funds.fetch_yahoo_bars / merge_yahoo (same daily OHLCV+adj_close
schema as the rest of data/). stooq was unusable from dispatch hosts at
write time (JS proof-of-work challenge on every request).

Symbol resolutions / documented misses:
  csi300      000300.SS (CSI 300 Index) returns a single bar on Yahoo
              -> proxied by 510300.SS (CSI300 ETF, ~0.1% tracking diff)
  tw50        no free FTSE TWSE Taiwan 50 feed -> 0050.TW is the
              TAIEX-tracking ETF (REDUNDANT with ^TWII by construction;
              kept so the correlation screen can demonstrate the drop)
  topix       1306.T Yahoo feed is decorrelated from Nikkei (daily-ret
              corr ~0.19 vs ~0.88 for sibling TOPIX ETFs) -> 1305.T
  msci_world  URTH (iShares MSCI World ETF) — no free MSCI index feed
  msci_em     EEM (iShares MSCI Emerging Markets ETF)
  msci_taiwan EWT (iShares MSCI Taiwan ETF) — extra wide-net entry
  eurthb      EURTHB=X exists on Yahoo directly (n~780/3y verified)
  set         ^SET.BK serves only monthly bars on Yahoo (verified
              2026-12-14: interval=1d returns 1 row) -> bootstrap from
              siamchart EOD archives via fetch_funds._fetch_zip
              (SIAM_FULL, ~102MB, since BOOTSTRAP_SINCE). Same
              'siamchart' schema as the lab's canonical set.csv; if a
              siamchart-sourced set.csv already exists it is left
              alone (merge_file upserts, existing rows frozen).

Usage:
  .venv/bin/python live/fetch_global_indexes_wave2.py [--data-dir data]
      [--only name,name] [--dry-run]
"""
import argparse
import os
import signal
import socket
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_funds as ff  # noqa: E402  (chunked yahoo fetch + merge)

# dispatch hosts get Yahoo 429s on the lab's plain UA; browser UA verified
ff.UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
         "Accept": "application/json",
         "Referer": "https://finance.yahoo.com/"}

# name -> (yahoo symbol, region, channel hypothesis note)
SERIES = {
    # --- benchmarks (also needed by the wave-2 screen itself) ---
    # NOTE: "set" is intentionally NOT here — Yahoo ^SET.BK is monthly
    # only; set.csv is bootstrapped from siamchart below instead.
    "spx":       ("^GSPC",      "US",      "baseline regressor (Phase D)"),
    # --- China ---
    "sse":       ("000001.SS",  "CN",      "SSE Composite"),
    "csi300":    ("510300.SS",  "CN",      "CSI300 ETF proxy (000300.SS broken)"),
    "hsi":       ("^HSI",       "HK",      "Hang Seng"),
    # --- Japan ---
    "nikkei":    ("^N225",      "JP",      "Nikkei 225"),
    "topix":     ("1305.T",     "JP",      "TOPIX ETF proxy (1306.T Yahoo feed bad: corr 0.19 vs Nikkei; 1305.T verified 0.87)"),
    # --- India ---
    "sensex":    ("^BSESN",     "IN",      "BSE Sensex"),
    "nifty":     ("^NSEI",      "IN",      "Nifty 50"),
    # --- Europe ---
    "stoxx50":   ("^STOXX50E",  "EU",      "Euro Stoxx 50"),
    "dax":       ("^GDAXI",     "EU",      "DAX"),
    "ftse":      ("^FTSE",      "UK",      "FTSE 100"),
    "cac40":     ("^FCHI",      "EU",      "CAC 40"),
    # --- Korea / Taiwan ---
    "kospi":     ("^KS11",      "KR",      "KOSPI"),
    "kospi200":  ("069500.KS",  "KR",      "KOSPI200 ETF proxy"),
    "twii":      ("^TWII",      "TW",      "TAIEX"),
    "tw50":      ("0050.TW",    "TW",      "TAIEX-tracking ETF (TW50 miss)"),
    "msci_taiwan": ("EWT",      "TW",      "MSCI Taiwan ETF (extra)"),
    # --- Brazil / aggregates ---
    "bovespa":   ("^BVSP",      "BR",      "Bovespa"),
    "msci_world": ("URTH",      "US",      "MSCI World ETF proxy"),
    "msci_em":   ("EEM",        "US",      "MSCI EM ETF proxy"),
    # --- FX crosses (carry-trade channel) ---
    "usdcny":    ("CNY=X",      "FX",      "USD/CNY"),
    "usdjpy":    ("JPY=X",      "FX",      "USD/JPY (carry pair)"),
    "usdkrw":    ("KRW=X",      "FX",      "USD/KRW"),
    "eurusd":    ("EURUSD=X",   "FX",      "EUR/USD"),
    "eurthb":    ("EURTHB=X",   "FX",      "EUR/THB"),
}

MIN_BARS = 500  # ~2y of daily bars; below this the series is a documented miss

# Wall-clock guards for the siamchart set.csv bootstrap (card
# global-index-bars-hangs-post-fetch-on-sy-a3f10c, 2026-12-29). The
# daily unit runs under TimeoutStartSec=900 (ssot.jobs.yml
# global-index-bars, timeout: 15m) SHARED with fetch_global_indexes.py,
# which runs first in the same ExecStart. urlopen(timeout=N) bounds
# each socket op, not the call: socket.create_connection retries every
# resolved address with the full timeout each, so a blackholed route
# (observed: SYN-SENT to :443 for ~15min) or a stalled 102MB zip can
# outlive the unit budget — systemd then reports service_result=timeout
# even though every fetch already succeeded. SIGALRM is the only bound
# that covers DNS + multi-address connect + slow reads.
#   UNIT_BUDGET_S  — assumed seconds left in the unit when this script
#                    starts (env override for other wrappers).
#   BOOTSTRAP_CAP_S — hard cap on the whole bootstrap block.
UNIT_BUDGET_S = float(os.environ.get("GLOBAL_INDEX_WAVE2_BUDGET_S", "600"))
BOOTSTRAP_CAP_S = float(os.environ.get("GLOBAL_INDEX_BOOTSTRAP_CAP_S", "240"))
_T0 = time.monotonic()


def _bootstrap_left() -> float:
    return min(BOOTSTRAP_CAP_S, UNIT_BUDGET_S - (time.monotonic() - _T0))


def _siamchart_bootstrap(set_path):
    """set.csv daily bootstrap from siamchart EOD zips, deadline-guarded.

    set.csv thin/missing -> pull SIAM_FULL (~102MB, since BOOTSTRAP_SINCE)
    then top up current YTD from SIAM_YEAR. A fast TCP probe fails dead
    routes in seconds instead of burning per-address connect timeouts;
    SIGALRM hard-caps the whole block so the unit exits cleanly rather
    than being SIGKILLed by TimeoutStartSec after data already landed.
    """
    budget = _bootstrap_left()
    if budget < 30:
        print("set.csv bootstrap skipped — unit budget nearly exhausted",
              flush=True)
        return

    def _boom(signum, frame):
        raise TimeoutError("siamchart bootstrap budget exhausted")

    old = signal.signal(signal.SIGALRM, _boom)
    signal.setitimer(signal.ITIMER_REAL, budget)
    try:
        host = urllib.parse.urlsplit(ff.SIAM_FULL).hostname
        try:
            with socket.create_connection((host, 443), timeout=10):
                pass
        except OSError as e:
            print(f"set.csv siamchart unreachable ({e}) — skip bootstrap",
                  flush=True)
            return
        got = ff._fetch_zip(ff.SIAM_FULL, ["SET"],
                            timeout=min(600, budget),
                            since=ff.BOOTSTRAP_SINCE)
        added = ff.merge_file(set_path, "siamchart", got.get("SET", {}))
        print(f"set.csv siamchart: +{added} rows", flush=True)
        # SIAM_FULL ends at last year-end — top up current YTD
        left = _bootstrap_left()
        if left < 30:
            print("set.csv year top-up skipped — budget exhausted",
                  flush=True)
            return
        yr = ff._fetch_zip(ff.SIAM_YEAR, ["SET"], timeout=min(300, left))
        added = ff.merge_file(set_path, "siamchart",
                              yr.get("SET", {}))
        print(f"set.csv siamchart year: +{added} rows", flush=True)
    except TimeoutError as e:
        print(f"set.csv bootstrap aborted: {e}", file=sys.stderr,
              flush=True)
    except Exception as e:
        print(f"set.csv siamchart bootstrap err: {e}", file=sys.stderr,
              flush=True)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--only", default=None, help="comma-separated names")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    data = Path(args.data_dir)
    data.mkdir(parents=True, exist_ok=True)
    names = (args.only.split(",") if args.only else list(SERIES))
    results = {}
    for name in names:
        symbol, region, note = SERIES[name]
        path = data / f"{name}.csv"
        if args.dry_run:
            print(f"{name:12s} {symbol:12s} {region} -> {path.name}")
            continue
        try:
            n = ff.merge_yahoo(path, symbol)
            # merge_yahoo returns merge_file result; count rows as sanity
            import csv
            with open(path) as f:
                rows = sum(1 for _ in f) - 1
            ok = "ok" if rows >= MIN_BARS else "THIN"
            results[name] = {"symbol": symbol, "rows": rows,
                             "status": ok, "note": note}
            print(f"{name:12s} {symbol:12s} rows={rows} {ok}", flush=True)
        except Exception as e:
            results[name] = {"symbol": symbol, "rows": 0,
                             "status": "MISS", "note": note,
                             "error": str(e)[:200]}
            print(f"{name:12s} {symbol:12s} MISS {e}", file=sys.stderr,
                  flush=True)
    if not args.dry_run:
        import json
        out = data / "global_indexes_wave2_fetch.json"
        out.write_text(json.dumps({"series": results}, indent=1))
        print(f"wrote {out}")

    # set.csv bootstrap: Yahoo ^SET.BK is monthly-only, so pull daily
    # bars from the siamchart EOD archive when the file is missing/thin.
    if not args.dry_run:
        set_path = data / "set.csv"
        rows = 0
        if set_path.exists():
            with open(set_path) as f:
                rows = sum(1 for _ in f) - 1
        if rows < MIN_BARS:
            print("set.csv thin/missing — siamchart bootstrap", flush=True)
            _siamchart_bootstrap(set_path)


if __name__ == "__main__":
    main()
