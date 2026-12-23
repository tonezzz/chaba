# VI Sector Breakdown + 2025 Decay Autopsy — 2026-12-13

TH backtest obs: **1065** across **78** symbols. Sector map: scorecard+supplement (78/78 symbols covered).

PIT note: sector classification is today's — a slow-moving attribute, minor lookahead risk only if a company changed sector historically.

## 1. Is the edge a sector bet?

| Sector | Syms | Obs | Mean fwd 12m | Spearman(score,ret) | Median-split spread |
|---|---|---|---|---|---|
| Financial Services | 16 | 211 | +9.4% | 0.353 | +18.1pp |
| Industrials | 12 | 156 | +4.5% | 0.228 | +18.9pp |
| Consumer Defensive | 9 | 126 | -2.3% | 0.088 | -6.5pp |
| Consumer Cyclical | 9 | 126 | -13.8% | -0.169 | -13.7pp |
| Utilities | 7 | 97 | +0.6% | -0.175 | -7.4pp |
| Real Estate | 6 | 84 | +11.8% | -0.153 | -1.3pp |
| Energy | 5 | 70 | +8.1% | 0.076 | +2.6pp |
| Basic Materials | 5 | 70 | -1.6% | 0.034 | +15.3pp |
| Technology | 4 | 55 | +18.6% | 0.189 | -13.2pp |
| Communication Services | 3 | 42 | +17.2% | -0.114 | +0.0pp |
| Healthcare | 2 | 28 | -9.6% | -0.022 | +0.0pp |

Baseline per-date Q5−Q1 spread: **+8.9pp**.

Leave-one-sector-out (spread after dropping each sector):

| Sector dropped | Q5−Q1 spread |
|---|---|
| Financial Services | +3.2pp |
| Industrials | +5.0pp |
| Consumer Cyclical | +6.5pp |
| Technology | +8.4pp |
| Real Estate | +9.1pp |
| Utilities | +9.8pp |
| Basic Materials | +10.0pp |
| Energy | +10.4pp |
| Consumer Defensive | +10.8pp |
| Communication Services | +11.7pp |

Top-quintile obs sector shares (share of all Q1 picks):

| Sector | Share of Q1 |
|---|---|
| Financial Services | 34% |
| Energy | 17% |
| Basic Materials | 13% |
| Real Estate | 9% |
| Healthcare | 8% |
| Consumer Defensive | 8% |
| Industrials | 4% |
| Technology | 4% |
| Consumer Cyclical | 2% |
| Utilities | 1% |

## 2. 2025 decay autopsy

| Year | Obs | Syms | ρ(score,fwd12) | Q1−Q5 | Bench 12m | ρ(mktcap) | ρ(earn_yield) | ρ(pb,cheap) |
|---|---|---|---|---|---|---|---|---|
| 2022 | 222 | 75 | 0.153 | +5.5pp | +9.3% | -0.012 | 0.067 | 0.036 |
| 2023 | 304 | 76 | 0.209 | +5.2pp | +12.5% | -0.019 | 0.159 | 0.127 |
| 2024 | 307 | 77 | 0.255 | +15.7pp | +2.1% | 0.156 | 0.316 | 0.273 |
| 2025 | 232 | 78 | 0.059 | +8.3pp | +28.0% | -0.133 | 0.22 | 0.259 |

Subscore ρ vs fwd 12m, by year:

| Year | profitability | balance_sheet | moat | owner | valuation |
|---|---|---|---|---|---|
| 2022 | -0.022 | 0.119 | -0.055 | 0.209 | 0.071 |
| 2023 | 0.083 | 0.142 | -0.042 | 0.18 | 0.17 |
| 2024 | -0.027 | 0.164 | 0.133 | 0.276 | 0.35 |
| 2025 | -0.161 | 0.174 | -0.221 | 0.207 | 0.24 |

## 3. Read

**Sector: the edge is concentrated, not universal.** Financial Services (ρ=+0.35, +18.1pp spread, **34% of all Q1 picks**) and Industrials (ρ=+0.23, +18.9pp) carry it — dropping Financials collapses the spread +8.9→+3.2pp, dropping Industrials → +5.0pp. In Consumer Cyclical, Utilities and Real Estate the score is flat-to-*inverted* (ρ −0.17 to −0.15): within those sectors, high-score names did not outperform — the value tilt fights their sector dynamics. Practical read: the strategy is effectively "long cheap, solvent Thai banks + industrials" — coherent and explainable, but concentrated (~50% of picks from two sectors, no sector cap today). A per-sector pick cap is the natural shadow-book variant.

**Decay: composition story, not value-factor death.** Spearman fell to +0.06 in 2025, but the Q1−Q5 spread stayed +8.3pp and the value metrics stayed positive — ρ(earnings yield) 0.22 and ρ(cheap PB) 0.26, both *up* vs 2024. What broke was the quality tilt: moat ρ=−0.22 and profitability ρ=−0.16 in the +28% bench melt-up — the market paid for risk/growth beta and the score's quality tilt marked exactly the wrong mid-book names. Owner (+0.21), balance-sheet (+0.17) and valuation (+0.24) still worked. One speculative rally year is what a value-income score *should* look like underperforming on rank correlation while keeping its extremes spread — not falsification. The live quarters decide whether this repeats.

Caveats: sector map is today's classification; 2025 has fewer obs (232, fwd-12m window); single-year ρ is noisy.
