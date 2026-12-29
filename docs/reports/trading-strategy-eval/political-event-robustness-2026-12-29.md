# SET Political Event Drift — Robustness & Tradability Audit (2026-12-29)

**Verdict:** `MARGINAL` — Directionally non-zero post-event drift, but thin-n (<=24 events), cluster/era sensitivity, or weak causal placebo p-value blocks promotion to tradeable rule.

- Raw events: **24** · After `<30d` cluster dedup: **18** · RT cost: **30 bps**
- SET index window: `1975-04-30` → `2026-12-28` · Anchor-shift placebo: `B=2000` (`±21td` exclusion)

## 1. Baseline & Causal Windows (All vs `<30d` Dedup)

| Cohort | Window | n | Mean | Median | Hit | t-stat | Placebo Mean | p (2-sided) |
|---|---|---|---|---|---|---|---|---|
| `all` | `m1p1` | 24 | **+0.29%** | +0.32% | 58% | 0.66 | +0.05% | 0.4953 |
| `dedup30d` | `m1p1` | 18 | **+0.40%** | +0.32% | 61% | 0.75 | +0.07% | 0.3948 |
| `all` | `m1p5` | 24 | **+1.10%** | +0.88% | 62% | 1.84 | +0.18% | 0.1659 |
| `dedup30d` | `m1p5` | 18 | **+1.03%** | +0.83% | 56% | 1.49 | +0.16% | 0.2564 |
| `all` | `m1p21` | 24 | **+4.03%** | +3.52% | 75% | 3.37 | +0.78% | 0.0305 |
| `dedup30d` | `m1p21` | 18 | **+3.51%** | +2.58% | 72% | 2.36 | +0.77% | 0.0850 |
| `all` | `E_t0_close_0p21_gross` | 24 | **+3.74%** | +3.96% | 79% | 3.14 | +0.73% | 0.0360 |
| `dedup30d` | `E_t0_close_0p21_gross` | 18 | **+2.89%** | +2.57% | 72% | 1.93 | +0.69% | 0.1384 |
| `all` | `E_t0_close_0p21_net30` | 24 | **+3.44%** | +3.65% | 79% | 2.89 | — | — |
| `dedup30d` | `E_t0_close_0p21_net30` | 18 | **+2.59%** | +2.27% | 72% | 1.73 | — | — |
| `all` | `E_t1_open_1p21_gross` | 24 | **+3.57%** | +3.21% | 75% | 3.25 | +0.58% | 0.0380 |
| `dedup30d` | `E_t1_open_1p21_gross` | 18 | **+2.78%** | +2.58% | 67% | 2.05 | +0.58% | 0.1324 |
| `all` | `E_t1_open_1p21_net30` | 24 | **+3.27%** | +2.91% | 75% | 2.98 | — | — |
| `dedup30d` | `E_t1_open_1p21_net30` | 18 | **+2.48%** | +2.28% | 67% | 1.83 | — | — |

## 2. Subtype Split

| Subtype / Group | n | `[-1,+21]` gross | `[0,+21]` net 30bps | `[+1,+21]` open net 30bps | Placebo `[0,+21]` p (2s) |
|---|---|---|---|---|---|
| `coup` | 2 | +3.35% (med +3.35%) | **+3.21%** (t=3.55, hit=100%) | +4.31% (t=2.23) | 0.4428 |
| `court_ruling` | 6 | +8.62% (med +7.18%) | **+8.44%** (t=3.39, hit=100%) | +7.68% (t=4.01) | 0.0120 |
| `crisis` | 5 | +3.39% (med +0.63%) | **+3.80%** (t=1.77, hit=80%) | +3.44% (t=1.63) | 0.2189 |
| `election` | 7 | +1.99% (med +1.27%) | **+0.05%** (t=0.03, hit=71%) | -0.09% (t=-0.05) | 0.9095 |
| `pm_change` | 4 | +1.81% (med +1.01%) | **+1.54%** (t=0.49, hit=50%) | +1.83% (t=0.64) | 0.5932 |
| `crisis+court_ruling` | 11 | +6.25% (med +4.82%) | **+6.33%** (t=3.62, hit=91%) | +5.75% (t=3.83) | 0.0115 |
| `electoral(election)` | 7 | +1.99% (med +1.27%) | **+0.05%** (t=0.03, hit=71%) | -0.09% (t=-0.05) | 0.9060 |
| `election+pm_change` | 11 | +1.93% (med +1.27%) | **+0.59%** (t=0.38, hit=64%) | +0.61% (t=0.39) | 0.7026 |

## 3. Era Split (`2005–2015` vs `2016–2026`)

| Cohort | Era | n | `[-1,+21]` gross | `[0,+21]` net 30bps | `[+1,+21]` open net 30bps |
|---|---|---|---|---|---|
| `all` | `2005-2015` | 11 | +3.84% | **+2.83%** (t=1.32) | +2.81% (t=1.51) |
| `dedup30d` | `2005-2015` | 9 | +3.65% | **+2.57%** (t=0.97) | +2.39% (t=1.06) |
| `all` | `2016-2026` | 13 | +4.18% | **+3.95%** (t=3.0) | +3.67% (t=2.74) |
| `dedup30d` | `2016-2026` | 9 | +3.37% | **+2.61%** (t=1.63) | +2.57% (t=1.56) |

## 4. Event-Level Table

| Date | t0 | Subtype | Kept | `[-1,+1]` | `[-1,+21]` | `[0,+21]` net | `[+1,+21]` net | Title |
|---|---|---|---|---|---|---|---|---|
| 2005-02-06 | 2005-02-07 | `election` | Y | +1.71% | +0.48% | -0.74% | -0.98% | general election 2005 (TRT/Thaksin landslide) |
| 2006-09-19 | 2006-09-19 | `coup` | Y | -1.89% | +2.12% | +2.31% | +2.38% | coup d'etat (SET closed ~3 weeks) |
| 2007-12-23 | 2007-12-25 | `election` | Y | +3.39% | -6.62% | -10.21% | -10.55% | general election 2007 (pro-military PPP) |
| 2008-12-02 | 2008-12-02 | `court_ruling` | Y | +0.51% | +18.43% | +19.23% | +14.67% | Constitutional Court dissolves PPP |
| 2010-05-19 | 2010-05-19 | `crisis` | Y | -2.08% | +5.79% | +4.74% | +5.52% | red-shirt crackdown final dispersal |
| 2011-07-03 | 2011-07-04 | `election` | Y | +4.14% | +8.83% | +3.66% | +3.19% | general election 2011 (Puea Thai/Yingluck) |
| 2011-08-05 | 2011-08-05 | `pm_change` | Y | -4.08% | -6.09% | -3.76% | -1.81% | Yingluck elected PM |
| 2014-02-02 | 2014-02-03 | `election` | Y | +0.20% | +6.07% | +4.25% | +5.19% | general election 2014 (held; later nullified) |
| 2014-05-07 | 2014-05-07 | `court_ruling` | Y | -1.78% | +3.85% | +3.65% | +3.89% | Constitutional Court dissolves Puea Thai Party |
| 2014-05-21 | 2014-05-21 | `court_ruling` | N | +0.75% | +4.82% | +3.90% | +3.17% | election result nullified by Constitutional Court |
| 2014-05-22 | 2014-05-22 | `coup` | N | -0.43% | +4.59% | +4.12% | +6.24% | coup d'etat (NCPO) |
| 2019-03-24 | 2019-03-25 | `election` | Y | -0.85% | +1.27% | +2.24% | +2.17% | general election 2019 (pro-military BPP) |
| 2023-05-14 | 2023-05-15 | `election` | Y | -1.38% | -0.01% | +0.98% | +1.00% | general election 2023 (MFP vote win; Pheu Thai-led gov) |
| 2023-08-22 | 2023-08-22 | `pm_change` | Y | +1.52% | -1.18% | -2.74% | -3.03% | Srettha elected PM |
| 2024-08-07 | 2024-08-07 | `court_ruling` | Y | +1.75% | +12.06% | +10.32% | +10.58% | Constitutional Court dissolves Move Forward Party |
| 2024-08-14 | 2024-08-14 | `court_ruling` | N | -0.61% | +9.54% | +9.67% | +9.74% | Srettha removed by Constitutional Court |
| 2024-08-16 | 2024-08-16 | `pm_change` | N | +2.60% | +11.30% | +9.87% | +9.63% | Paetongtarn elected PM |
| 2025-03-26 | 2025-03-26 | `crisis` | Y | +0.25% | -1.17% | -1.92% | -1.91% | Paetongtarn survives no-confidence vote |
| 2025-07-03 | 2025-07-03 | `crisis` | Y | +0.38% | +11.77% | +10.32% | +10.31% | Paetongtarn suspended; acting PMs |
| 2025-08-29 | 2025-08-29 | `court_ruling` | Y | -0.45% | +3.04% | +3.86% | +4.00% | Paetongtarn dismissed by Constitutional Court |
| 2025-09-07 | 2025-09-08 | `pm_change` | N | +0.89% | +3.20% | +2.79% | +2.53% | Anutin approved PM |
| 2025-12-12 | 2025-12-12 | `crisis` | Y | +1.58% | +0.63% | +0.28% | +0.63% | House of Representatives dissolved |
| 2026-02-08 | 2026-02-09 | `election` | Y | +4.17% | +3.94% | +0.16% | -0.65% | snap general election 2026 + constitution referendum |
| 2026-03-04 | 2026-03-04 | `crisis` | N | -3.36% | -0.05% | +5.56% | +2.64% | EC certifies election results |
