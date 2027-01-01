#!/usr/bin/env python3
"""Forecast-ledger repair — re-open terminal-invalid resolutions whose
cause was a resolver-side bug, not genuinely missing data (born
2027-01-01, dr80-us-stock-screen: the DR80: prefix strip bug turned
every DR80 resolution into invalid/'no daily series' even though the
siamchart EOD series existed and was fresh).

An invalid resolution is normally terminal — resolved_keys() blocks
re-resolution forever. When the invalidity is ours (bug), the honest
fix is to remove the bad rows and let the next forecast_resolve run
re-resolve them against real data:

  1. scan resolutions.jsonl for status=invalid + reason matching
     'no daily series' (or --reason-regex);
  2. keep only rows whose prediction's asset NOW has a non-empty
     daily series — genuinely-missing-data invalids stay terminal;
  3. rewrite resolutions.jsonl without those rows (timestamped backup
     alongside first — the ledger is append-only by design, so every
     rewrite must leave the original bytes recoverable);
  4. delete the same (prediction_id, horizon) rows from the Postgres
     mirror (ON CONFLICT DO NOTHING would otherwise drop the corrected
     re-resolution).

Run (from the lab dir, on the host with the data):
  .venv/bin/python live/forecast_repair.py            # dry run
  .venv/bin/python live/forecast_repair.py --apply    # rewrite + pg delete
  .venv/bin/python live/forecast_resolve.py           # re-resolve
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402
import forecast_resolve as fr  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="rewrite the ledger + delete PG rows "
                         "(default: dry run)")
    ap.add_argument("--reason-regex", default="no daily series",
                    help="which invalid reasons are repairable")
    args = ap.parse_args()

    rx = re.compile(args.reason_regex)
    preds = {p["prediction_id"]: p for p in fl.load_predictions()
             if p.get("prediction_id")}
    daily = fr.load_daily()
    empty_intra = {"xau": {}, "thb": {}}
    resolutions = fl.load_resolutions()

    repairable, keep, no_series_still = [], [], []
    for r in resolutions:
        if r.get("status") != "invalid" or not rx.search(
                r.get("reason") or ""):
            keep.append(r)
            continue
        pred = preds.get(r.get("prediction_id"))
        asset = (pred or {}).get("asset") or "XAU_THB_BG"
        spec = fr.series_for_asset(asset, daily, empty_intra)
        if spec.get("series"):
            repairable.append((r, asset))
        else:
            no_series_still.append((r, asset))
            keep.append(r)

    print(f"resolutions on file: {len(resolutions)}")
    print(f"repairable invalid rows: {len(repairable)}")
    for r, asset in repairable[:20]:
        print(f"  repair: {r['prediction_id'][:12]} {r['horizon']:<4} "
              f"{asset} (invalid since {r.get('resolved_ts','?')[:10]})")
    if len(repairable) > 20:
        print(f"  ... +{len(repairable) - 20} more")
    print(f"still no series (stay terminal): {len(no_series_still)}")

    if not repairable:
        print("nothing to do")
        return 0
    if not args.apply:
        print("dry run — pass --apply to rewrite the ledger")
        return 0

    # backup then rewrite without the repairable rows
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = fl.RESOLUTIONS.with_suffix(f".jsonl.bak-{ts}")
    backup.write_bytes(fl.RESOLUTIONS.read_bytes())
    with fl.RESOLUTIONS.open("w") as f:
        for r in keep:
            f.write(json.dumps(r, default=str) + "\n")
    print(f"backup: {backup}")
    print(f"rewrote {fl.RESOLUTIONS}: {len(keep)} rows "
          f"(removed {len(repairable)})")

    # PG mirror: delete the rows so the re-resolution upsert lands
    if fl._pg_ok():
        try:
            fl._pg_exec(fl._DDL)
            vals = ",".join(
                "('%s','%s')" % (r["prediction_id"], r["horizon"])
                for r, _ in repairable)
            fl._pg_exec(
                "DELETE FROM forecast_resolutions WHERE "
                f"(prediction_id, horizon) IN ({vals});")
            print(f"pg mirror: deleted {len(repairable)} rows")
        except Exception as e:
            print(f"pg mirror delete failed (best-effort): {e}",
                  file=sys.stderr)
    print("next: run forecast_resolve.py — the re-opened horizons "
          "re-resolve against the live series")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
