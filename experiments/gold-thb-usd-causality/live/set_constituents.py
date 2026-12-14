#!/usr/bin/env python3
"""Point-in-time SET index membership loader (OPS-2289).

Reads data/set_constituents_pit.csv — built by
live/build_set_constituents_pit.py from the official SET semi-annual
index-review documents (live/fetch_set_index_reviews.py +
live/parse_set_index_reviews.py).

CSV schema:
    index,symbol,valid_from,valid_to,source_file,published

Usage:
    from set_constituents import members_on, intervals
    members_on("SET50", "2015-05-15")   # -> ['AOT', 'BANPU', ...]

CLI:
    python3 live/set_constituents.py members SET50 2015-05-15
    python3 live/set_constituents.py verify
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIT_CSV = ROOT / "data" / "set_constituents_pit.csv"

_cache = {}


def load_pit(path=None):
    """Return list of membership interval dicts (cached)."""
    p = Path(path) if path else PIT_CSV
    key = str(p)
    if key not in _cache:
        with p.open() as f:
            _cache[key] = list(csv.DictReader(f))
    return _cache[key]


def members_on(index, datestr, path=None):
    """Symbols in `index` on ISO date `datestr`, sorted."""
    return sorted(r["symbol"] for r in load_pit(path)
                  if r["index"] == index
                  and r["valid_from"] <= datestr <= r["valid_to"])


def intervals(index, path=None):
    """Distinct (valid_from, valid_to, source_file) boundaries for an
    index, sorted — useful for iterating review periods."""
    seen = sorted({(r["valid_from"], r["valid_to"], r["source_file"])
                   for r in load_pit(path) if r["index"] == index})
    return seen


def member_span(index, symbol, path=None):
    """All membership intervals for one symbol in one index."""
    return sorted((r["valid_from"], r["valid_to"], r["source_file"])
                  for r in load_pit(path)
                  if r["index"] == index and r["symbol"] == symbol)


def _verify():
    """Spot-check known corporate events against the PIT table."""
    ok = True

    def chk(cond, label):
        nonlocal ok
        print(("PASS" if cond else "FAIL"), label)
        ok = ok and cond

    # ATC+RRC merged into PTTAR effective ~2008-01-02 (delisted
    # 2007-12-28): H1-2008 roster must have PTTAR, not ATC/RRC
    m = members_on("SET50", "2008-06-29")
    chk(len(m) == 50 and "PTTAR" in m and "ATC" not in m
        and "RRC" not in m, "H1-2008 SET50: PTTAR in, ATC/RRC out")

    # HEMRAJ free-float removal, update published 2015-04-29:
    # SET50 loses HEMRAJ, gains THCOM from that date
    chk("HEMRAJ" in members_on("SET50", "2015-04-15")
        and "HEMRAJ" not in members_on("SET50", "2015-05-15"),
        "H1-2015 SET50: HEMRAJ out after 2015-04-29")
    chk("THCOM" not in members_on("SET50", "2015-04-15")
        and "THCOM" in members_on("SET50", "2015-05-15"),
        "H1-2015 SET50: THCOM in after 2015-04-29")

    # GLOW free-float removal, revised review published 2019-05-28:
    # SET50 drops to 49 members (SET published no SET50 replacement)
    chk("GLOW" in members_on("SET50", "2019-05-27")
        and len(members_on("SET50", "2019-05-29")) == 49,
        "H1-2019 SET50: GLOW out, n=49 after 2019-05-28")

    # H1-2025 revise doc year typo corrected: boundary 2025-04-02
    iv = intervals("SET50")
    chk(any(v[0] == "2025-04-02" for v in iv),
        "H1-2025 revise boundary at 2025-04-02")

    # coverage
    all_from = min(r["valid_from"] for r in load_pit())
    all_to = max(r["valid_to"] for r in load_pit())
    chk(all_from == "2005-01-01" and all_to >= "2026-12-31",
        f"coverage {all_from}..{all_to}")
    return ok


def main():
    args = sys.argv[1:]
    if len(args) >= 3 and args[0] == "members":
        print("\n".join(members_on(args[1], args[2])))
    elif args and args[0] == "verify":
        sys.exit(0 if _verify() else 1)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
