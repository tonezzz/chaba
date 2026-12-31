#!/usr/bin/env python3
"""vi-th-sector-book.py — sector-filtered variant of the VI-TH PIT book.

Card vi-th-book-sector-autopsy-does-sector-fi-0df13a (OPS-3315).
Re-runs the PIT leg of scripts/trading/vi/vi-th-pit-book.py on the SAME score
dates and window as the canonical TR artifact
docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json, with the
per-date candidate universe filtered by sector:

  live       — unfiltered PIT candidates (reproduces pit:v1abs / pit:rank)
  ex-cc-re   — drop Consumer Cyclical + Real Estate (card-named pair)
  ex-bottom3 — drop bottom-3 sectors by vi-sector-decay-2026-12-13
               Spearman rho: Utilities (-0.175), Consumer Cyclical
               (-0.169), Real Estate (-0.153)

Book rule, costs, TR price frame and scorer semantics are identical
to vi-th-pit-book.py (imported as a module — do not fork them here).
The rank scorer is re-ranked cross-sectionally within each variant's
filtered candidate set (the correct semantics: percentile ranks are
universe-relative).

Sector labels resolve Yahoo-taxonomy-first — the taxonomy the decay
rho's were computed in — via (1) vi-sector-decay's scorecard+supplement
map, (2) live Yahoo quoteSummary assetProfile for names it misses
(queryType no longer carries sector; assetProfile does), then (3) the
SET-native data/set_pit_sectors.csv crosswalk for names Yahoo doesn't
cover (delisted). Residual ENERG names that Yahoo can't resolve are
split Utilities-vs-Energy by a documented name heuristic + hand map.
Names that stay unresolved are KEPT (exclusion only removes sectors we
can name) and counted in the report.

Usage:
    vi-th-sector-book.py                 # full run -> docs/reports/edge-exhaust/vi-th-pit-book-sector-<date>.{json,md}
    vi-th-sector-book.py --prepare-only  # panel+candidates+fetch list only
    vi-th-sector-book.py --no-fetch      # require caches, skip Yahoo fetch
    vi-th-sector-book.py --data-dir PATH # set_pit_stocks parent (default $DATA_DIR/gold-thb-usd-causality/data)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import statistics
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "docs" / "reports" / "edge-exhaust"
WORK_DIR = ROOT / "data" / "vi-th-sector-book"

DEFAULT_ARTIFACT = (OUT_DIR / "vi-th-pit-book-tr-2026-12-15.json")
DEFAULT_DATA_DIR = (Path(os.environ.get("DATA_DIR",
                                        "~/CascadeProjects/chaba-data"))
                    .expanduser() / "gold-thb-usd-causality" / "data")

# sectors excluded per variant (Yahoo taxonomy labels)
VARIANTS = {
    "live": set(),
    "ex-cc-re": {"Consumer Cyclical", "Real Estate"},
    "ex-bottom3": {"Consumer Cyclical", "Real Estate", "Utilities"},
}

# SET sector code -> Yahoo-taxonomy label, for names with no Yahoo
# sector (mostly delisted). Only the exclusion-relevant mappings need
# to be exact; the rest just need to land outside the excluded set.
SET_TO_YAHOO = {
    "BANK": "Financial Services", "FIN": "Financial Services",
    "INSUR": "Financial Services",
    "ICT": "Technology", "ETRON": "Technology",
    "PROP": "Real Estate", "CONMAT": "Real Estate", "CONS": "Real Estate",
    "AUTO": "Consumer Cyclical", "COMM": "Consumer Cyclical",
    "FASHION": "Consumer Cyclical", "TOURISM": "Consumer Cyclical",
    "FOOD": "Consumer Defensive", "AGRI": "Consumer Defensive",
    "HOME": "Consumer Defensive", "PERSON": "Consumer Defensive",
    "HELTH": "Healthcare",
    "MEDIA": "Communication Services",
    "TRANS": "Industrials", "PROF": "Industrials",
    "PETRO": "Basic Materials", "PKG": "Basic Materials",
    "STEEL": "Basic Materials", "IMM": "Basic Materials",
    "PAPER": "Basic Materials",
    # ENERG handled separately (Yahoo splits Energy vs Utilities;
    # SET lumps them as "Energy & Utilities" / Resources)
}

# Hand map for delisted ENERG names Yahoo can't resolve (verified
# against company names/businesses; ~8 names — the whole residual).
ENERG_HAND = {
    "BPP": "Utilities",     # Banpu Power — power producer
    "BSRC": "Utilities",    # Bangchak Sriracha — power IPP
    "GLOW": "Utilities",    # Glow Energy — power producer
    "IEC": "Utilities",     # Intl Engineering — power EPC
    "IFEC": "Utilities",    # Inter Far East Energy — gas/power infra
    "PTTAR": "Energy",      # PTT Aromatics & Refining — petrochemical
    "RRC": "Energy",        # Rayong Refinery
    "EARTH": "Energy",      # Energy Earth — gas distribution
}
ENERG_UTIL_WORDS = ("POWER", "GENERAT", "ELECTRIC", "UTILITY",
                    "EGCO", "RATCH")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ptb = _load("vi_th_pit_book", ROOT / "scripts" / "trading" / "vi" / "vi-th-pit-book.py")
vsd = _load("vi_sector_decay", ROOT / "scripts" / "trading" / "vi" / "vi-sector-decay.py")


# ------------------------------------------------------------- pit cand --

def build_pit_candidates(panel, score_dates):
    """pit leg only: SET50/SET100 members_on (live) UNION PIT top-80
    trailing turnover — identical to vi-th-pit-book.build_candidates'
    pit branch."""
    out = {}
    for sd in score_dates:
        d = pd.Timestamp(sd)
        mem = set(ptb.sconst.members_on("SET50", sd)) | \
            set(ptb.sconst.members_on("SET100", sd))
        mem_live = {s for s in mem
                    if s in panel and ptb.live_at(panel, s, d)}
        top = set(ptb.turnover_top_n(panel, d))
        out[sd] = mem_live | top
    return out


# ------------------------------------------------------------- scoring ---

def build_views_full(score_dates, cand, panel, cal, P, limit: int = 0):
    """ptb.build_views plus the raw metric_rows it discards — needed to
    re-rank the rank scorer within each sector-filtered candidate set.
    Logic is a verbatim copy of ptb.build_views."""
    pairs = set()
    for sd in score_dates:
        for sym in cand[sd]:
            pairs.add((sd, sym))
    syms_needed = sorted({s for _, s in pairs})
    if limit:
        syms_needed = syms_needed[:limit]
        pairs = {(sd, s) for sd, s in pairs if s in set(syms_needed)}

    by_sym: dict[str, list[str]] = {}
    for sd, s in pairs:
        by_sym.setdefault(s, []).append(sd)

    metric_rows = []
    view_rows = {}
    t0 = time.time()
    for i, (sym, sds) in enumerate(sorted(by_sym.items())):
        sym_bk = sym + ".BK"
        ts_raw = None
        p = ptb.vbt._ts_cache(sym_bk)
        if p.exists():
            try:
                ts_raw = json.loads(p.read_text())
            except (OSError, json.JSONDecodeError):
                ts_raw = None
        bars_rec = ptb.bars_rec_for(sym_bk, panel, sym)
        if not ts_raw:
            continue
        for sd in sds:
            m = ptb.vbt.metrics_at(ts_raw, bars_rec, sd)
            if not m or m.get("close") is None:
                continue
            tot, iv, n_data = ptb.score_v1abs(m)
            rec = {"sym": sym, "date": sd,
                   **{k: v for k, v in m.items()}}
            metric_rows.append(rec)
            view_rows.setdefault(sd, []).append({
                "sym": sym, "px": m.get("close"), "iv": iv,
                "score_v1": tot, "n_data": n_data,
                "gate_v1": bool(tot is not None and tot >= ptb.GATE_SCORE
                                and iv and m["close"] <= ptb.MOS_RATIO * iv),
            })
        if (i + 1) % 40 == 0:
            print(f"  scored {i+1}/{len(by_sym)} syms "
                  f"({time.time()-t0:.0f}s)", flush=True)

    rk = ptb.rank_scores(metric_rows)
    for sd, rows in view_rows.items():
        for r in rows:
            r["score_rank"] = rk.get((sd, r["sym"]))
            r["gate_rank"] = bool(
                r["score_rank"] is not None
                and r["score_rank"] >= ptb.GATE_SCORE
                and r["iv"] and r["px"] <= ptb.MOS_RATIO * r["iv"])
    return view_rows, metric_rows


def views_for_variant(view_rows, metric_rows, cand_v, scorer):
    """View rows restricted to the variant's candidate set. For the
    rank scorer, percentile ranks are recomputed cross-sectionally
    within the FILTERED set (rank semantics are universe-relative)."""
    out = {}
    if scorer == "v1abs":
        for sd, rows in view_rows.items():
            cset = cand_v.get(sd) or set()
            out[sd] = [dict(r) for r in rows if r["sym"] in cset]
        return out
    mrows = [r for r in metric_rows
             if r["sym"] in (cand_v.get(r["date"]) or set())]
    rk = ptb.rank_scores(mrows)
    for sd, rows in view_rows.items():
        cset = cand_v.get(sd) or set()
        kept = []
        for r in rows:
            if r["sym"] not in cset:
                continue
            r2 = dict(r)
            r2["score_rank"] = rk.get((sd, r["sym"]))
            r2["gate_rank"] = bool(
                r2["score_rank"] is not None
                and r2["score_rank"] >= ptb.GATE_SCORE
                and r2["iv"] and r2["px"] <= ptb.MOS_RATIO * r2["iv"])
            kept.append(r2)
        out[sd] = kept
    return out


# ------------------------------------------------------------- sectors ---

def _pit_sector_table():
    """sym -> (sector_code, sector_th, name, status) from the tier's
    SET-native sector file."""
    path = DEFAULT_DATA_DIR / "set_pit_sectors.csv"
    out = {}
    if not path.exists():
        return out
    import csv
    for r in csv.DictReader(open(path)):
        out[r["symbol"]] = (r["sector"], r["sector_th"],
                            r.get("name") or "", r.get("status") or "")
    return out


def _yahoo_sector(y, sym_bk: str):
    """quoteSummary assetProfile sector/industry (queryType no longer
    carries it). Returns Yahoo-taxonomy sector label or None."""
    for host in ("query1", "query2"):
        url = (f"https://{host}.finance.yahoo.com/v10/finance/"
               f"quoteSummary/" + urllib.parse.quote(sym_bk, safe="")
               + f"?modules=assetProfile&crumb={y.crumb}")
        try:
            d = y._get(url)
        except Exception:  # noqa: BLE001
            continue
        res = ((d.get("quoteSummary") or {}).get("result")
               or [None])[0]
        ap = (res or {}).get("assetProfile") or {}
        sec = ap.get("sector") or ap.get("industry")
        if sec:
            return sec
    return None


def resolve_sectors(syms: list[str], refresh: bool = False,
                    fetch: bool = True) -> dict:
    """sym -> {"sector": label|None, "src": ...}. Yahoo-taxonomy labels
    where obtainable; SET crosswalk + hand maps as fallback."""
    smap, _src = vsd.load_sector_map()          # 'SYM.BK' -> Yahoo label
    pitsec = _pit_sector_table()
    resolved: dict[str, dict] = {}
    todo_yahoo = []
    for s in syms:
        lab = smap.get(s + ".BK") or smap.get(s)
        if lab:
            resolved[s] = {"sector": lab, "src": "decay-smap"}
        else:
            todo_yahoo.append(s)

    yf_path = WORK_DIR / "sectors_yahoo.json"
    yf_cache = {}
    if yf_path.exists() and not refresh:
        try:
            yf_cache = json.loads(yf_path.read_text())
        except (OSError, json.JSONDecodeError):
            yf_cache = {}
    y = None
    if fetch and todo_yahoo:
        y = ptb.viscore.Yahoo(refresh=False)
    n_fetch = 0
    for s in todo_yahoo:
        if s in yf_cache:
            sec, src = yf_cache[s], "yahoo-cache"
        elif fetch and y is not None:
            sec = _yahoo_sector(y, s + ".BK")
            yf_cache[s] = sec
            src = "yahoo-live"
            n_fetch += 1
            time.sleep(ptb.viscore.REQUEST_SLEEP)
        else:
            sec, src = None, "yahoo-uncached"
        if sec:
            resolved[s] = {"sector": sec, "src": src}
    if fetch and todo_yahoo:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        yf_path.write_text(json.dumps(yf_cache, indent=1))
        print(f"  yahoo sectors: {n_fetch} fetched, "
              f"{len(yf_cache)} cached", flush=True)

    # SET crosswalk fallback for the rest
    for s in syms:
        if s in resolved:
            continue
        st = pitsec.get(s)
        if not st:
            resolved[s] = {"sector": None, "src": "none"}
            continue
        code, th, name, status = st
        if s in ENERG_HAND:
            resolved[s] = {"sector": ENERG_HAND[s],
                           "src": "energ-hand"}
        elif code == "ENERG":
            up = name.upper()
            sec = ("Utilities" if any(w in up for w in ENERG_UTIL_WORDS)
                   else "Energy")
            resolved[s] = {"sector": sec, "src": "energ-heur"}
        elif code == "UNKNOWN" or not code:
            resolved[s] = {"sector": None, "src": "set-unknown"}
        else:
            resolved[s] = {"sector": SET_TO_YAHOO.get(code, th or code),
                           "src": "set-crosswalk"}
    return resolved


# ------------------------------------------------------------- simulate --

def summarize(sim):
    """Same fields as vi-th-pit-book.main's summarize()."""
    if "records" not in sim:
        return sim
    p = ptb.perf(sim["records"])
    to = sim["turnovers"]
    mean_to = statistics.mean(t[1] for t in to) if to else None
    total_cost = sum(sim["costs"])
    qp = ptb.quarterly_periods(sim["records"], sim["sel_by_entry"])
    hits = [q["hit"] for q in qp]
    hit_by_year = {}
    for q in qp:
        hit_by_year.setdefault(q["to"][:4], []).append(q["hit"])
    rule_counts = {}
    for info in (sim.get("sel_info") or {}).values():
        rule_counts[info["rule"]] = rule_counts.get(info["rule"], 0) + 1
    return {
        **p,
        "n_rebalances": len(to),
        "mean_one_side_turnover": mean_to,
        "total_cost_frac": total_cost,
        "cost_drag_pp_yr": (total_cost / p["years"] * 100
                            if p.get("years") else None),
        "quarter_hit_rate": statistics.mean(hits) if hits else None,
        "quarter_hit_by_year": {y: statistics.mean(v)
                                for y, v in hit_by_year.items()},
        "quarters": qp,
        "selections": sim.get("sel_info"),
        "rule_counts": rule_counts,
    }


def pick_sector_mix(sel_info, sectors):
    """sector -> pick-count over all selections."""
    mix = {}
    unk = 0
    for info in sel_info.values():
        for s in info.get("names") or []:
            sec = (sectors.get(s) or {}).get("sector")
            if sec is None:
                unk += 1
                sec = "?unresolved"
            mix[sec] = mix.get(sec, 0) + 1
    return dict(sorted(mix.items(), key=lambda kv: -kv[1])), unk


# ----------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--artifact", default=str(DEFAULT_ARTIFACT),
                    help="baseline vi-th-pit-book JSON (params + window)")
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR),
                    help="dir containing set_pit_stocks/ and "
                         "set_pit_sectors.csv")
    ap.add_argument("--out-prefix", default="vi-th-pit-book-sector")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--refresh", action="store_true",
                    help="ignore Yahoo + view caches")
    ap.add_argument("--no-fetch", action="store_true",
                    help="do not fetch missing Yahoo caches")
    ap.add_argument("--no-sectors", action="store_true",
                    help="skip live Yahoo sector fetch (cache+maps only)")
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--scorers", default="v1abs,rank")
    args = ap.parse_args()

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    art = json.loads(Path(args.artifact).read_text())
    params = art["params"]
    score_dates = params["score_dates"]
    win_end = pd.Timestamp(params["window"][1])
    proxy_yield = params.get("tr_proxy_yield") or 0.04
    scorers = [s.strip() for s in args.scorers.split(",") if s.strip()]

    data_dir = Path(args.data_dir).expanduser()
    ptb.PIT_DIR = data_dir / "set_pit_stocks"
    print(f"artifact={Path(args.artifact).name} "
          f"dates={len(score_dates)} window<={win_end.date()} "
          f"proxy_yield={proxy_yield}", flush=True)

    panel = ptb.load_pit_panel()
    print(f"pit panel: {len(panel)} symbols", flush=True)
    cal = ptb.master_calendar(panel)
    cal = cal[(cal >= pd.Timestamp("2022-01-01")) & (cal <= win_end)]
    print(f"calendar: {len(cal)} days {cal[0].date()}..{cal[-1].date()}",
          flush=True)

    cand_path = WORK_DIR / "candidates.json"
    if cand_path.exists() and not args.refresh:
        cj = json.loads(cand_path.read_text())
        pit_cand = {k: set(v) for k, v in cj["pit"].items()}
        print("candidates loaded from cache", flush=True)
    else:
        pit_cand = build_pit_candidates(panel, score_dates)
        cand_path.write_text(json.dumps(
            {"pit": {k: sorted(v) for k, v in pit_cand.items()}}))
    for sd in score_dates:
        print(f"  {sd}: pit_cand={len(pit_cand[sd])}", flush=True)

    union_syms = sorted(set().union(*pit_cand.values())
                        - ptb.INDEX_SYMS)
    if args.limit:
        union_syms = union_syms[: args.limit]
    print(f"union symbols: {len(union_syms)}", flush=True)
    if args.prepare_only:
        return 0

    # ---- fetch missing Yahoo caches (fundamentals + bars) ----
    if not args.no_fetch:
        ptb.fetch_missing([s + ".BK" for s in union_syms],
                          args.refresh, args.workers)
    else:
        missing_ts = [s for s in union_syms
                      if not ptb.vbt._ts_cache(s + ".BK").exists()]
        print(f"no-fetch: {len(missing_ts)} syms lack timeseries cache",
              flush=True)

    # ---- TR price frame (same convention as the tr artifact) ----
    tr_path = WORK_DIR / "tr_frame.pkl"
    if tr_path.exists() and not args.refresh:
        P = pd.read_pickle(tr_path)
        print(f"TR frame loaded from cache {P.shape}", flush=True)
    else:
        P, tr_cov = ptb.tr_price_frame(panel, cal, set(union_syms),
                                       proxy_yield)
        P.to_pickle(tr_path)
        srcs = {}
        for c in tr_cov.values():
            srcs[c["src"]] = srcs.get(c["src"], 0) + 1
        print(f"TR frame {P.shape} srcs={srcs}", flush=True)

    # ---- score panel (v1abs absolute + rank metrics) ----
    vw_path = WORK_DIR / "views_pit.json"
    mr_path = WORK_DIR / "metric_rows.json"
    if vw_path.exists() and mr_path.exists() and not args.refresh:
        view_rows = {sd: rows for sd, rows in
                     json.loads(vw_path.read_text()).items()}
        metric_rows = json.loads(mr_path.read_text())
        print("views+metric_rows loaded from cache", flush=True)
    else:
        print("scoring pit leg ...", flush=True)
        view_rows, metric_rows = build_views_full(
            score_dates, pit_cand, panel, cal, P, limit=args.limit)
        vw_path.write_text(json.dumps(view_rows, default=str))
        mr_path.write_text(json.dumps(metric_rows, default=str))
        n_scored = sum(1 for rows in view_rows.values() for r in rows
                       if r.get("score_v1") is not None)
        print(f"views: {n_scored} scored name-dates, "
              f"{len(metric_rows)} metric rows", flush=True)

    views_full = {sd: rows for sd, rows in view_rows.items()}

    # ---- sectors ----
    print("resolving sectors ...", flush=True)
    sectors = resolve_sectors(union_syms, refresh=args.refresh,
                              fetch=not args.no_sectors)
    srcs = {}
    for v in sectors.values():
        srcs[v["src"]] = srcs.get(v["src"], 0) + 1
    n_unres = sum(1 for v in sectors.values() if not v["sector"])
    print(f"sectors: {srcs} unresolved={n_unres}", flush=True)

    # ---- variants x scorers ----
    results = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "artifact": str(Path(args.artifact).relative_to(ROOT)),
               "params": {"score_dates": score_dates,
                          "window": params["window"],
                          "price_mode": "tr",
                          "tr_proxy_yield": proxy_yield,
                          "cost_rt": ptb.COST_RT,
                          "gate": ptb.CANON["gate"],
                          "mos": ptb.CANON["mos"],
                          "variants": {k: sorted(v)
                                       for k, v in VARIANTS.items()}},
               "sector_coverage": {
                   "n_syms": len(union_syms),
                   "by_src": srcs, "unresolved": n_unres,
                   "sector_counts": _sector_counts(sectors)},
               "sims": {}}

    live_bench_ret = {}
    for variant, excluded in VARIANTS.items():
        cand_v = {}
        for sd in score_dates:
            cset = pit_cand.get(sd) or set()
            if excluded:
                cset = {s for s in cset
                        if (sectors.get(s) or {}).get("sector")
                        not in excluded}
            cand_v[sd] = cset
        for scorer in scorers:
            key = f"{variant}:{scorer}"
            print(f"sim {key} ...", flush=True)
            vw = views_for_variant(views_full, metric_rows, cand_v,
                                   scorer)
            sim = ptb.simulate(vw, cand_v, P, cal, scorer,
                               ptb.CANON["gate"], ptb.CANON["mos"])
            s = summarize(sim)
            results["sims"][key] = s
            if "total_ret" in s:
                mix, unk = pick_sector_mix(s.get("selections") or {},
                                           sectors)
                s["pick_sector_mix"] = mix
                s["pick_sector_unresolved"] = unk
                print(f"  {key}: total={s['total_ret']*100:+.1f}% "
                      f"bench={s['bench_ret']*100:+.1f}% "
                      f"excess={s['excess']*100:+.1f}% "
                      f"sharpe={s['sharpe']}", flush=True)
            if variant == "live" and "bench_ret" in s:
                live_bench_ret[scorer] = s["bench_ret"]

    # ---- deltas vs live (same bench for excess-vs-live-bench) ----
    results["delta_vs_live"] = {}
    for key, s in results["sims"].items():
        variant, scorer = key.split(":", 1)
        if variant == "live" or "total_ret" not in s:
            continue
        live = results["sims"].get(f"live:{scorer}") or {}
        d = {}
        if "total_ret" in live:
            d["d_total_ret_pp"] = (s["total_ret"] - live["total_ret"]) * 100
            d["d_cagr_pp"] = ((s.get("cagr") or 0)
                              - (live.get("cagr") or 0)) * 100
            d["d_maxdd_pp"] = ((s.get("maxdd") or 0)
                               - (live.get("maxdd") or 0)) * 100
            d["d_excess_ownbench_pp"] = (
                (s["excess"] - live["excess"]) * 100
                if s.get("excess") is not None
                and live.get("excess") is not None else None)
        lb = live_bench_ret.get(scorer)
        if lb is not None and s.get("bench_ret") is not None:
            # filtered book vs the LIVE book's benchmark: same yardstick
            d["excess_vs_livebench_pp"] = (
                s["total_ret"] - lb) * 100
            if "excess" in live:
                d["d_vs_live_excess_pp"] = (
                    s["total_ret"] - lb - live["excess"]) * 100
        results["delta_vs_live"][key] = d

    # artifact cross-check (live leg should reproduce pit:* rows)
    results["artifact_check"] = {}
    for scorer in scorers:
        rep = (art.get("sims") or {}).get(f"pit:{scorer}") or {}
        mine = results["sims"].get(f"live:{scorer}") or {}
        results["artifact_check"][scorer] = {
            "artifact_total_ret": rep.get("total_ret"),
            "rerun_total_ret": mine.get("total_ret"),
            "artifact_excess": rep.get("excess"),
            "rerun_excess": mine.get("excess"),
        }

    out_json = OUT_DIR / f"{args.out_prefix}-{datetime.now():%Y-%m-%d}.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=1, default=str))
    print(f"wrote {out_json}", flush=True)
    write_markdown(out_json.with_suffix(".md"), results)
    print(f"wrote {out_json.with_suffix('.md')}", flush=True)
    return 0


def _sector_counts(sectors):
    c = {}
    for v in sectors.values():
        sec = v.get("sector") or "?unresolved"
        c[sec] = c.get(sec, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: -kv[1]))


def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def write_markdown(path: Path, res: dict) -> None:
    sims = res.get("sims") or {}
    dl = res.get("delta_vs_live") or {}
    ac = res.get("artifact_check") or {}
    cov = res.get("sector_coverage") or {}
    L = [
        "# VI-TH PIT book — sector-filtered variants "
        f"({res['generated_at'][:10]})",
        "",
        "Same PIT universe, score dates, window, TR price frame, book "
        "rule and costs as `vi-th-pit-book-tr-2026-12-15.json` "
        "(pit leg only). Candidate sets per score date are filtered "
        "by sector; the rank scorer is re-ranked within each filtered "
        "set. Bench = EW of the variant's scored universe (same "
        "convention as the base sim).",
        "",
        "## Sector coverage (union of PIT candidates)",
        "",
        f"- symbols: {cov.get('n_syms')}, unresolved: "
        f"{cov.get('unresolved')}",
        f"- sources: {cov.get('by_src')}",
        "",
        "| sector | names |", "|---|---|",
    ]
    for sec, n in (cov.get("sector_counts") or {}).items():
        L.append(f"| {sec} | {n} |")
    L += [
        "",
        "## Results (gate=60, MOS=0.77, COST_RT=0.4%)",
        "",
        "| variant | scorer | total | bench | excess | CAGR | Sharpe | "
        "maxDD | turnover | q-hit% |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in sorted(sims):
        s = sims[key]
        if "total_ret" not in s:
            L.append(f"| {key} | — | {s.get('error', 'err')} | | | | | "
                     "| | |")
            continue
        L.append(
            f"| {key} | {_pct(s['total_ret'])} | {_pct(s['bench_ret'])}"
            f" | {_pct(s['excess'])} | {_pct(s['cagr'])} | "
            f"{_f(s['sharpe'])} | {_pct(s['maxdd'])} | "
            f"{_f((s.get('mean_one_side_turnover') or 0) * 100, 0)}% "
            f"| {_f((s.get('quarter_hit_rate') or 0) * 100, 0)}% |")
    L += [
        "",
        "## Delta vs live book (same scorer)",
        "",
        "| variant:scorer | Δtotal pp | Δexcess(own bench) pp | "
        "excess vs LIVE bench pp | Δvs live excess pp |",
        "|---|---|---|---|---|",
    ]
    for key in sorted(dl):
        d = dl[key]
        L.append(
            f"| {key} | {_f(d.get('d_total_ret_pp'))} | "
            f"{_f(d.get('d_excess_ownbench_pp'))} | "
            f"{_f(d.get('excess_vs_livebench_pp'))} | "
            f"{_f(d.get('d_vs_live_excess_pp'))} |")
    L += [
        "",
        "## Artifact reproduction check (live leg vs published)",
        "",
        "| scorer | artifact total | rerun total | artifact excess | "
        "rerun excess |",
        "|---|---|---|---|---|",
    ]
    for scorer, a in sorted(ac.items()):
        L.append(f"| {scorer} | {_pct(a.get('artifact_total_ret'))} | "
                 f"{_pct(a.get('rerun_total_ret'))} | "
                 f"{_pct(a.get('artifact_excess'))} | "
                 f"{_pct(a.get('rerun_excess'))} |")
    L += [
        "",
        "## Pick sector mix (all rebalances)",
        "",
        "| variant:scorer | sector mix | unresolved picks |",
        "|---|---|---|",
    ]
    for key in sorted(sims):
        s = sims[key]
        mix = s.get("pick_sector_mix") or {}
        mix_s = ", ".join(f"{k}:{v}" for k, v in
                          list(mix.items())[:8])
        L.append(f"| {key} | {mix_s} | "
                 f"{s.get('pick_sector_unresolved', '—')} |")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
