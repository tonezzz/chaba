#!/usr/bin/env python3
"""Build news_sentiment_<asset>_hist.csv files from gdelt_backfill.py
raw chunk JSONs.

Input : /tmp/gdelt_raw/{theme}_{start}_{end}.{mode}.json
        (timelinevolraw = article counts, timelinetone = avg tone)
Output: data/news_sentiment_{xau,thb,set}_hist.csv
        date,score,n_headlines,source

LOOKBACK PARITY with the live collector (news_sentiment.py): the live
score stamped day T is the mean of per-article scores over the trailing
lookback_h window (xau 30h, thb 120h, set 168h). Here the same window is
applied to GDELT daily aggregates: score(T) = volume-weighted mean of
per-day mean tone over the trailing window_days = ceil(lookback_h/24)
calendar days ending at T (xau 2d, thb 5d, set 7d); n_headlines = total
article volume in the window. Days with zero window volume get
score=0,n=0 (explicit neutral — does NOT ffill stale sentiment).

TONE SCALE: GDELT tone is not the finance lexicon. score =
clip(tone / TONE_SCALE, -1, 1) with TONE_SCALE=10.0 — chosen so the
[-1,1] range and the SENT_FLOOR=0.10 convention stay meaningful; the
raw mean tone is also emitted? No — kept schema-compatible. The scale
choice is documented in the card report; sensitivity to it is a known
seam (construct differs from lexicon regardless).
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

RAW = Path("/tmp/gdelt_raw")
DATA = Path(__file__).parent.parent / "data"

# asset -> (theme key, lookback_h from news_sentiment.py ASSETS)
ASSETS = {
    "xau": ("xau", 30),
    "thb": ("thb", 120),
    "set": ("set", 168),
}
TONE_SCALE = 10.0


def parse_dt(s):
    # "20261206T040000Z" or "2026-12-06 04:00:00" variants
    s = s.strip().replace("-", "").replace(":", "").replace(" ", "T")
    s = s.rstrip("Z")
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(s[:15] if "T" in s else s[:8], fmt)
        except ValueError:
            continue
    return None


def daily_from_file(path):
    """Return {date: (sum_value, n_buckets)} from one timeline JSON."""
    try:
        d = json.loads(path.read_text())
    except Exception:
        return {}
    out = defaultdict(float)
    tl = d.get("timeline")
    series_list = tl if isinstance(tl, list) else [tl] if isinstance(tl, dict) else []
    for s in series_list:
        if not isinstance(s, dict):
            continue
        for pt in s.get("data", []) or []:
            dt = parse_dt(str(pt.get("date", "")))
            if dt is None:
                continue
            val = pt.get("value")
            try:
                val = float(val)
            except (TypeError, ValueError):
                continue
            out[dt.date()] += val
    return dict(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(RAW))
    ap.add_argument("--tone-scale", type=float, default=TONE_SCALE)
    a = ap.parse_args()
    raw = Path(a.raw)
    DATA.mkdir(exist_ok=True)

    for asset, (theme, lookback_h) in ASSETS.items():
        # File naming (gdelt_full_fetch.py / gdelt_fetch2.py):
        #   {theme}.{mode}.json          = full-range 2021->now
        #   {theme}.{mode}.yYYYY.json    = yearly chunk fallback
        # Prefer the full-range file when present; otherwise merge the
        # (non-overlapping) yearly chunks. Never mix both — that would
        # double-count overlapping days.
        def pick(mode):
            full = raw / f"{theme}.{mode}.json"
            if full.exists() and full.stat().st_size > 100:
                return [full]
            return sorted(raw.glob(f"{theme}.{mode}.y*.json"))

        vol_files = pick("timelinevolraw")
        tone_files = pick("timelinetone")
        if not vol_files and not tone_files:
            print(f"[{asset}] no raw chunks — skipped")
            continue
        print(f"[{asset}] vol files={[f.name for f in vol_files]} "
              f"tone files={[f.name for f in tone_files]}")
        vol = defaultdict(float)
        cnt = defaultdict(int)
        for f in vol_files:
            for d, v in daily_from_file(f).items():
                vol[d] += v
                cnt[d] += 1
        # tone: need per-day MEAN tone. timelinetone buckets may be
        # sub-daily; weight each bucket equally within a day is wrong if
        # buckets are uneven — but timelinetone 'value' is already the
        # per-bucket average; daily mean ~= mean of bucket values
        # (bucket sizes roughly uniform at day resolution).
        tone_sum = defaultdict(float)
        tone_n = defaultdict(int)
        for f in tone_files:
            for d, v in daily_from_file(f).items():
                tone_sum[d] += v
                tone_n[d] += 1
        tone = {d: tone_sum[d] / tone_n[d] for d in tone_n}

        days = sorted(set(vol) | set(tone))
        if not days:
            print(f"[{asset}] parsed 0 days — skipped")
            continue
        win = max(1, math.ceil(lookback_h / 24.0))
        all_days = []
        d0, d1 = days[0], days[-1]
        cur = d0
        while cur <= d1:
            all_days.append(cur)
            cur += timedelta(days=1)

        rows = []
        for d in all_days:
            w = [x for x in all_days
                 if d - timedelta(days=win - 1) <= x <= d]
            v = sum(vol.get(x, 0.0) for x in w)
            # volume-weighted tone: approximate by weighting each day's
            # mean tone by that day's article volume
            tw = sum(tone.get(x, 0.0) * vol.get(x, 0.0) for x in w)
            tv = sum(vol.get(x, 0.0) for x in w if x in tone)
            t = tw / tv if tv > 0 else 0.0
            score = max(-1.0, min(1.0, t / a.tone_scale))
            rows.append((d.isoformat(), f"{score:.4f}", int(round(v)),
                         "gdelt_timeline"))
        out = DATA / f"news_sentiment_{asset}_hist.csv"
        with open(out, "w") as fh:
            fh.write("date,score,n_headlines,source\n")
            for r in rows:
                fh.write(",".join(map(str, r)) + "\n")
        nz = sum(1 for r in rows if float(r[2]) > 0)
        print(f"[{asset}] {out.name}: {len(rows)} days "
              f"({rows[0][0]}..{rows[-1][0]}), {nz} with volume>0, "
              f"win={win}d")


if __name__ == "__main__":
    main()
