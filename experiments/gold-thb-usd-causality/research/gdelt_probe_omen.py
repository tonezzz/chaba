#!/usr/bin/env python3
"""Probe GDELT DOC 2.0 timeline modes FROM omen (clean IP).
Prints status + parsed shape summary for each test."""
import json
import sys
import time
import urllib.parse
import urllib.request
import urllib.error

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (news sentiment backfill)"}


def fetch(params, tries=5):
    url = BASE + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=90) as r:
                body = r.read().decode("utf-8", "replace")
            if body.lstrip().startswith("Please limit"):
                raise urllib.error.HTTPError(url, 429, "rate", {}, None)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(45 * (i + 1), 180)
                print(f"  429 try{i+1} -> sleep {wait}s", flush=True)
                time.sleep(wait)
                continue
            print(f"  HTTP {e.code}: {e.read()[:200]}", flush=True)
            return None
        except Exception as e:
            print(f"  err {e} -> sleep 30s", flush=True)
            time.sleep(30)
    return None


def show(tag, body):
    print(f"\n===== {tag} =====", flush=True)
    if body is None:
        print("FAILED", flush=True)
        return None
    print(f"bytes={len(body)}", flush=True)
    try:
        d = json.loads(body)
    except Exception:
        print("NOT JSON:", body[:300], flush=True)
        return None
    print("top keys:", list(d.keys()), flush=True)
    qd = d.get("query_details", {})
    print("query_details:", json.dumps(qd)[:300], flush=True)
    tl = d.get("timeline")
    if isinstance(tl, list):
        for s in tl:
            data = s.get("data", [])
            print(f"series={s.get('series')!r} n={len(data)} "
                  f"first={data[0] if data else None} "
                  f"last={data[-1] if data else None}", flush=True)
    elif isinstance(tl, dict):
        print("timeline dict keys:", list(tl.keys())[:10], flush=True)
    for k in d:
        if k not in ("timeline", "query_details"):
            v = d[k]
            print(f"extra[{k}]: {json.dumps(v)[:200]}", flush=True)
    return d


Q = "gold"
tests = [
    ("volraw_week", dict(query=Q, mode="timelinevolraw", format="json",
                         startdatetime="20261206000000",
                         enddatetime="20261213000000")),
    ("tone_week", dict(query=Q, mode="timelinetone", format="json",
                       startdatetime="20261206000000",
                       enddatetime="20261213000000")),
    ("volraw_2021jan", dict(query=Q, mode="timelinevolraw", format="json",
                            startdatetime="20210101000000",
                            enddatetime="20210131000000")),
    ("tone_2021jan", dict(query=Q, mode="timelinetone", format="json",
                          startdatetime="20210101000000",
                          enddatetime="20210131000000")),
    ("volraw_2021q1", dict(query=Q, mode="timelinevolraw", format="json",
                           startdatetime="20210101000000",
                           enddatetime="20210401000000")),
    ("volraw_2019", dict(query=Q, mode="timelinevolraw", format="json",
                         startdatetime="20190101000000",
                         enddatetime="20190201000000")),
]

results = {}
for tag, p in tests:
    print(f"\n>>> {tag}", flush=True)
    body = fetch(p)
    results[tag] = show(tag, body)
    time.sleep(15)

# save raw bodies? re-fetch not needed; save parsed summaries
with open("/tmp/gdelt_probe_out.json", "w") as f:
    json.dump({k: (v if v is not None else None) for k, v in
               [(t, results[t]) for t in results]}, f, default=str)
print("\nPROBE DONE", flush=True)
