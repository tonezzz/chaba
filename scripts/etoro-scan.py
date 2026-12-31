#!/usr/bin/env python3
"""etoro-scan.py — score the eToro catalog through existing pipelines.

Card etoro-universe-instrument-catalog-evalua-7b8e56 (Tony directive
2026-12-14). ADVISORY ONLY — produces a watchlist report; nothing here
trades or touches broker APIs.

Coverage map (see data/etoro/instruments.csv):
  vi-us-edgar  -> SEC EDGAR fundamentals + Yahoo bars via
                  scripts/trading/vi/vi-us-score.py score_one() (unmodified
                  vi-score.py gate: score>=60 AND px <= 0.77*IV).
                  Scan set = eToro US-facing candidates INTERSECT
                  S&P500+Nasdaq-100 constituents (the liquid core).
  crypto-bars  -> daily bars from Binance via
                  experiments/gold-thb-usd-causality/live/
                  fetch_crypto_bars.py into the lab data dir; simple
                  trend/vol stats only — no VI score pipeline exists
                  for crypto yet.
  lab-bars     -> commodities/indices already in the lab data dir
                  (xau_usd, usd_eur, usd_thb, global-index files when
                  present on the job host).
  uncovered    -> non-US stocks, FX, derivatives — listed, not scored.

Honesty notes baked into the report:
  - eToro charges spread-not-commission: ~0.5-1% on stocks, wider on
    crypto/indices. A VI margin-of-safety edge must exceed that drag;
    instruments whose typical hold is short-horizon are flagged.
  - Catalog coverage is partial by design: only index-union US names
    are EDGAR-scored; non-US eToro listings (8k+) are 'uncovered'.

Usage:
    etoro-scan.py                 # full scan -> docs/reports/
    etoro-scan.py --limit 50      # smoke test
    etoro-scan.py --skip-edgar    # crypto/lab stats only
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "etoro" / "instruments.csv"
LAB_DATA = (ROOT / "experiments" / "gold-thb-usd-causality" / "data")
REPORTS = ROOT / "docs" / "reports"
WORK = ROOT / "data" / "etoro"

# eToro typical all-in spread drag (round-trip cost estimate, %).
# Stock CFDs ~0.5-1%; crypto wider; indices/commodities vary.
SPREAD_EST = {
    "stock_or_etf": 0.75,   # midpoint of the ~0.5-1% band
    "crypto": 1.50,         # wider, plus overnight/weekend gaps
    "commodity": 0.10,
    "index": 0.08,
    "fx": 0.02,
    "stock": 0.75,          # non-US — unverified, assume similar
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_rows() -> list[dict]:
    with CSV_PATH.open() as f:
        return list(csv.DictReader(f))


def us_scan_symbols(rows: list[dict]) -> list[str]:
    """eToro US equity candidates ∩ S&P500+NDX100, deduped."""
    viu = _load("vi_us_universe", ROOT / "scripts" / "trading" / "vi" / "vi-us-universe.py")
    cons = viu.fetch_constituents()
    uni = set(viu.union_universe(cons))
    etoro = {r["yahoo_symbol"] for r in rows
             if r["pipeline"] == "vi-us-edgar" and r["yahoo_symbol"]}
    return sorted(uni & etoro)


def score_edgar(symbols: list[str], limit: int,
                out_jsonl: Path) -> list[dict]:
    """Stream score_one() results to JSONL; returns parsed records."""
    vis = _load("vi_us_score", ROOT / "scripts" / "trading" / "vi" / "vi-us-score.py")
    ed, vi, cb = vis.load_modules()
    y = vi.Yahoo()

    class A:  # minimal args namespace score_one expects
        refresh = False
        asof = None
        no_yahoo = False
        scorer = "v1"
        include_reits = False
    args = A()

    slug_map: dict[str, list[str]] = {}
    for r in load_rows():
        if r["yahoo_symbol"]:
            slug_map.setdefault(r["yahoo_symbol"], []).append(
                r["etoro_slug"])

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out_jsonl.exists():  # resume: skip already-scored symbols
        for ln in out_jsonl.read_text().splitlines():
            try:
                done.add(json.loads(ln)["symbol"])
            except Exception:
                pass
    results = []
    todo = [s for s in symbols if s not in done]
    if limit:
        todo = todo[:limit]
    print(f"etoro-scan: {len(todo)} to score "
          f"({len(done)} cached)", flush=True)
    with out_jsonl.open("a") as fout:
        for i, sym in enumerate(todo):
            rec = vis.score_one(sym, ed, vi, cb, y, args)
            rec["etoro_slugs"] = sorted(slug_map.get(sym, []))
            fout.write(json.dumps(rec, default=str) + "\n")
            fout.flush()
            results.append(rec)
            tag = "GATE" if rec.get("gate") else \
                ("EXCL" if rec.get("excluded") else "ERR ")
            print(f"[{i+1}/{len(todo)}] {tag} {sym:6s} "
                  f"score={rec.get('score','—')} "
                  f"err={str(rec.get('error',''))[:60]}", flush=True)
            time.sleep(0.1)
    # merge cached + new for the report
    allrecs = []
    for ln in out_jsonl.read_text().splitlines():
        try:
            allrecs.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    return allrecs


def crypto_stats(base: str) -> dict | None:
    """Simple stats from lab crypto_<base>_usdt.csv."""
    path = LAB_DATA / f"{base.lower()}_usdt.csv"
    if not path.exists():
        return None
    closes = []
    with path.open() as f:
        for r in csv.DictReader(f):
            try:
                closes.append((r["date"], float(r["close"])))
            except (KeyError, ValueError):
                continue
    if len(closes) < 60:
        return {"base": base, "n_bars": len(closes),
                "note": "insufficient history"}
    px = closes[-1][1]
    sma50 = statistics.mean(c for _, c in closes[-50:])
    sma200 = (statistics.mean(c for _, c in closes[-200:])
              if len(closes) >= 200 else None)
    rets = [closes[i][1] / closes[i - 1][1] - 1
            for i in range(1, len(closes))]
    vol90 = (statistics.pstdev(rets[-90:]) * (252 ** 0.5)
             if len(rets) >= 90 else None)
    first = closes[0][1]
    return {"base": base, "price": px, "last_date": closes[-1][0],
            "n_bars": len(closes),
            "above_sma50": px > sma50,
            "above_sma200": (px > sma200) if sma200 else None,
            "ann_vol_90d": round(vol90, 3) if vol90 else None,
            "ret_window": round(px / first - 1, 3)}


def lab_stats() -> list[dict]:
    """Stats for commodity/index/FX series already in the lab dir."""
    out = []
    for path in sorted(LAB_DATA.glob("*.csv")):
        name = path.stem
        if name.endswith("_usdt") or name in {
                "predictions", "set_constituents_pit", "trended_grid",
                "trended_knn_grid"}:
            continue
        closes = []
        try:
            with path.open() as f:
                for r in csv.DictReader(f):
                    c = r.get("close") or r.get(r.get("Close", ""))
                    d = r.get("date") or r.get("Date", "")
                    if c and d:
                        closes.append((d, float(c)))
        except Exception:
            continue
        if len(closes) < 30:
            continue
        px = closes[-1][1]
        sma50 = statistics.mean(c for _, c in closes[-50:])
        out.append({"series": name, "price": px,
                    "last_date": closes[-1][0], "n_bars": len(closes),
                    "above_sma50": px > sma50})
    return out


def build_report(payload: dict, md_path: Path, json_path: Path) -> None:
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, indent=1, default=str))

    ed = payload["edgar"]
    gated = [r for r in ed["results"] if r.get("gate")]
    # IV sanity: a gate-pass with p_iv < 0.25 means the scorer produced
    # a near-zero P/IV (dual-class share-count or tag artifacts — seen
    # upstream on FOX/BKNG/ERIE). Flag, don't silently trust.
    iv_outliers = [r["symbol"] for r in gated
                   if r.get("p_iv") is not None and r["p_iv"] < 0.25]
    scored = [r for r in ed["results"] if "score" in r]
    lines = [
        f"# eToro universe scan — {payload['generated_at'][:10]}",
        "",
        "Card `etoro-universe-instrument-catalog-evalua-7b8e56` — "
        "Tony directive 2026-12-14: catalog eToro-tradeable instruments "
        "and scan them through existing pipelines so a watchlist is "
        "ready when account access returns. **Advisory only — no "
        "trading integration, no auto-execution.**",
        "",
        "## Catalog",
        "",
        f"- Source: eToro `en-markets-sitemap.xml` — {payload['catalog']['n_slugs']} "
        "instrument slugs (public, unauthenticated). eToro's internal "
        "market-data API is auth-walled; the sitemap is the only "
        "full enumeration found.",
        f"- Full catalog: `{payload['catalog']['csv']}` "
        f"({payload['catalog']['n_rows']} rows).",
        "- Asset classes: "
        + ", ".join(f"{k}={v}" for k, v in
                    sorted(payload["catalog"]["by_asset_class"].items())),
        "",
        "### Coverage (honest)",
        "",
        "| pipeline | instruments | status |",
        "|---|---|---|",
        f"| vi-us-edgar | {payload['catalog']['by_pipeline'].get('vi-us-edgar',0)} "
        "US-facing candidates | EDGAR-scored where in S&P500/NDX100 "
        f"({ed['n_scored']} scored this run) |",
        f"| crypto-bars | {payload['catalog']['by_pipeline'].get('crypto-bars',0)} "
        "| Binance daily bars + trend/vol stats; NO VI score pipeline "
        "for crypto yet |",
        f"| lab-bars | {payload['catalog']['by_pipeline'].get('lab-bars',0)} "
        "| commodity/index series already in lab data dir |",
        f"| uncovered | {payload['catalog']['by_pipeline'].get('uncovered',0)} "
        "| non-US stocks (8k+), FX, futures/derivatives — no "
        "fundamentals source in v1 |",
        "",
        "## eToro cost reality check",
        "",
        "eToro charges **spread-not-commission**: typical all-in round-"
        "trip drag ~0.5-1% on US stock CFDs, wider on crypto "
        "(~1.5%+) and overnight/weekend financing on leveraged "
        "positions. **The VI margin-of-safety edge must exceed this "
        "drag** — the gate's MOS (px ≤ 0.77×IV ≈ 23% discount) clears "
        "it comfortably for long holds, but any name held <~6-12 "
        "months needs the edge to be much larger than the spread. "
        "Crypto and index CFDs are the worst spread offenders "
        "relative to expected VI returns — treat as watch-only.",
        "",
        "## US equities — EDGAR/VI-US gate results",
        "",
        f"Scored **{ed['n_scored']}** eToro-listed US names "
        f"(S&P500+NDX100 ∩ eToro catalog, deduped) through the "
        "unmodified `vi-score.py` gate (score≥60 AND px ≤ 0.77×IV). "
        f"**{len(gated)} pass.**",
        "",
        "### Gate-passers (the shortlist)",
        "",
        "| Sym | Sector | Score | Px | IV | P/IV | Spread est | eToro slug |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for g in sorted(gated, key=lambda x: -x["score"]):
        slug = (g.get("etoro_slugs") or ["—"])[0]
        lines.append(
            f"| {g['symbol']} | {g.get('sector','?')} | {g['score']:.0f} | "
            f"{g.get('price')} | {round(g['iv'],2) if g.get('iv') else '—'} | "
            f"{round(g['p_iv'],2) if g.get('p_iv') else '—'} | "
            f"{SPREAD_EST['stock_or_etf']}% | {slug} |")
    if iv_outliers:
        lines += [
            "",
            f"**IV-sanity flag:** {', '.join(iv_outliers)} pass the gate "
            "but show P/IV < 0.25 — the unmodified scorer produced a "
            "near-zero P/IV (dual-class share-count/tag artifacts, same "
            "behavior as upstream vi-us-scores). Treat these as "
            "*score-pass, valuation-unverified* — do not size a "
            "position off the IV until the share-count path is "
            "checked.",
        ]
    lines += [
        "",
        "### Top 20 by score (non-gated)",
        "",
        "| Sym | Sector | Score | Gate | Px | IV | P/IV |",
        "|---|---|---|---|---|---|---|",
    ]
    for g in sorted(scored, key=lambda x: -x["score"])[:20]:
        if g.get("gate"):
            continue
        lines.append(
            f"| {g['symbol']} | {g.get('sector','?')} | "
            f"{g['score']:.0f} | — | {g.get('price')} | "
            f"{round(g['iv'],2) if g.get('iv') else '—'} | "
            f"{round(g['p_iv'],2) if g.get('p_iv') else '—'} |")
    errs = [r for r in ed["results"] if r.get("error")]
    if errs:
        lines += ["", "### Errors / excluded", "",
                  f"{len(errs)} names failed or were excluded "
                  "(mostly ETFs/SPACs with no EDGAR filer, REITs, "
                  "CIK-guard misses):",
                  "", ", ".join(sorted(r["symbol"] for r in errs)[:60])]
    lines += [
        "",
        "## Crypto — bars + stats (no VI score yet)",
        "",
        "Bars: Binance USDT daily via `fetch_crypto_bars.py` into the "
        "lab data dir (`data/*_usdt.csv`). Stats only — there is no "
        "crypto scoring pipeline; these are momentum/vol context for "
        "when a crypto VI variant exists.",
        "",
        "| Base | Price | vs SMA50 | vs SMA200 | Ann vol (90d) | Bars |",
        "|---|---|---|---|---|---|",
    ]
    for c in payload["crypto"]:
        if "price" not in c:
            lines.append(f"| {c['base']} | — | — | — | — | "
                         f"{c.get('n_bars', 0)} |")
            continue
        lines.append(
            f"| {c['base']} | {c['price']} | "
            f"{'above' if c.get('above_sma50') else 'below'} | "
            f"{'above' if c.get('above_sma200') else ('below' if c.get('above_sma200') is False else '—')} | "
            f"{c.get('ann_vol_90d') or '—'} | {c.get('n_bars',0)} |")
    lines += [
        "",
        "## Commodities / indices / FX — lab bars",
        "",
        "| Series | Price | Last date | Bars | vs SMA50 |",
        "|---|---|---|---|---|",
    ]
    for s in payload["lab"]:
        lines.append(
            f"| {s['series']} | {s['price']} | {s['last_date']} | "
            f"{s['n_bars']} | {'above' if s['above_sma50'] else 'below'} |")
    lines += [
        "",
        "## Watchlist shortlist",
        "",
        f"If the eToro account returns: **{len(gated)} US equities pass "
        "the VI gate** (table above). Crypto has bars but no score — "
        "treat the above/below-SMA200 names as the only ones with any "
        "signal, and remember eToro's ~1.5%+ crypto spread makes "
        "short-horizon crypto trades structurally unprofitable unless "
        "the edge is very large. Non-US listings are cataloged but "
        "uncovered — no fundamentals pipeline exists for them in v1.",
        "",
        "Refresh: weekly job `etoro-universe-scan` (ssot.jobs.yml) "
        "rebuilds the catalog from the sitemap, refreshes crypto/lab "
        "bars, and re-scores the index-union set.",
    ]
    md_path.write_text("\n".join(lines) + "\n")


def ensure_catalog() -> None:
    """Build instruments.csv + summary if missing (fresh checkout)."""
    if CSV_PATH.exists() and (WORK / "catalog-summary.json").exists():
        return
    cat = _load("etoro_catalog", ROOT / "scripts" / "etoro-catalog.py")
    xml = cat.fetch_sitemap()
    slugs = cat.slugs_from_sitemap(xml)
    rows = [cat.classify(s) for s in slugs]
    fields = ["etoro_slug", "base_symbol", "suffix", "asset_class",
              "region", "yahoo_symbol", "pipeline", "notes"]
    WORK.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    by_class: dict[str, int] = {}
    by_pipe: dict[str, int] = {}
    for r in rows:
        by_class[r["asset_class"] or "unclassified"] = \
            by_class.get(r["asset_class"] or "unclassified", 0) + 1
        by_pipe[r["pipeline"] or "none"] = \
            by_pipe.get(r["pipeline"] or "none", 0) + 1
    (WORK / "catalog-summary.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "eToro en-markets-sitemap.xml (public)",
        "n_slugs": len(slugs), "n_rows": len(rows),
        "by_asset_class": by_class, "by_pipeline": by_pipe,
        "csv": str(CSV_PATH.relative_to(ROOT))}, indent=1))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-edgar", action="store_true")
    ap.add_argument("--symbols", nargs="*", default=None,
                    help="override EDGAR scan set")
    args = ap.parse_args()

    ensure_catalog()
    rows = load_rows()
    today = datetime.now().strftime("%Y-%m-%d")
    cat_summary = json.loads(
        (WORK / "catalog-summary.json").read_text())

    # crypto stats for catalog crypto bases (deduped)
    crypto_bases = sorted({r["base_symbol"] for r in rows
                           if r["asset_class"] == "crypto"})
    crypto = [crypto_stats(b) for b in crypto_bases]
    crypto = [c for c in crypto if c]

    lab = lab_stats()

    edgar = {"results": [], "n_scored": 0}
    if not args.skip_edgar:
        symbols = args.symbols or us_scan_symbols(rows)
        jsonl = WORK / f"edgar-scores-{today}.jsonl"
        results = score_edgar(symbols, args.limit, jsonl)
        edgar = {
            "results": results,
            "n_scored": sum(1 for r in results if "score" in r),
            "n_gated": sum(1 for r in results if r.get("gate")),
        }

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "card": "etoro-universe-instrument-catalog-evalua-7b8e56",
        "advisory_only": True,
        "catalog": {"csv": cat_summary["csv"],
                    "n_slugs": cat_summary["n_slugs"],
                    "n_rows": cat_summary["n_rows"],
                    "by_asset_class": cat_summary["by_asset_class"],
                    "by_pipeline": cat_summary["by_pipeline"]},
        "edgar": edgar,
        "crypto": crypto,
        "lab": lab,
        "spread_est_pct": SPREAD_EST,
    }
    jp = REPORTS / f"etoro-scan-{today}.json"
    mp = REPORTS / f"etoro-scan-{today}.md"
    build_report(payload, mp, jp)
    # metrics/latest copy for ssot.jobs emit_metrics_from (gitignored)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "scan-latest.json").write_text(
        json.dumps({"edgar_scored": edgar.get("n_scored", 0),
                    "edgar_gated": edgar.get("n_gated", 0),
                    "crypto": len(crypto), "lab": len(lab),
                    "generated_at": payload["generated_at"]}, indent=1))
    print(f"\nwrote {mp}\nwrote {jp}")
    print(f"edgar scored={edgar.get('n_scored')} "
          f"gated={edgar.get('n_gated')} crypto={len(crypto)} "
          f"lab={len(lab)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
