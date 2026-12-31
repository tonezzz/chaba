#!/usr/bin/env python3
"""VI quality-value PIT audit — evidence script (read-only research).

Card vi-quality-value-pit-fundamentals-audit-11cc80. Answers, with
recomputable numbers:

  Q1  PIT universe: reconstructs the pit-book candidate sets
      (SET50/SET100 members_on UNION PIT top-80 trailing turnover)
      per score date and measures churn vs the live book's fixed
      current80 snapshot.
  Q4  Score sensitivity: re-runs the canonical book sim (same TR
      price frame, same EW/cost mechanics as vi-th-pit-book.py) and
      recomputes quarterly returns excluding the top-3 and bottom-3
      name contributors per quarter.

Q2/Q3 are answered by citation (vi-score-pit-audit-2026-12-15,
pit-universe-delisted-2026-12-15) plus the lag constants verified
here. Writes a JSON artifact; the MD report is hand-written from it.

Usage: python3 scripts/trading/vi/vi-qv-pit-audit.py [--out PATH]
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
BOOK_JSON = (ROOT / "docs" / "reports" / "edge-exhaust"
             / "vi-th-pit-book-tr-2026-12-15.json")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ptb = _load("vi_th_pit_book", ROOT / "scripts" / "trading" / "vi" / "vi-th-pit-book.py")


# ------------------------------------------------------------- book sim --

def run_book(sel_by_entry: dict, cal: pd.DatetimeIndex,
             R: pd.DataFrame, cost_rt: float = ptb.COST_RT,
             ) -> dict[pd.Timestamp, float]:
    """Exact replica of vi-th-pit-book.sim_book's book leg (no bench,
    no cost panel): EW picks, COST_RT on one-side turnover. Returns
    {cal_day: nav} recorded post-rebalance, like sim records[]."""
    start = min(sel_by_entry)
    i0 = list(cal).index(start)
    window = cal[i0:]
    cash = 1.0
    pos: dict[str, float] = {}
    navs: dict[pd.Timestamp, float] = {}
    turnovers = []
    for d in window:
        if d != window[0]:
            r = R.loc[d]
            for s in list(pos):
                pos[s] *= 1.0 + float(r.get(s, 0.0) or 0.0)
        nav = cash + sum(pos.values())
        if d in sel_by_entry:
            sel = sel_by_entry[d]
            nav_pre = nav
            n = len(sel)
            target = nav_pre / n if n else 0.0
            selset = set(sel)
            sells = buys = 0.0
            newpos = {}
            for s in set(pos) | selset:
                cur = pos.get(s, 0.0)
                tgt = target if s in selset else 0.0
                diff = tgt - cur
                if diff < 0:
                    sells += -diff
                elif diff > 0:
                    buys += diff
                if tgt > 0:
                    newpos[s] = tgt
            turnover = max(sells, buys)
            cash += sells - buys - cost_rt * turnover
            pos = newpos
            turnovers.append({"date": str(d.date()),
                              "turnover": turnover,
                              "nav_pre": nav_pre, "n": n})
        navs[d] = cash + sum(pos.values())
    return {"navs": navs, "turnovers": turnovers,
            "window": (window[0], window[-1])}


def quarter_returns(navs: dict, sel_dates: list[pd.Timestamp],
                    end: pd.Timestamp) -> list[dict]:
    """book return per rebalance interval [d_i, d_{i+1}) + final stub."""
    out = []
    bounds = list(sel_dates) + [end]
    for a, b in zip(bounds[:-1], bounds[1:]):
        if a in navs and b in navs:
            out.append({"from": str(a.date()), "to": str(b.date()),
                        "book": float(navs[b] / navs[a] - 1.0)})
    return out


def standalone_returns(T: pd.DataFrame, picks: list[str],
                       d0: pd.Timestamp, d1: pd.Timestamp) -> dict:
    """TR return of each pick over [d0, d1): T[d1]/T[d0]-1 (the sim's
    effective entry is post-rebalance at d0, exit post-rebalance at
    d1 — identical convention to quarterly_periods)."""
    out = {}
    for s in picks:
        if s not in T.columns:
            out[s] = None
            continue
        t0, t1 = T[s].get(d0), T[s].get(d1)
        if t0 is None or t1 is None or not np.isfinite(t0) \
                or not np.isfinite(t1) or t0 <= 0:
            out[s] = None
        else:
            out[s] = float(t1 / t0 - 1.0)
    return out


def leave_out_k(n: int, k: int = 3, keep_min: int = 3) -> int:
    """How many names to drop from each tail: up to k, but never leave
    fewer than keep_min names."""
    return max(0, min(k, (n - keep_min) // 2))


def sensitivity_variants(sel_by_entry, cal, R, T, end,
                         mode: str) -> dict:
    """mode: 'both' (drop top-k AND bottom-k), 'winners', 'losers'."""
    sel_dates = sorted(sel_by_entry)
    drop_map = {}
    detail = []
    for i, d0 in enumerate(sel_dates):
        d1 = sel_dates[i + 1] if i + 1 < len(sel_dates) else end
        picks = list(sel_by_entry[d0])
        rets = standalone_returns(T, picks, d0, d1)
        ranked = sorted(((s, r) for s, r in rets.items()
                         if r is not None), key=lambda kv: kv[1])
        n = len(ranked)
        k = leave_out_k(n)
        if k == 0:
            continue
        losers = [s for s, _ in ranked[:k]]
        winners = [s for s, _ in ranked[-k:]]
        if mode == "both":
            drop = set(losers) | set(winners)
        elif mode == "winners":
            drop = set(winners)
        else:
            drop = set(losers)
        kept = [s for s in picks if s not in drop]
        if len(kept) < 3:
            kept = picks  # safety, shouldn't trigger
        drop_map[d0] = kept
        detail.append({"quarter": f"{d0.date()}..{d1.date()}",
                       "n": n, "k": k, "dropped": sorted(drop),
                       "kept": len(kept)})
    sim2 = run_book(drop_map_full(sel_by_entry, drop_map), cal, R)
    navs = sim2["navs"]
    qs = quarter_returns(navs, sel_dates, end)
    first, last = navs[sel_dates[0]], navs[end] if end in navs else \
        navs[max(navs)]
    return {"total_ret": float(last / first - 1.0),
            "quarters": qs, "drops": detail,
            "nav_last": float(last)}


def drop_map_full(sel_by_entry, drop_map):
    out = {}
    for d, picks in sel_by_entry.items():
        out[d] = drop_map.get(d, list(picks))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    book = json.loads(BOOK_JSON.read_text())
    score_dates = book["params"]["score_dates"]
    proxy_yield = book["params"]["tr_proxy_yield"] or 0.04

    print("loading pit panel ...", flush=True)
    panel = ptb.load_pit_panel()
    cal = ptb.master_calendar(panel)
    cal = cal[cal >= pd.Timestamp("2022-01-01")]
    # truncate to the committed artifact's window — set_pit_stocks and
    # the Yahoo bar cache have both been refreshed since 2026-12-15
    # (adjclose revisions + 3 extra trading days), so an untruncated
    # rerun cannot reproduce the published numbers exactly.
    win_end = pd.Timestamp(book["params"]["window"][1])
    cal = cal[cal <= win_end]
    print(f"panel={len(panel)} cal={len(cal)} "
          f"{cal[0].date()}..{cal[-1].date()}", flush=True)

    # ------------------------------------------------ Q1: universes --
    print("building candidates (turnover top-80 per date) ...",
          flush=True)
    current80 = ptb.viscore.thai_universe(80)
    cur_bare = sorted(s[:-3] for s in current80)
    pit_cand, cur_cand = ptb.build_candidates(panel, score_dates,
                                              current80)

    union_pit = set().union(*pit_cand.values())
    union_cur = set(cur_bare)
    in_panel = set(panel)
    # liveness at window end: last raw date
    last_raw = {s: df.index[-1] for s, df in panel.items()}
    cal_end = cal[-1]

    def dead_by_end(s):
        lr = last_raw.get(s)
        return lr is not None and (cal_end - lr).days > 45

    pit_only = sorted(union_pit - union_cur)
    cur_never_pit = sorted(s for s in union_cur
                           if not any(s in pit_cand[sd]
                                      for sd in score_dates))
    # per-date: pit candidates absent from current80
    per_date_excl = {sd: len(pit_cand[sd] - union_cur)
                     for sd in score_dates}
    # churn between consecutive score dates
    churn = []
    prev = None
    for sd in score_dates:
        cur = pit_cand[sd]
        if prev is not None:
            churn.append({"date": sd,
                          "entered": len(cur - prev),
                          "exited": len(prev - cur),
                          "n": len(cur)})
        prev = cur
    q1 = {
        "score_dates": score_dates,
        "current80_n": len(cur_bare),
        "pit_cand_sizes": {sd: len(pit_cand[sd]) for sd in score_dates},
        "pit_churn": churn,
        "union_pit_names": len(union_pit),
        "union_cur_names": len(union_cur),
        "pit_only_names": len(pit_only),
        "pit_only_dead_by_end": sum(1 for s in pit_only
                                    if dead_by_end(s)),
        "pit_only_alive_by_end": sum(1 for s in pit_only
                                     if s in panel and not dead_by_end(s)),
        "pit_only_no_panel": sum(1 for s in pit_only
                                 if s not in in_panel),
        "cur_names_never_pit_eligible": len(cur_never_pit),
        "cur_never_pit_list": cur_never_pit,
        "pit_only_list": pit_only,
        "per_date_pit_not_in_current80": per_date_excl,
    }

    # ------------------------------------------------ Q4: sensitivity --
    pick_syms = set()
    sims_sel = {}
    for key, sim in book["sims"].items():
        sel = {pd.Timestamp(k): list(v["names"])
               for k, v in sim["selections"].items()}
        sims_sel[key] = sel
        for names in sel.values():
            pick_syms.update(names)
    pick_syms -= ptb.INDEX_SYMS
    print(f"pick names union: {len(pick_syms)}", flush=True)

    T, tr_cov = ptb.tr_price_frame(panel, cal, pick_syms, proxy_yield)
    R = T.pct_change().fillna(0.0)
    end = cal[-1]

    q4 = {}
    for key, sel in sims_sel.items():
        sel_dates = sorted(sel)
        # sanity: entry dates must be cal days
        assert all(d in set(cal) for d in sel_dates), key
        base = run_book(sel, cal, R)
        navs = base["navs"]
        first, last = navs[sel_dates[0]], navs[end]
        # reported check
        rep = book["sims"][key]
        rep_q = rep["quarters"]
        my_q = quarter_returns(navs, sel_dates, end)
        # align: reported quarters exclude nothing; compare lengths
        q4[key] = {"reported_total_ret": rep["total_ret"],
                   "recomputed_total_ret": float(last / first - 1.0),
                   "n_quarters_reported": len(rep_q),
                   "n_quarters_mine": len(my_q),
                   "max_abs_q_diff": None,
                   "variants": {}}
        if len(my_q) == len(rep_q):
            diffs = [abs(a["book"] - b["book"])
                     for a, b in zip(my_q, rep_q)]
            q4[key]["max_abs_q_diff"] = float(max(diffs))
        for mode in ("both", "winners", "losers"):
            v = sensitivity_variants(sel, cal, R, T, end, mode)
            q4[key]["variants"][mode] = {
                "total_ret": v["total_ret"],
                "delta_pp_vs_base": (v["total_ret"]
                                     - (last / first - 1.0)) * 100,
                "n_drop_events": len(v["drops"]),
                "drops": v["drops"],
                "quarters": v["quarters"],
            }
        print(f"  {key}: base={last/first-1.0:+.4f} "
              f"reported={rep['total_ret']:+.4f} "
              f"maxqdiff={q4[key]['max_abs_q_diff']}", flush=True)

    out = {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
           "book_json": str(BOOK_JSON.relative_to(ROOT)),
           "q1_universe": q1, "q4_sensitivity": q4}
    txt = json.dumps(out, indent=1, default=str)
    if args.out:
        Path(args.out).write_text(txt)
        print(f"wrote {args.out}")
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
