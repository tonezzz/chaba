#!/usr/bin/env python3
"""chaba-find.py — ranked search over the master capability catalog
(OPS-3808). Exact-token + fuzzy matching across id/name/summary/howto,
kind-weighted so actionable surfaces (doors, scripts, playbooks) rank
above passive docs when scores tie.

Usage:
    chaba-find.py <query...>        # ranked search
    chaba-find.py --kind job backup # restrict to a kind
    chaba-find.py --json trading    # machine-readable output
    chaba-find.py --stats           # catalog overview
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

def _find_root() -> Path:
    for up in Path(__file__).resolve().parents:
        if (up / "docs" / "ssot").is_dir():
            return up
    return Path(__file__).resolve().parents[2]
ROOT = _find_root()
CATALOG = ROOT / "docs" / "ssot" / "generated" / "master-catalog.yml"

# actionable beats passive on ties; write-capable surfaces get a small
# boost because finding-the-door is usually the intent
KIND_WEIGHT = {
    "http-door": 6, "script": 5, "playbook": 4, "job": 3,
    "mddb-collection": 3, "agent-skill": 2, "runbook": 1,
}


def load() -> dict:
    if not CATALOG.exists():
        print(f"catalog missing — run scripts/master-catalog-build.py",
              file=sys.stderr)
        sys.exit(1)
    return yaml.safe_load(CATALOG.read_text())


def score(entry: dict, terms: list[str]) -> tuple[float, list[str]]:
    hay_id = entry.get("id", "").lower()
    hay_name = entry.get("name", "").lower()
    hay_sum = entry.get("summary", "").lower()
    hay_how = entry.get("howto", "").lower()
    total, hits = 0.0, []
    for t in terms:
        s = 0.0
        if t in hay_id:
            s += 10
        if t in hay_name:
            s += 8
        if t in hay_sum:
            s += 4
        if t in hay_how:
            s += 2
        if s:
            hits.append(t)
            total += s
    # coverage: matching MORE distinct terms beats deep match on one
    coverage = len(hits) / max(len(terms), 1)
    total *= (0.5 + 0.5 * coverage * 2)
    total += KIND_WEIGHT.get(entry.get("kind"), 0) * 0.5
    return total, hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query", nargs="*")
    ap.add_argument("--kind", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--limit", type=int, default=8)
    args = ap.parse_args()

    cat = load()
    if args.stats:
        print(f"catalog: {cat['n_entries']} entries, generated "
              f"{cat['generated_at']}")
        for k, n in sorted(cat["kind_counts"].items(), key=lambda x: -x[1]):
            print(f"  {k}: {n}")
        return 0
    if not args.query:
        ap.error("need a query (or --stats)")

    terms = [t.lower() for t in args.query]
    results = []
    for e in cat.get("entries") or []:
        if args.kind and e.get("kind") != args.kind:
            continue
        s, hits = score(e, terms)
        if s > 0 and len(hits) == len(terms):
            results.append((s, e))
    results.sort(key=lambda x: -x[0])
    results = results[: args.limit]

    if args.json:
        print(json.dumps([dict(e, _score=round(s, 1)) for s, e in results],
                         indent=1))
        return 0
    if not results:
        print(f"nothing found for {' '.join(args.query)!r} — try broader "
              "terms, or the entry doesn't exist yet (catalog is scanner-"
              "generated; missing surfaces = scanner gap, card it)")
        return 1
    for s, e in results:
        print(f"[{e['kind']}] {e['name']}  ({e['location']})")
        print(f"  {e.get('summary', '')[:150]}")
        print(f"  → {e.get('howto', '')[:150]}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
