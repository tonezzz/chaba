#!/usr/bin/env python3
"""vi-score-incremental.py — coverage-gap closer for the VI scorecard.

Card: vi-scorecard-coverage-new-listings (2026-12-19). Two root causes
found while chasing the empty OR.BK/APT.BK assessments:

  1. thai_universe()'s ticker regex was [A-Z]{3,6} — every 2-letter SET
     common stock (OR, BH, TU, CK, BA, EA, LH, AP...) was silently
     excluded from the score/flags/paper universe. Fixed to {2,6};
     digit-leading tickers (2S, COM7, SET50/100 index rows) stay out.
  2. Committed docs/reports/*vi-score*.json scorecards only exist
     because someone ran vi-score.py by hand — nothing refreshed
     coverage between manual runs, so post-run listings (and the
     regex-blind names above) had no machine baseline for verdicts.

What this does (weekly job vi-score-incremental-weekly, tony_dell):
  * universe   = vi-score.thai_universe(80) — the CURRENT siamchart
                 turnover ranking (picks up new listings automatically)
  * covered    = union of `symbol` across committed
                 docs/reports/*vi-score*.json results
  * missing    = universe - covered -> scored with the UNMODIFIED
                 vi-score.py pipeline (v1 scorer) ->
                 docs/reports/vi-score-incremental-<date>.{json,md}
                 (vi-assess.py's *vi-score*.json glob picks it up)
  * flags leg  = same missing names run through vi-flags.py's
                 score_name() and MERGED into a fresh
                 docs/reports/vi-flags-<date>.{json,md} — vi-assess
                 reads only the newest vi-flags-2*.json, so the merge
                 re-emits the full names map, not a delta file.

ADDITORY REPORT ONLY — does not touch vi-score.py selection,
vi-paper.py gate, or any live rule. Names Yahoo cannot price
(e.g. THCOM.BK — documented gap since phase-0) land in `skipped`,
never fatal. Caches are the same gitignored data/ dirs the other
vi-* scripts use; reruns are cheap.

Usage:
    vi-score-incremental.py --check              # print the diff, no writes
    vi-score-incremental.py                      # score missing + write
    vi-score-incremental.py --symbols OR.BK,TU.BK --force
    vi-score-incremental.py --no-flags           # scorecard leg only
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "reports"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _vscore():
    return _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")


def _vflags():
    return _load("vi_flags", ROOT / "scripts" / "trading" / "vi" / "vi-flags.py")


# ------------------------------------------------------------- coverage --

def covered_symbols() -> set[str]:
    """Union of every symbol with a row in committed *vi-score*.json."""
    out: set[str] = set()
    for p in REPORT_DIR.glob("*vi-score*.json"):
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for r in d.get("results") or []:
            s = r.get("symbol")
            if s:
                out.add(s)
    return out


def missing_names(vs, top_n: int, symbols: list[str] | None,
                  force: bool, max_age: int = 75
                  ) -> tuple[list[str], list[str], list[str]]:
    """(to_score, universe_th, stale_covered). --symbols overrides the
    diff. to_score = uncovered names PLUS covered names whose
    fundamentals cache is older than max_age days — without the stale
    leg the scorecard silently froze at first-fetch dates (the
    forever-cache defect fixed in vi-score.py --fund-max-age, OPS-3154).
    """
    universe = vs.thai_universe(top_n, refresh=False)
    if symbols is not None:
        return list(symbols), universe, []
    if force:
        return list(universe), universe, []
    covered = covered_symbols()
    missing = [s for s in universe if s not in covered]
    stale = [s for s in universe
             if s in covered and vs.fundamentals_stale(s, max_age)]
    return missing + stale, universe, stale


# ---------------------------------------------------------- score leg -----

def _profile(vs, y, sym: str) -> dict:
    """assetProfile+summaryProfile for sector/industry/name — the
    run-2 scorecard rows carry these; QS_MODULES doesn't include them.
    Modules are fetched one at a time: the comma-joined request is
    flaky on query2 (verified 2026-12-19 — single modules pass)."""
    import urllib.parse
    out: dict = {}
    for mod in ("assetProfile", "summaryProfile", "price"):
        url = (f"https://query2.finance.yahoo.com/v10/finance/"
               f"quoteSummary/" + urllib.parse.quote(sym, safe="")
               + f"?modules={mod}&crumb="
               + urllib.parse.quote(y.crumb or ""))
        try:
            d = y._get(url)
            res = ((d.get("quoteSummary") or {}).get("result")
                   or [None])[0] or {}
            out.update(res.get(mod) or {})
        except Exception:  # noqa: BLE001 — profile is best-effort
            continue
    return out


def score_missing(vs, symbols: list[str], refresh: bool,
                  max_age: int = 75) -> tuple[list[dict], list[dict]]:
    """vi-score.py's per-name pipeline, TH region. Returns (rows, skipped)."""
    y = vs.Yahoo(refresh=refresh)
    rows: list[dict] = []
    skipped: list[dict] = []
    for i, sym in enumerate(symbols):
        try:
            rec = vs.fetch_fundamentals(y, sym, refresh, max_age)
        except Exception as e:  # noqa: BLE001
            print(f"[{i+1}/{len(symbols)}] {sym}: FUND FAIL {e}",
                  file=sys.stderr)
            skipped.append({"symbol": sym, "reason": f"fundamentals: {e}"})
            continue
        m = vs.compute_metrics(rec)
        if not m.get("price"):
            print(f"[{i+1}/{len(symbols)}] {sym}: no price, skip",
                  file=sys.stderr)
            skipped.append({"symbol": sym,
                            "reason": "no Yahoo price (quoteSummary "
                                      "empty — known gap class, e.g. "
                                      "THCOM.BK)"})
            continue
        total, comps = vs.score(m, "TH")
        iv, iv_fcf, iv_earn = vs.intrinsic_value(m, "TH")
        px = m["price"]
        m.update({
            "region": "TH", "score": round(total, 1),
            "components": {k: round(v, 3) for k, v in comps.items()},
            "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "intrinsic_value": iv,
            "mos_ratio_actual": (px / iv) if iv else None,
            "mos_flag": bool(iv and px <= vs.MOS_RATIO * iv),
            "gate": bool(total >= vs.GATE_SCORE and iv
                         and px <= vs.MOS_RATIO * iv),
            "insider_pct": m.get("held_insiders"),
        })
        prof = _profile(vs, y, sym)
        if prof.get("sector"):
            m["sector"] = prof["sector"]
        if prof.get("industry"):
            m["industry"] = prof["industry"]
        if prof.get("longName"):
            m["name"] = prof["longName"]
        missing = [k for k in ("roe", "fcf_yield", "net_debt_ebitda",
                               "interest_coverage") if m.get(k) is None]
        if missing:
            m["data_gaps"] = missing
        rows.append(m)
        gate = "GATE" if m["gate"] else "    "
        print(f"[{i+1}/{len(symbols)}] {gate} {sym:10s} "
              f"score={total:5.1f} px={px}", flush=True)
        time.sleep(vs.REQUEST_SLEEP)
    return rows, skipped


def write_scorecard(vs, rows: list[dict], skipped: list[dict],
                    universe: list[str], delta: list[str], today: str,
                    delta_note: str) -> tuple[Path, Path]:
    scored = sorted(rows, key=lambda r: -r["score"])
    gated = [r for r in rows if r["gate"]]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "kind": "incremental",
        "scorer": "v1",
        "delta_note": delta_note,
        "delta_symbols": delta,
        "universe": {"th": universe, "us": []},
        "gate": {"min_score": vs.GATE_SCORE, "mos_ratio": vs.MOS_RATIO,
                 "req_yield": vs.REQ_YIELD},
        "n_scored": len(rows),
        "n_gated": len(gated),
        "n_skipped": len(skipped),
        "skipped": skipped,
        "results": rows,
        "ranked": [r["symbol"] for r in scored],
    }
    stem = f"vi-score-incremental-{today}"
    json_out = REPORT_DIR / f"{stem}.json"
    md_out = REPORT_DIR / f"{stem}.md"
    json_out.write_text(json.dumps(payload, indent=1, default=str))
    vs.write_markdown(md_out, payload, gated)
    return json_out, md_out


# ------------------------------------------------------------ flags leg ---

def _newest_flags() -> Path | None:
    import re
    paths = sorted(REPORT_DIR.glob("vi-flags-2*.json"))
    if not paths:
        return None

    def key(p: Path):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        return (m.group(1) if m else "", p.stat().st_mtime)
    return max(paths, key=key)


def flags_merge(vf, symbols: list[str], scored_syms: set[str],
                refresh: bool, max_age: int, today: str,
                workers: int) -> tuple[Path | None, Path | None, int]:
    """Score `symbols` with vi-flags.score_name and merge into the
    newest committed vi-flags report (re-emitted under today's date so
    vi-assess's newest-only glob keeps full coverage)."""
    base_path = _newest_flags()
    base = json.loads(base_path.read_text()) if base_path else None
    old_names = dict((base or {}).get("names") or {})

    # only names that actually got fundamentals are flag-scorable
    todo = [s for s in symbols if s in scored_syms]
    if not todo:
        return None, None, 0

    vf.WORKERS = workers
    args = SimpleNamespace(refresh=refresh, max_age=max_age)
    recs = vf.fetch_all(todo, args)
    print(f"flags: fetched {len(recs)}/{len(todo)}", flush=True)

    needs_div = sorted(s for s in todo
                       if s in recs and vf._needs_div_estimate(recs[s]))
    bars_map = vf._bars_ctx(sorted(set(needs_div))) if needs_div else {}
    names = {}
    for sym in todo:
        if sym not in recs:
            continue
        ctx = {}
        if sym in needs_div and bars_map.get(sym):
            est = vf.dividends_ttm_paid(recs[sym],
                                        bars_map[sym].get("divs"))
            if est:
                ctx["div_ttm_paid"] = est
        names[sym] = vf.score_name(recs[sym], ctx)

    merged = dict(old_names)
    merged.update(names)
    # n_universe = attempted count; only names not already in the base
    # report count as new attempts — keeps same-day reruns idempotent.
    new_attempts = [s for s in todo if s not in old_names]
    payload = dict(base) if base else {
        "generated_at": None, "date": today,
        "card": "vi-forensic-flags-auto-red-flag-scorecar-07ea70",
        "layer": "1.5 forensic flags (machine half — additive only)",
        "flag_counts": {}, "flag_defs": {}, "data_notes": [],
        "names": {}, "ledger_overlay": {"holdings": {}},
    }
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    payload["date"] = today
    payload["n_universe"] = (int(payload.get("n_universe") or 0)
                             + len(new_attempts))
    payload["n_scored"] = len(merged)
    payload["n_flagged"] = sum(1 for n in merged.values()
                               if n.get("flag_count", 0) > 0)
    payload["flag_counts"] = {
        k: sum(1 for n in merged.values()
               if (n.get("flags") or {}).get(k, {}).get("flag"))
        for k in vf.FLAG_FNS}
    notes = payload.setdefault("data_notes", [])
    note = (f"incremental merge {today} (vi-score-incremental): "
            f"+{len(names)} names ({', '.join(sorted(names))})")
    if note not in notes:
        notes.append(note)
    payload["names"] = merged

    json_out = REPORT_DIR / f"vi-flags-{today}.json"
    md_out = REPORT_DIR / f"vi-flags-{today}.md"
    vf.write_report(md_out, json_out, payload)
    return json_out, md_out, len(names)


# ------------------------------------------------------------------ main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--symbols", default="",
                    help="comma-separated explicit symbols (skip diff)")
    ap.add_argument("--force", action="store_true",
                    help="score the whole universe, ignore coverage")
    ap.add_argument("--check", action="store_true",
                    help="print the coverage diff only — no network "
                         "beyond the siamchart zip, no writes")
    ap.add_argument("--no-flags", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--max-age", type=int, default=75)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    vs = _vscore()
    today = datetime.now().strftime("%Y-%m-%d")

    explicit = ([s.strip() for s in args.symbols.split(",") if s.strip()]
                if args.symbols else None)
    todo, universe, stale = missing_names(vs, args.thai, explicit,
                                          args.force, args.max_age)
    covered = covered_symbols()
    print(f"universe(top-{args.thai} TH)={len(universe)} "
          f"covered={len(covered)} to_score={len(todo)} "
          f"(uncovered={len(todo) - len(stale)} stale={len(stale)})")
    for s in todo:
        tag = "stale" if s in stale else "new"
        print(f"  {tag}: {s}")
    if args.check:
        return 0
    if not todo:
        print("coverage complete and all caches fresh — nothing to score")
        return 0

    rows, skipped = score_missing(vs, todo, args.refresh, args.max_age)
    scored_syms = {r["symbol"] for r in rows}
    delta_note = (f"to-score as of {today}: uncovered + fundamentals-stale "
                  f"(>{args.max_age}d) names: {', '.join(todo)}")
    j, m = write_scorecard(vs, rows, skipped, universe, todo, today,
                           delta_note)
    print(f"wrote {j}\nwrote {m}")
    print(f"scored={len(rows)} gated={sum(1 for r in rows if r['gate'])} "
          f"skipped={len(skipped)}")
    if todo and not rows:
        print("WARNING: 0 names scored — every attempt skipped; the "
              "report is coverage-empty, investigate before trusting "
              "downstream consumers", file=sys.stderr)

    if not args.no_flags:
        vf = _vflags()
        fj, fm, nflags = flags_merge(vf, todo, scored_syms,
                                     args.refresh, args.max_age, today,
                                     args.workers)
        if fj:
            print(f"wrote {fj}\nwrote {fm} (+{nflags} names merged)")

    if skipped:
        print("skipped (no machine data — needs a non-Yahoo source):")
        for s in skipped:
            print(f"  {s['symbol']}: {s['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
