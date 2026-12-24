# VI mid-cap component saturation diagnosis (2026-12-25)

Card `vi-score-recalibrate-phase-0-absolute-sc-e87e5a`. Offline diagnosis for spec step (1): which Phase-0 absolute-score components saturate for smaller asset bases. Source: committed midcap150 backtest obs (`vi-backtest-midcap150-2026-12-14.json`), rescored with the REAL `vi-score.score()` v1 via `vi-paper-replay.build_m` — same path as the committed replay, minus the host-local insider snapshot (ins_s=0.3 neutral; see JSON `owner_note`).

Universe tiers by siamchart turnover rank (core80 = rank<=80, mid70 = 81-150).

## core80 — n=1378 obs / 78 syms

- abs score mean 51.4412 (p10 29.8155, p90 72.51)
- gate pass (score>=60 & MOS): 0.066; gated fwd_3 mean 0.0501

| component | mean | p10 | p90 | frac>=0.95 | frac<=0.05 |
|---|---|---|---|---|---|
| profitability | 0.429 | 0.1446 | 0.7981 | 0.0247 | 0.0015 |
| earnings_consistency | 0.5372 | 0.2 | 0.94 | 0.0776 | 0.0058 |
| balance_sheet | 0.4433 | 0.1346 | 0.8833 | 0.0711 | 0.0029 |
| moat_proxies | 0.543 | 0.2425 | 0.7673 | 0.0 | 0.0 |
| owner_alignment | 0.5716 | 0.185 | 0.635 | 0.0 | 0.0 |
| valuation | 0.6038 | 0.1411 | 0.9935 | 0.1466 | 0.0196 |

| subscore | mean | frac==1.0-ish (>=0.95) | frac<=0.05 |
|---|---|---|---|
| roe_s | 0.4745 | 0.1176 | 0.1321 |
| roic_s | 0.3234 | 0.0914 | 0.3084 |
| opmargin_stab_s | 0.4737 | 0.0189 | 0.0116 |
| consistency | 0.5372 | 0.0776 | 0.0058 |
| lev_s | 0.3484 | 0.1923 | 0.41 |
| cov_s | 0.5509 | 0.3476 | 0.119 |
| fcf_s | 0.4749 | 0.2141 | 0.0348 |
| capex_term | 0.7596 | 0.6089 | 0.1626 |
| has_rd_term | 0.4078 | 0.0131 | 0.0 |
| ins_s | 0.3 | 0.0 | 0.0 |
| div_s | 0.8592 | 0.8244 | 0.106 |
| yld_s | 0.6313 | 0.2961 | 0.0704 |
| pe_s | 0.5237 | 0.2866 | 0.254 |
| pb_s | 0.6291 | 0.4187 | 0.2337 |

within-tier Spearman vs fwd_3: abs_score=0.173432422901771, rank_score=0.1340194372269234, abs_profitability=0.01823909428918216, abs_earnings_consistency=0.18631945514115858, abs_balance_sheet=0.07842288794321274, abs_moat_proxies=0.03259133683103857, abs_owner_alignment=0.11897340366320326, abs_valuation=0.18716299540273806, rank_profitability=0.002258782754536957, rank_earnings_consistency=0.03676015212851108, rank_balance_sheet=0.09297918105336066, rank_moat_proxies=-0.001321235323694907, rank_owner_alignment=0.1529993111325854, rank_valuation=0.1383100902041108

## mid70 — n=1170 obs / 67 syms

- abs score mean 54.9491 (p10 31.3701, p90 77.3542)
- gate pass (score>=60 & MOS): 0.0709; gated fwd_3 mean -0.0066

| component | mean | p10 | p90 | frac>=0.95 | frac<=0.05 |
|---|---|---|---|---|---|
| profitability | 0.5323 | 0.1402 | 0.881 | 0.0427 | 0.0034 |
| earnings_consistency | 0.5264 | 0.2 | 0.94 | 0.0726 | 0.0137 |
| balance_sheet | 0.5557 | 0.1533 | 0.93 | 0.0897 | 0.0068 |
| moat_proxies | 0.5494 | 0.3169 | 0.7895 | 0.0 | 0.0 |
| owner_alignment | 0.5194 | 0.185 | 0.635 | 0.0 | 0.0 |
| valuation | 0.5929 | 0.1112 | 0.9759 | 0.1333 | 0.0504 |

| subscore | mean | frac==1.0-ish (>=0.95) | frac<=0.05 |
|---|---|---|---|
| roe_s | 0.5764 | 0.2479 | 0.106 |
| roic_s | 0.477 | 0.1932 | 0.1658 |
| opmargin_stab_s | 0.5192 | 0.0333 | 0.0 |
| consistency | 0.5264 | 0.0726 | 0.0137 |
| lev_s | 0.5738 | 0.4128 | 0.2513 |
| cov_s | 0.6838 | 0.5197 | 0.0803 |
| fcf_s | 0.4433 | 0.1701 | 0.0393 |
| capex_term | 0.7194 | 0.5872 | 0.1744 |
| has_rd_term | 0.4 | 0.0 | 0.0 |
| ins_s | 0.3 | 0.0 | 0.0 |
| div_s | 0.7432 | 0.6915 | 0.2051 |
| yld_s | 0.6211 | 0.288 | 0.0684 |
| pe_s | 0.5557 | 0.2889 | 0.2479 |
| pb_s | 0.5739 | 0.3641 | 0.2812 |

within-tier Spearman vs fwd_3: abs_score=0.10327825439842767, rank_score=0.0482664935621057, abs_profitability=-0.02044090723336235, abs_earnings_consistency=0.12986247852881302, abs_balance_sheet=0.01656983074370784, abs_moat_proxies=0.10475242684642344, abs_owner_alignment=0.0878468136969464, abs_valuation=0.13242913016536376, rank_profitability=-0.01080733170275867, rank_earnings_consistency=0.0020037856014390575, rank_balance_sheet=-0.013093597888680433, rank_moat_proxies=0.023783067045946, rank_owner_alignment=0.10011658965228748, rank_valuation=0.08712273392656865

## Pooled Spearman(component, mktcap)

| component | rho |
|---|---|
| profitability | -0.08929485311604492 |
| earnings_consistency | 0.009138748739914066 |
| balance_sheet | -0.16006979936886423 |
| moat_proxies | -0.05926567654762403 |
| owner_alignment | 0.22248515835329657 |
| valuation | -0.04062942753354407 |

| subscore | rho |
|---|---|
| roe_s | -0.003069178685388569 |
| roic_s | -0.16832909370547622 |
| lev_s | -0.21633772401399146 |
| cov_s | -0.10316254904172052 |
| fcf_s | 0.03516040249239176 |
| capex_term | -0.04213304331018239 |
| yld_s | 0.017756873626795497 |
| pe_s | -0.11047598779610616 |
| pb_s | -0.08759672919215271 |
| div_s | 0.22248515835329657 |

## Findings (auto-generated)

- abs score mean: core 51.4412 vs mid 54.9491; gate pass 0.066 vs 0.0709 (neutral-owner approx of the audit's 8.8%/9.1%)
- tier gaps (mid - core component means): profitability +0.103, earnings_consistency -0.011, balance_sheet +0.112, moat_proxies +0.006, owner_alignment -0.052, valuation -0.011
- ceiling-rate gaps (frac>=0.95, mid - core): lev_s +0.221, cov_s +0.172, roe_s +0.130, roic_s +0.102, pe_s +0.002, yld_s -0.008
- within-tier IC vs fwd_3 — mid70 abs_score 0.10327825439842767, rank_score 0.0482664935621057; core80 abs_score 0.173432422901771

See the JSON for full distributions. Verdict: see docs/ssot/jobs/analysis/2026-12-25-vi-midcap-saturation.yml — expansion stays closed (wontfix).
