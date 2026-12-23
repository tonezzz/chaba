# Global index/macro bars — hypothesis studies (OPS-2426)

Generated: 2026-12-14 17:06:09.380918

## Ingest

Daily bars (~16y, 2010-12 -> 2026-12) for us_spx, us_dji, us_ixic, us_rut, us_vix, dxy, us10y via `live/fetch_global_indexes.py` (stooq CSV w/ PoW solver -> Yahoo chart fallback; stooq is bot-walled as of 2026-12-14). Refresh job `global-index-bars` declared in ssot.jobs.yml (tony_dell, daily 06:40).

## H-A — US -> SET lead-lag

Window 2010-12-16 -> 2026-12-11, n=3892 SET sessions.

| slice | n | pearson | hit-rate | P(up|SPX up) | P(dn|SPX dn) |
|---|---|---|---|---|---|
| all | 3892 | 0.2601 | 0.5768 | 0.5916 | 0.5586 |
| set_above200d | 2216 | 0.2494 | 0.5812 | 0.6255 | 0.5234 |
| set_below200d | 1676 | 0.2655 | 0.571 | 0.5441 | 0.6018 |
| set_above126d | 2196 | 0.2385 | 0.5842 | 0.6355 | 0.5178 |
| set_below126d | 1696 | 0.2701 | 0.5672 | 0.5319 | 0.6081 |
| vix_prev_lt20 | 2849 | 0.2193 | 0.5714 | 0.5839 | 0.5535 |
| vix_prev_ge20 | 1043 | 0.298 | 0.5916 | 0.6191 | 0.5689 |
| same_day_ref | 3760 | 0.2599 | 0.5766 | 0.5917 | 0.5582 |

**Verdict:** real but modest global-beta lead-lag — prior US session correlates 0.26 with the next SET session (~7% of variance; sign hit-rate 57.7% vs 50% base). Asymmetric: SPX-down days carry more SET downside (-19bp mean vs +18bp up), and the link strengthens when VIX>=20 (pearson 0.30) and when SET is below its 200d (downside hit 60.2%). Tradable timing is limited — the predictor is one session stale and the edge is a few bp; candidate as a risk-overlay/confirmation input for the sector ledger + VI refresh (paper variant), not a standalone signal.


## H-B — global regime on sector mom12

Window 2007-01-01 -> 2026-12-11, n=239 monthly sorts (fine=sector, mom12, tercile spread).

| gate | n_months | ann% | t |
|---|---|---|---|
| baseline (all) | 239 | 7.72 | 1.93 |
| SET-6m up (OPS-2369) | 137 | 17.4 | 3.84 |
| SET-6m down | 102 | -5.29 | -0.76 |
| spx_mom6_pos | 147 | 10.43 | 2.05 |
| spx_mom6_neg | 39 | 1.17 | 0.1 |
| vix_lt20 | 193 | 9.41 | 2.44 |
| vix_ge20 | 46 | 0.6 | 0.05 |
| spx_up_AND_vix_calm | 130 | 11.83 | 2.4 |
| spx_up_AND_vix_hi | 17 | -0.31 | -0.01 |
| spx_dn_AND_vix_calm | 11 | -0.79 | -0.06 |
| spx_dn_AND_vix_hi | 28 | 1.94 | 0.12 |
| SETxSPX set_up__spx_up | 95 | 21.78 | 3.78 |
| SETxSPX set_up__spx_dn | 8 | 12.85 | 1.05 |
| SETxSPX set_dn__spx_up | 52 | -10.31 | -1.13 |
| SETxSPX set_dn__spx_dn | 31 | -1.84 | -0.12 |

Full per-cell stats (n_months, mean_mo_pct, hit_rate, t_stat, per-year sums) in the .json.

**Verdict:** SET-6m trend remains the dominant gate (OPS-2369 replicated exactly: +17.4%/-5.3%/yr). Global regimes refine at the margin — VIX>=20 collapses the spread to ~0 (n=46), and within SET-up months SPX-6m-up is the best cell (+21.8%/yr, n=95, t=3.78) — but SPX-6m alone is weaker than the SET gate and the SET-down cells stay negative under every global regime. Global regime = candidate overlay for a paper-ledger variant, not a replacement gate. Multiple-testing caution: 3 hypotheses, small cells (n as low as 8) — treat cell differences as suggestive, not proven.

## H-C — macro context for gold lab

Common daily window 2014-11-10 -> 2026-12-11, n=3036.

XAU daily-return correlations:

- usd_thb: -0.4123
- usd_eur: -0.2844
- xag: 0.7541
- dxy: -0.3605
- us_vix: -0.0192
- us10y: -0.1964
- us_spx: 0.0904

OLS R² (xau_ret ~ ...):

| spec | n | R² |
|---|---|---|
| usd_thb_only | 3036 | 0.17002 |
| usd_thb_plus_dxy | 3036 | 0.20471 |
| usd_thb_plus_dxy_vix_us10y | 3036 | 0.22007 |
| usd_thb_plus_dxy_vix_us10y_spx | 3036 | 0.22523 |
| dxy_only | 3036 | 0.12996 |
| all_macro | 3036 | 0.23399 |

Betas in .json `ols_xau.*.betas`.

**Verdict:** DXY is a real additional correlate — adding it to the lab's USD/THB leg lifts daily XAU-return R² from 0.170 to 0.205 (+3.5pp; dxy-only R²=0.130, beta -0.90). VIX adds ~nothing (corr -0.02, beta ~0), US10Y marginal (-0.05 beta), SPX weak (+0.09 corr). Candidate: add DXY as a feature/correlate in a gold-lab paper variant — separate card to wire. Daily-return R² is modest; this is context, not a tradable signal.