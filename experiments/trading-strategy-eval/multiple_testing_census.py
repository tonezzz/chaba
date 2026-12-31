#!/usr/bin/env python3
"""Multiple-testing census + deflated-Sharpe application for the
edge-exhaust program (card edge-exhaust-registry-multiple-testing /
BEN-2540).

Builds the trials-count table by family (every scored variant ever
run, per docs/reports + experiments/), then applies the
Bailey-Lopez de Prado deflated Sharpe (deflated_sharpe.py) to the
surviving candidates and emits
docs/reports/edge-exhaust/multiple-testing-<date>.json.

Counting convention: a TRIAL is one distinct scored parameterization
of a strategy/signal — each cell of a parameter grid counts once.
Re-scoring the SAME rules on corrected data (PIT rescore, v3
missing-close rescore, corporate-action scrub) is the same trial
measured again, not a new hypothesis; those re-runs are tallied in
`runs` but not in `variants`. Sensitivity windows/universes of one
rule likewise count once.

Run from repo root:
    python3 experiments/trading-strategy-eval/multiple_testing_census.py \
        --out docs/reports/edge-exhaust/multiple-testing-2026-12-15.json
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deflated_sharpe as ds  # noqa: E402

# ---------------------------------------------------------------- census --
# (family, variants, scored_runs, sources)
CENSUS = [
    ("registry-god-strategies",
     50, 90,
     "strategy-registry.json 9 entries + wave1-scorecards.json; "
     "incl. respec-liqgate 7-variant gate grid x2 universes, "
     "set-momentum-pit bake-off 17 runs (mom6/mom12/mom12m1/momvol/"
     "lowvol x SET50/SET100 + horizon filters), sector-rotation "
     "coarse+fine x mom1/3/6/12, god-pit floors, mean-reversion 5+2"),
    ("eval_mtf_gold_grid",
     15, 30,
     "eval_mtf.py VARIANTS (15) x close/next-open fills where run; "
     "2026-12-12 dispatch scored first 7"),
    ("gold-paper-books",
     9, 11,
     "gold-eval books: insample, insample-hyst, insample-vol + "
     "oos/oos-hyst/oos-mtf-verify/oos-sm2t15mh730/oos-vol/"
     "oos-sm3mh730/oos-sm3/oos-sm3t15 "
     "(vi-scoreboard-2026-12-15.json; sm3* added 2026-12-31)"),
    ("gold-research-evals",
     80, 120,
     "trended_grid 15 cells + trended_knn_grid 24 + flow/score_window/"
     "sentiment/walkforward/vah/bias/validate_mm_dir ~30 + "
     "jump-hazard family ~20 (baseline + laneA 8 + laneB 4 LLM + "
     "laneC 3 DL + ensembles + THB/DXY legs)"),
    ("signal-screens",
     702, 1746,
     "signal_screen daily 464 cells + intraday 128 + gold-intraday "
     "32 + candlestick screen 78 cells (42 PIT-daily + 36 1h top-30 "
     "liquid, card edge-exhaust-candlestick-screen) = 702 unique "
     "cells; regime-calendar 889 re-slices + screen_robust "
     "costs/ensemble/stability 171 re-measurements + candlestick "
     "v1/v2/consolidated re-scores (counted in runs, not variants)"),
    ("spectral-band-screen",
     1680, 2400,
     "spectral_screen.py (card signal-geom-spectral-screen): 7 series "
     "(SET, MAI, XAUUSD, USDTHB, XAUTHB, DXY, SET-EW PIT bench) x 6 "
     "wavelet/bandpass bands x 2 flavors (mom/rev) x 4 horizons x "
     "2 sides = 672 evt cells + 168 vol cells per decomposition; "
     "zero-phase DWT + causal Butterworth passes = 1680 variants; "
     "allday timing cells + SOPWAV forecasts counted in runs"),
    ("mai-det-basket-screen",
     288, 1170,
     "mai_det_basket.py (card signal-geom-mai-det-basket): 8 signals "
     "(det/vg_h/vg_deg/pe/pe4/lam/lbar + det-vg_h rank-combined) x 2 "
     "windows (126/252) x 3 exposure maps (tercile/quintile/"
     "flat-bottom-tercile) x 2 directions (long-high/sign-flipped) x "
     "3 rebalance horizons (5/21/63d) = 288 PIT-basket variants; "
     "cost scales 0/1/2 + MAI index references + 3 benchmarks "
     "counted in runs"),
    ("regime-overlay-integration",
     78, 240,
     "regime_overlay_eval.py (card signal-geom-regime-overlay): 6 "
     "conditioning features (specE band-energy, det_252, vg_h_252, "
     "vg_deg_252, ord_rv IS-fitted rv20 vocabulary, mtf_score) + "
     "TE-channel tilts (te_dxy/te_xau) x 4 books (sector-mom12 "
     "BoP+EoP x gate_replace/gate_and/volsize, mai-dual-mom, "
     "gold-overlay x gate/volsize/te_tilt, vi-paper pit:v1abs+"
     "pit:rank quarterly gates) = ~78 overlay cells scored vs "
     "unconditioned base on IS/OOS splits; IS-frozen tercile edges + "
     "rv21 maps, NW-t on overlay-base diff"),
    ("vi-quant-backtests",
     45, 60,
     "vi-backtest v1/v2/v3-benchfix/midcap150 (4 scorers) + "
     "replay-ablation 16 variants + midcap replays 3 + us-replay + "
     "edgar pilots 2 + flags/divstudy/mom-interact/sector-decay/"
     "div-decomp/us-validation ~15 + phase0 run1/run2 scorers"),
    ("chirp-matched-filter-suite",
     750, 780,
     "chirp-market-pilot (OPS-2735 program, retro-registered "
     "OPS-2829): matched-filter scans over SET calendar/overnight/"
     "intraday/hourly, 70 daily + 29 crypto asset scans, XAU lead-lag, "
     "30-pair lead-lag network, US CPI/NFP event filter, periodic "
     "folding 2-120d, PM2.5 cross-domain + environmental diurnal/"
     "weekend/burning cells; ~750 scored cells estimated from "
     "out/*.json stat-bearing nodes (intraday per-series tests "
     "aggregated); all market-timing candidates dead at instrument/"
     "cost; PM2.5 environmental validated non-tradable"),
    ("shadow-books",
     0, 12,
     "vi-paper SHADOW_VARIANTS 6 + vi-us book + set-eval oos books "
     "5 — forward trackers of already-counted variants; counted in "
     "runs only (no new in-sample selection surface yet)"),
    ("misc-research-evals",
     185, 220,
     "session-intraday ~40 cells (self-reported), hurst gates ~18, "
     "news-sentiment-overlay ~70 cells + ~5 overlay variants, "
     "liquidity-premium-disentangle 2, global-indexes/markets waves "
     "~20, industry/fdi/corporate-linkage ~15, impulse-response ~10, "
     "etoro/bank-credit/contract-intel ~10"),
]

# ------------------------------------------------------------- survivors --
# sr_ann: annualized Sharpe; freq: obs/year; n_obs: return observations;
# skew/kurt: return moments (kurt = non-excess); source notes.
SURVIVORS = [
    {"id": "mai-dual-momentum",
     "sr_ann": 0.626, "freq": 252, "n_obs": 2804,
     "skew": -1.322, "kurt": 24.12,
     "note": "wave1-scorecards.json + recomputed from "
             "ledger_mai-dual-momentum.csv eq column; fat tails "
             "(exkurt 21.1)"},
    {"id": "sector-mom12-regime6m",
     "sr_ann": 0.55, "freq": 12, "n_obs": 239,
     "skew": 0.0, "kurt": 3.0,
     "note": "monthly mark-only ledger, 2007-01->2026-12; moments "
             "unavailable (ledger on tony-dell) -> normal assumed"},
    {"id": "sector-global-overlay",
     "sr_ann": 0.53, "freq": 12, "n_obs": 239,
     "skew": 0.0, "kurt": 3.0,
     "note": "set_timing_overlay_paper composite gate; same caveat"},
    {"id": "stock-mom6-PIT-SET50",
     "sr_ann": 0.22, "freq": 252, "n_obs": 2750,
     "skew": 0.0, "kurt": 3.0,
     "note": "set-eval insample_mom6 / summary_pit-set50_mom6.json; "
             "normal assumed"},
    {"id": "gold-paper-base-insample",
     "sr_ann": 0.6876, "freq": 252, "n_obs": 2977,
     "skew": -0.669, "kurt": 12.86,
     "note": "recomputed this dispatch: paper_trade.run() 2015-06-01->"
             "2026-10-31, cost_rt=0.0012, daily equity = N0+cum realized"
             "+open mtm; beats nothing — buy-hold XAU/THB Sharpe 0.743"},
    {"id": "gold-sm2-mh730-insample",
     "sr_ann": 0.7452, "freq": 252, "n_obs": 2977,
     "skew": -0.570, "kurt": 15.09,
     "note": "best ACTIVE eval_mtf variant (5 roundtrips); "
             "sellmax2/sm2-trail25 hit 0.752 but are degenerate "
             "(1 roundtrip ~ buy-hold)"},
]

VI_RHO = [
    {"id": "vi-score-TH-fwd12m",
     "rho_perdate_mean": 0.1835, "rho_pooled": 0.1662,
     "n_dates": 14, "t_perdate": 6.47, "n_obs_names": 1377,
     "note": "vi-backtest-2026-12-13.json by_region TH horizons.12; "
             "overlapping 12m windows -> effective independent "
             "dates ~4-5 (report's own caveat)"},
    {"id": "vi-score-US-fwd12m",
     "rho_perdate_mean": 0.0411, "rho_pooled": 0.0442,
     "n_dates": 14, "t_perdate": 0.80, "n_obs_names": 1574,
     "note": "same source, US region — fails even uncorrected"},
]

N_GRID = [50, 150, 500, 1000, 2000]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    total_variants = sum(v for _, v, _, _ in CENSUS)
    total_runs = sum(r for _, _, r, _ in CENSUS)

    survivors = []
    for s in SURVIVORS:
        sr_p = s["sr_ann"] / math.sqrt(s["freq"])
        rows = []
        for n in N_GRID:
            emax_p = ds.expected_max_sharpe(n, s["n_obs"], s["skew"], s["kurt"])
            req_p = ds.required_sharpe_period(n, s["n_obs"], skew=s["skew"],
                                              kurt=s["kurt"])
            d = ds.psr(sr_p, emax_p, s["n_obs"], s["skew"], s["kurt"])
            rows.append({
                "n_trials": n,
                "e_max_sharpe_ann": round(emax_p * math.sqrt(s["freq"]), 4),
                "required_sharpe_ann": round(req_p * math.sqrt(s["freq"]), 4),
                "dsr": round(d, 4),
                "clears_5pct": bool(d >= 0.95)})
        # headline verdict at the census point estimate
        n_head = 1000
        emax_p = ds.expected_max_sharpe(n_head, s["n_obs"], s["skew"], s["kurt"])
        d_head = ds.psr(sr_p, emax_p, s["n_obs"], s["skew"], s["kurt"])
        survivors.append({**s, "by_n_trials": rows,
                          "verdict_at_N1000": {
                              "dsr": round(d_head, 4),
                              "clears": bool(d_head >= 0.95),
                              "required_sharpe_ann": round(
                                  ds.required_sharpe_period(
                                      n_head, s["n_obs"], skew=s["skew"],
                                      kurt=s["kurt"])
                                  * math.sqrt(s["freq"]), 4)}})

    # VI rho analogue: Fisher-z, effective-n scenarios
    vi = []
    for v in VI_RHO:
        for n_eff, tag in [(v["n_obs_names"], "pooled-n"),
                           (v["n_dates"] * 76, "dates-x-names-raw"),
                           (5 * 76, "eff-5-independent-years")]:
            r = ds.deflated_rho(v["rho_perdate_mean"], int(n_eff),
                                n_trials=45)
            vi.append({"id": v["id"], "n_eff_scenario": tag,
                       "n_eff": int(n_eff), **r})

    out = {
        "schema_version": "multiple-testing-census/v1",
        "card": "edge-exhaust-registry-multiple-testing",
        "ref": "BEN-2540",
        "method": "Bailey & Lopez de Prado (2014) deflated Sharpe; "
                  "E[max SR] = sqrt(1/(T-1)) * G(N), "
                  "G(N)=(1-g)Phi^-1(1-1/N)+g Phi^-1(1-1/(Ne)); "
                  "DSR>=0.95 clears at 5%",
        "counting_convention": "trial = distinct scored "
                               "parameterization; re-scores of same "
                               "rules on corrected data count once",
        "census": [{"family": f, "variants": v, "scored_runs": r,
                    "sources": s} for f, v, r, s in CENSUS],
        "totals": {"variants": total_variants, "scored_runs": total_runs},
        "survivors": survivors,
        "vi_rho": vi,
        "registry_rule_recommendation": {
            "rule": "every new strategy/variant must be registered in "
                    "strategy-registry.json BEFORE its first score; "
                    "each scored variant increments registry "
                    "trials.cumulative; promotion requires DSR>=0.95 "
                    "against trials.cumulative at its own T",
            "bar_annualized_sharpe_at_N": {
                str(n): {"T_2800_daily": round(
                    ds.required_sharpe_period(n, 2800)
                    * math.sqrt(252), 3),
                    "T_240_monthly": round(
                        ds.required_sharpe_period(n, 240, )
                        * math.sqrt(12), 3)}
                    for n in N_GRID}},
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(f"wrote {a.out}")
    print(f"totals: {total_variants} variants / {total_runs} runs")
    for s in survivors:
        print(f"  {s['id']:32s} SR={s['sr_ann']:.3f} "
              f"DSR@N1000={s['verdict_at_N1000']['dsr']:.3f} "
              f"clears={s['verdict_at_N1000']['clears']} "
              f"req={s['verdict_at_N1000']['required_sharpe_ann']:.2f}")


if __name__ == "__main__":
    main()
