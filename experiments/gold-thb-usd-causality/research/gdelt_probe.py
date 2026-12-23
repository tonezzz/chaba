#!/usr/bin/env python3
"""Probe GDELT DOC 2.0 timeline modes: reach + response shape.

Patient fetcher: ~20s base spacing, 429 -> exponential backoff.
Prints status + first bytes of each response to stdout.
"""
import json
import sys
import time
import urllib.request
import urllib.error

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (news sentiment backfill)"}


def fetch(params, tries=6):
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
                wait = min(60 * (i + 1), 240)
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
        return
    print(body[:1200], flush=True)
    try:
        d = json.loads(body)
        print(f"[json keys: {list(d)[:10]}]", flush=True)
        if "timeline" in d:
            tl = d["timeline"]
            print(f"[timeline type={type(tl).__name__} len={len(tl) if hasattr(tl,'__len__') else '?'}]", flush=True)
            if isinstance(tl, list) and tl:
                print(f"[first: {json.dumps(tl[0])[:300]}]", flush=True)
                print(f"[last:  {json.dumps(tl[-1])[:300]}]", flush=True)
    except Exception as e:
        print(f"[not json: {e}]", flush=True)


import urllib.parse

Q = "gold"
tests = [
    ("volraw_recent", dict(query=Q, mode="timelinevolraw", format="json",
                           startdatetime="20261206000000",
                           enddatetime="20261213000000")),
    ("tone_recent", dict(query=Q, mode="timelinetone", format="json",
                         startdatetime="20261206000000",
                         enddatetime="20261213000000")),
    ("volraw_2021", dict(query=Q, mode="timelinevolraw", format="json",
                         startdatetime="20210101000000",
                         enddatetime="20210131000000")),
    ("tone_2021", dict(query=Q, mode="timelinetone", format="json",
                       startdatetime="20210101000000",
                       enddatetime="20210131000000")),
    ("volraw_2021_q", dict(query=Q, mode="timelinevolraw", format="json",
                           startdatetime="20210701000000",
                           enddatetime="20211001000000")),
]

for tag, p in tests:
    print(f"\n>>> {tag} {p}", flush=True)
    body = fetch(p)
    show(tag, body)
    time.sleep(20)
print("\nPROBE DONE", flush=True)
