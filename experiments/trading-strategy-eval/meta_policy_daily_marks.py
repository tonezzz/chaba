#!/usr/bin/env python3
"""meta_policy_daily_marks.py — PHASE 4 daily forward marks for the
meta-policy chess layer (card trading-meta-policy-chess-layer,
PHASE 4: "paper promotion: winner gets forward ledger, same TRL
gates"; OPS-3430 scope 2).

Why this exists: meta_policy_forward.py shadows the six MONTHLY-grid
rules against the set-sector-paper oos ledger, but three registered
rules need DAILY sleeve marks forward and were documented under
DEFERRED_RULES: meta-vol-target (21d realized vol of sector-mom12),
meta-dd-breaker (daily sector-mom12 NAV drawdown), meta-cadence-dual-mom
(daily argmax across arms at native cadences). This producer emits the
per-arm DAILY mark series those rules consume.

Mark basis = the sleeve-tapes common basis (Phase 0): equity arms are
the SAME builders sleeve_tapes.py uses — stock-level baskets marked on
set_pit_stocks_tr tr_close with cost_model_v2 per-name costs — so the
forward marks are literally the in-sample tapes extended by new data.
That keeps meta-vol-target / meta-dd-breaker / meta-cadence-dual-mom
forward evidence on the identical basis the TRL stage-6 verdicts were
scored on. (The monthly shadow books deliberately use the live
sector-paper ledger basis instead — a different, coarser evidence
stream; both are mark-only.)

Arms emitted (marks/<arm>.nav.csv, sleeve-tapes/v1-ish schema):
  sector-mom12, sector-mom12-ls, vi-quality-value, gold-thb-bh,
  mai-dual-mom, mai-dual-mom-sma200

NOT emitted:
  mai-proxy-ew — research/mark-only sleeve; its exec proxy
    (data/mai-proxy/ew_all_index.csv) is a scratch artifact that does
    not exist on the job host. cadence-dual-mom's forward shadow
    therefore runs on 6/7 arms; the missing arm is recorded in the
    manifest and the shadow summary (it was ~9% of in-sample
    book-days).
  cash — no marks needed.

MAI arms deviate from sleeve_tapes' ledger-passthrough on purpose: the
committed ledgers are stale snapshots, so this producer re-runs the
registered engine (score_wave1.load_mai + run_mai, entry_sma_gate
variant for sma200) on the freshest mai.csv — same semantics, live
tail.

vi-quality-value reads the LATEST committed vi-th-pit-book-tr-*.json
artifact (excluding the -np variant); selections are quarterly so the
current book simply marks forward until the next artifact lands.

Inputs (tony-dell job-host layout; all paths overridable):
  --data          lab data dir (set_pit_stocks/, set_pit_stocks_tr/,
                  set.csv, set_pit_sectors.csv, set_constituents_pit.
                  csv, mai.csv, usd_thb*.csv, xau_usd*.csv)
  --cost-panel    cost_model_v2 panel pkl
  --vi-glob       glob for vi-th-pit-book-tr artifacts (default picks
                  the newest under docs/reports/edge-exhaust/)
  --out           output dir (default .../meta-policy/forward/marks)
  --arms          comma subset (default: all supported)

Usage (on tony-dell, after the daily set/gold refreshes ~08:45):
    cd ~/CascadeProjects/chaba && \
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/meta_policy_daily_marks.py
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
GOLD = REPO / "experiments" / "gold-thb-usd-causality"
DEFAULT_DATA = GOLD / "data"
DEFAULT_COST = REPO / "data" / "cost-model-v2" / "cost_panel.pkl"
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "meta-policy" / "forward" / "marks")
VI_GLOB_DIR = REPO / "docs" / "reports" / "edge-exhaust"

MAI_START = "2015-06-01"          # score_wave1.evaluate_mai default
SUPPORTED_ARMS = [
    "sector-mom12", "sector-mom12-ls", "vi-quality-value",
    "gold-thb-bh", "mai-dual-mom", "mai-dual-mom-sma200",
]
UNAVAILABLE = {
    "mai-proxy-ew": "exec proxy data/mai-proxy/ew_all_index.csv is a "
                    "scratch artifact absent on the job host — arm "
                    "cannot be marked forward (research/mark-only "
                    "sleeve anyway)",
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def latest_vi_artifact(vi_glob: str | None) -> Path | None:
    """Newest vi-th-pit-book-tr-*.json, excluding the -np variant."""
    if vi_glob:
        p = Path(vi_glob)
        if p.is_file():
            return p
        hits = sorted(REPO.glob(vi_glob))
        hits = [h for h in hits if h.is_file() and "-np-" not in h.name]
        return hits[-1] if hits else None
    hits = [p for p in VI_GLOB_DIR.glob("vi-th-pit-book-tr-*.json")
            if "-np-" not in p.name]
    return hits[-1] if hits else None


def mai_marks(sw, data: Path, entry_sma_gate: bool) -> pd.DataFrame:
    """Fresh MAI dual-mom daily nav from the registered engine —
    same run_mai semantics as the committed ledgers, live tail."""
    df = sw.load_mai(data)
    led, _trades, _eq = sw.run_mai(df, MAI_START,
                                   entry_sma_gate=entry_sma_gate)
    if led.empty:
        return pd.DataFrame()
    out = pd.DataFrame({
        "date": led["date"],
        "nav": led["eq"].astype(float).round(8),
        "invested": led["pos"].astype(str).ne("FLAT").astype(float),
        "pos": led["pos"],
    })
    return out


def build_ctx(data: Path, cost_panel: Path, st):
    """Mirror sleeve_tapes.main()'s context assembly."""
    for p in (str(HERE), str(GOLD / "live"), str(GOLD / "research")):
        if p not in sys.path:
            sys.path.insert(0, p)
    sw = _load("score_wave1", HERE / "score_wave1.py")
    sr = _load("set_sector_rotation",
               GOLD / "research" / "set_sector_rotation.py")
    audit = _load("set_sector_pit_audit",
                  GOLD / "research" / "set_sector_pit_audit.py")
    ssp = _load("set_sector_paper", GOLD / "live" / "set_sector_paper.py")
    lsv2 = _load("set_sector_ls_v2",
                 GOLD / "research" / "set_sector_ls_v2.py")
    ctx = {"data": data, "stocks": "set_pit_stocks",
           "bench_csv": "set.csv", "sw": sw, "sr": sr, "audit": audit,
           "ssp": ssp, "lsv2": lsv2,
           "sectors": st.load_sectors(data)}
    P_tr, R, _bench = st.load_tr_panel(ctx)
    ctx["P_tr"], ctx["R"] = P_tr, R
    cal_union = P_tr.index
    ctx["cost"] = st.CostPanel(cost_panel, cal_union)
    return ctx


def normalize_nav(df: pd.DataFrame, arm: str) -> pd.DataFrame:
    """Builder nav df -> marks schema (date,nav,invested,...)."""
    if df is None or df.empty or "nav" not in df.columns:
        return pd.DataFrame()
    out = df.copy()
    out["date"] = pd.to_datetime(out["date"])
    out = out.sort_values("date").drop_duplicates("date", keep="last")
    out["nav"] = out["nav"].astype(float)
    if "invested" not in out.columns:
        out["invested"] = 1.0
    keep = [c for c in ("date", "nav", "invested", "gross_short",
                        "n_long", "n_short", "turnover_bps", "cost_bps",
                        "pos") if c in out.columns]
    out = out[keep].reset_index(drop=True)
    for c in ("turnover_bps", "cost_bps"):
        if c not in out.columns:
            out[c] = 0.0
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--cost-panel", default=str(DEFAULT_COST))
    ap.add_argument("--vi-glob", default=None,
                    help="explicit vi-th-pit-book-tr artifact path/glob "
                         "(default: newest non-np under "
                         "docs/reports/edge-exhaust/)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--arms", default=",".join(SUPPORTED_ARMS))
    a = ap.parse_args()

    data, cost_panel, out = (Path(a.data), Path(a.cost_panel),
                             Path(a.out))
    out.mkdir(parents=True, exist_ok=True)
    arms = [s.strip() for s in a.arms.split(",") if s.strip()]

    vi_path = latest_vi_artifact(a.vi_glob)
    manifest = {
        "schema_version": "meta-policy-daily-marks/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "card": "trading-meta-policy-chess-layer",
        "phase": 4,
        "basis": "sleeve-tapes common basis (set_pit_stocks_tr tr_close "
                 "+ cost_model_v2 per-name) — identical construction to "
                 "the Phase-0 tapes, extended by new data",
        "inputs": {"data": str(data), "cost_panel": str(cost_panel),
                   "vi_artifact": str(vi_path) if vi_path else None},
        "unavailable": UNAVAILABLE,
        "arms": {},
    }

    # equity arms need the TR panel + cost panel; gold needs only the
    # module (ctx={"data"}), MAI needs score_wave1 — skip the heavy
    # ctx when unused
    EQUITY_ARMS = {"sector-mom12", "sector-mom12-ls",
                   "vi-quality-value"}
    needs_ctx = bool(EQUITY_ARMS & set(arms))
    needs_st = needs_ctx or "gold-thb-bh" in arms
    needs_sw = any(x.startswith("mai-") for x in arms)
    if needs_ctx or needs_st or needs_sw:
        for p in (str(HERE), str(GOLD / "live"), str(GOLD / "research")):
            if p not in sys.path:
                sys.path.insert(0, p)
    st = ctx = None
    if needs_st:
        st = _load("sleeve_tapes", HERE / "sleeve_tapes.py")
    if needs_ctx:
        ctx = build_ctx(data, cost_panel, st)
        print(f"ctx ready: P_tr {ctx['P_tr'].shape[1]} syms x "
              f"{len(ctx['P_tr'])} days "
              f"{ctx['P_tr'].index[0].date()}.."
              f"{ctx['P_tr'].index[-1].date()}", flush=True)
    elif needs_st:
        ctx = {"data": data}
    sw = (ctx or {}).get("sw") or (
        _load("score_wave1", HERE / "score_wave1.py")
        if needs_sw else None)

    def emit(arm: str, nav: pd.DataFrame, meta: dict):
        nav = normalize_nav(nav, arm)
        if nav.empty:
            manifest["arms"][arm] = {**meta, "error": "empty nav"}
            return
        nav.to_csv(out / f"{arm}.nav.csv", index=False)
        last = str(pd.Timestamp(nav["date"].iloc[-1]).date())
        try:
            stats = st.tape_stats(nav) if st is not None else {}
        except Exception:
            stats = {}
        manifest["arms"][arm] = {
            **meta, "last_mark": last, "n_marks": int(len(nav)),
            "nav_last": round(float(nav["nav"].iloc[-1]), 6),
            "stats": stats}
        print(f"  {arm}: {len(nav)} marks ..{last} "
              f"nav={nav['nav'].iloc[-1]:.4f}", flush=True)

    for arm in arms:
        print(f"=== {arm} ===", flush=True)
        try:
            if arm == "sector-mom12":
                _n, nav, _p, meta = st.sleeve_sector_mom12(ctx)
                emit(arm, nav, meta)
            elif arm == "sector-mom12-ls":
                _n, nav, _p, meta = st.sleeve_sector_mom12_ls(ctx)
                emit(arm, nav, meta)
            elif arm == "vi-quality-value":
                if vi_path is None:
                    manifest["arms"][arm] = {
                        "error": "no vi-th-pit-book-tr artifact found"}
                    continue
                st.DEFAULT_VI_JSON = vi_path
                _n, nav, _p, meta = st.sleeve_vi_quality_value(ctx)
                emit(arm, nav, meta)
            elif arm == "gold-thb-bh":
                _n, nav, _p, meta = st.sleeve_gold_thb_bh(ctx)
                emit(arm, nav, meta)
            elif arm in ("mai-dual-mom", "mai-dual-mom-sma200"):
                nav = mai_marks(sw, data,
                                entry_sma_gate=(arm.endswith("sma200")))
                emit(arm, nav, {"source": "score_wave1.run_mai fresh "
                                f"(entry_sma_gate={arm.endswith('sma200')}"
                                ") on live mai.csv"})
            else:
                manifest["arms"][arm] = {
                    "error": UNAVAILABLE.get(arm, "unsupported arm")}
        except Exception as e:  # one arm must not kill the rest
            manifest["arms"][arm] = {"error": f"{type(e).__name__}: {e}"}
            print(f"  {arm}: ERROR {e}", flush=True)

    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False,
                   default=str) + "\n")
    print(f"manifest -> {out / 'manifest.json'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
