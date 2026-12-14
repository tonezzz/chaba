#!/usr/bin/env python3
"""Download SET50/SET100 semi-annual index-review files.

Source: the constituents-list page on www.set.or.th links ~55 official
review documents (XLS for 2005-2014, PDF for 2015+) hosted on
media.set.or.th, which is NOT behind the Incapsula wall that guards
www.set.or.th HTML pages — direct GET works.

The manifest below was extracted from
  /en/market/information/securities-list/constituents-list-set50-set100
( Wayback snapshot 2025-05-12 used to re-derive if the page changes ).

Run from experiments/gold-thb-usd-causality/:
  python3 live/fetch_set_index_reviews.py [--force]
"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "set_index_reviews" / "files"
MANIFEST_FILE = Path(__file__).resolve().parent / "set_index_review_files.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}


def load_manifest():
    return [tuple(x) for x in json.loads(MANIFEST_FILE.read_text())]

# manifest name -> on-disk filename (urls without a clean extension get
# the suffix from the url path)
def disk_name(name, url):
    for ext in (".pdf", ".xls", ".xlsx"):
        if url.lower().endswith(ext):
            return name + ext
    return name + ".bin"


def main():
    force = "--force" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    ok = skip = 0
    for name, url in load_manifest():
        dest = OUT / disk_name(name, url)
        if dest.exists() and dest.stat().st_size > 1000 and not force:
            skip += 1
            continue
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=120) as r, \
                    open(dest, "wb") as f:
                f.write(r.read())
            ok += 1
            print(f"  {dest.name} <- {url.rsplit('/', 1)[-1]}")
        except Exception as e:  # noqa: BLE001
            print(f"  !! {name}: {e}")
    print(f"done: {ok} fetched, {skip} cached -> {OUT}")


if __name__ == "__main__":
    main()
