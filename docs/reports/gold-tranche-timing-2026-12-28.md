# Gold tranche-timing study — YLG spot gold (2026-12-28)

**Card:** OPS-3537 · **Type:** advisory research only · **Prior art:** OPS-3339 SET limit-order study

## Method

- Mark = `XAUUSD × USDTHB × 0.4729` THB per 1 BG (YLGBGUSD is 96.5% gold; 0.4729 troy oz pure per BG). Daily uses `xau_usd_ohlc.csv` + `usd_thb.csv`; hourly uses `gc_f_1h.csv` × `thb_x_1h.csv` on a complete hourly grid. Source note: the card pointed at `~/gold-eval/data`, but that folder only caches DXY/intraday files ending 2026-12-07; the daily XAU/USDTHB OHLC and fresher DXY used here come from the shared lab tier `$DATA_DIR/gold-thb-usd-causality/data`.
- Decision at bar close. A wait-for-`d` tranche buys at the first later bar whose low ≤ ref×(1−d) within `h` bars; if it never touches, it buys at the end-of-window close. `edge_bp` = expected acquisition saving vs buy-now (positive = cheaper).
- Spread treatment: measured YLG round-trip ≈ **0.12% (12bp)** (`docs/kb/gold-trading-ylg.md`). The same spread is paid whenever a tranche is eventually bought and sold, so it **cancels in the buy-now-vs-wait timing comparison**; `edge_bp` is therefore the timing edge net of that common cost. As an absolute hurdle, only edges clearly above ~12bp are likely to survive unmeasured Paotang/app-vs-board friction.
- Regimes: DXY trend = sign of 20d DXY close return; bias = `eval_steps.py` ACCUMULATE/HOLD/DISTRIBUTE gates; dn_h5 = `gold_dip_signal.jsonl` THB-leg trailing-252d score bins (<0.50 / 0.50-0.80 / 0.80-0.90 / >=0.90).
- Caveats: daily low proxy assumes XAU and USDTHB lows coincide (USDTHB daily range is small; hourly FX range is tiny). GC=F carries a common ~+0.4-0.7% futures basis vs YLG spot — it cancels in ratios but makes absolute marks ~basis high. Touch-of-low is optimistic vs queue/last-look; no intraday path beyond bars.

## Daily frontier — 2015-01-02 → 2026-12-24 (n=3013)

Horizons are trading days. `d` = wait-for dip below ref.

### P(mark dips x% within h days)

| offset | 1d | 3d | 5d | 10d | 20d |
|---|---|---|---|---|---|
| 0.5% | 73% | 86% | 89% | 92% | 94% |
| 1% | 40% | 63% | 70% | 79% | 85% |
| 1.5% | 20% | 40% | 50% | 62% | 72% |
| 2% | 10% | 24% | 35% | 49% | 60% |
| 3% | 3% | 9% | 15% | 26% | 38% |

### Expected acquisition edge vs buy-now (bp; + = cheaper)

| offset | 1d | 3d | 5d | 10d | 20d |
|---|---|---|---|---|---|
| 0.5% | +17 | +21 | +21 | +22 | +18 |
| 1% | +14 | +21 | +21 | +23 | +13 |
| 1.5% | +7 | +12 | +11 | +10 | -2 |
| 2% | +2 | +3 | +4 | +0 | -16 |
| 3% | -3 | -7 | -11 | -18 | -43 |

### Median wait when filled

| offset | 1d | 3d | 5d | 10d | 20d |
|---|---|---|---|---|---|
| 0.5% | 1d | 1d | 1d | 1d | 1d |
| 1% | 1d | 1d | 1d | 1d | 2d |
| 1.5% | 1d | 1d | 2d | 2d | 3d |
| 2% | 1d | 2d | 2d | 4d | 5d |
| 3% | 1d | 2d | 3d | 5d | 7d |

## Hourly frontier — recent window (n=17899)

2024-12-09 00:00:00+00:00 → 2026-12-24 18:00:00+00:00. Horizons are clock hours on a complete grid (market-closed hours contribute no lows but count toward the deadline).

### P(mark dips x% within h hours)

| offset | 6h | 12h | 24h | 72h | 120h | 240h |
|---|---|---|---|---|---|---|
| 0.5% | 56% | 68% | 75% | 83% | 87% | 91% |
| 1% | 22% | 33% | 45% | 61% | 68% | 76% |
| 1.5% | 8% | 15% | 25% | 41% | 51% | 61% |
| 2% | 3% | 7% | 14% | 27% | 36% | 47% |
| 3% | 1% | 2% | 5% | 14% | 20% | 31% |

### Expected acquisition edge vs buy-now (bp)

| offset | 6h | 12h | 24h | 72h | 120h | 240h |
|---|---|---|---|---|---|---|
| 0.5% | +15 | +17 | +17 | +16 | +13 | +9 |
| 1% | +9 | +12 | +14 | +16 | +10 | +2 |
| 1.5% | +4 | +6 | +7 | +8 | +1 | -9 |
| 2% | +1 | +2 | +3 | +2 | -7 | -24 |
| 3% | +0 | +0 | -0 | -1 | -9 | -32 |

### Median wait when filled

| offset | 6h | 12h | 24h | 72h | 120h | 240h |
|---|---|---|---|---|---|---|
| 0.5% | 2h | 3h | 3h | 4h | 4h | 4h |
| 1% | 3h | 5h | 7h | 11h | 13h | 17h |
| 1.5% | 3h | 6h | 10h | 18h | 25h | 37h |
| 2% | 4h | 7h | 12h | 25h | 35h | 57h |
| 3% | 4h | 7h | 14h | 33h | 50h | 85h |

### FX-synchronization sensitivity



Primary uses same-bar lows for XAU and USDTHB. If USDTHB does not dip with gold, the shallow-wait edge shrinks; treat it as discipline/risk management rather than large alpha.



Daily, 5 trading-day window (`fill%/edge bp`)

| low proxy | 0.5% | 1% | 2% |
|---|---|---|---|
| same-day lows | 89%/+21bp | 70%/+21bp | 35%/+4bp |
| FX at close | 77%/-2bp | 55%/-7bp | 25%/-13bp |
| one-factor min | 81%/+4bp | 60%/+0bp | 28%/-9bp |



Hourly, 24h window (`fill%/edge bp`)

| low proxy | 0.5% | 1% |
|---|---|---|
| same-hour lows | 75%/+17bp | 45%/+14bp |
| FX at hour close | 67%/+8bp | 37%/+6bp |



Hourly, 120h≈5d window (`fill%/edge bp`)

| low proxy | 0.5% | 1% |
|---|---|---|
| same-hour lows | 87%/+13bp | 68%/+10bp |
| FX at hour close | 82%/+1bp | 62%/-4bp |



Deep -2%/-3% rungs remain unattractive in every variant; prefer -0.5%/-1% with short deadlines, and only size them as tranches you are happy to own at the end-of-window fallback price.

## Regime splits

Cell = `fill% / edge bp / med wait`. Marginal splits only (not joint regimes).

### Daily, 5 trading-day wait window

| regime | 0.5% | 1% | 2% |
|---|---|---|---|
| dxy_trend=down | 89% / +20bp / 1d | 71% / +24bp / 1d | 35% / +6bp / 2d |
| dxy_trend=up | 89% / +21bp / 1d | 69% / +18bp / 1d | 34% / +1bp / 2d |
| bias=ACCUMULATE | 86% / +20bp / 1d | 64% / +17bp / 1d | 32% / +4bp / 3d |
| bias=HOLD | 89% / +20bp / 1d | 71% / +21bp / 1d | 35% / +2bp / 2d |
| bias=DISTRIBUTE | 97% / +41bp / 1d | 80% / +40bp / 1d | 58% / +38bp / 2d |
| dn_bin=<0.50 | 86% / +18bp / 1d | 65% / +16bp / 1d | 30% / -2bp / 3d |
| dn_bin=0.50-0.80 | 92% / +26bp / 1d | 76% / +29bp / 1d | 38% / +8bp / 2d |
| dn_bin=0.80-0.90 | 89% / +12bp / 1d | 72% / -0bp / 1d | 43% / -11bp / 2d |
| dn_bin=>=0.90 | 93% / +26bp / 1d | 79% / +41bp / 1d | 43% / +24bp / 2d |

### Hourly, 24h wait window

| regime | 0.5% | 1% | 2% |
|---|---|---|---|
| dxy_trend=down | 75% / +18bp / 3h | 44% / +14bp / 7h | 10% / -4bp / 10.5h |
| dxy_trend=up | 76% / +18bp / 3h | 47% / +16bp / 7h | 18% / +11bp / 12h |
| bias=ACCUMULATE | 81% / +30bp / 3h | 49% / +31bp / 8h | 13% / +19bp / 13h |
| bias=HOLD | 74% / +16bp / 3h | 44% / +12bp / 7h | 14% / +1bp / 12h |
| bias=DISTRIBUTE | 83% / +21bp / 2h | 60% / +21bp / 5h | 26% / +11bp / 8h |
| dn_bin=<0.50 | 72% / +19bp / 3h | 40% / +15bp / 7h | 10% / +1bp / 10h |
| dn_bin=0.50-0.80 | 76% / +20bp / 3h | 49% / +22bp / 7h | 14% / +9bp / 12h |
| dn_bin=0.80-0.90 | 75% / +9bp / 3h | 46% / +2bp / 7h | 18% / -5bp / 13h |
| dn_bin=>=0.90 | 81% / +21bp / 2h | 52% / +17bp / 5h | 18% / +6bp / 10h |

Full grids for every horizon/offset/regime are in `gold-tranche-timing-2026-12-28.json`.

## Candidate tranche plans (daily overall edge)

| plan | buy-now weight | expected edge bp |
|---|---|---|
| all_now | 100% | +0.0 |
| pilot_40/30/30 | 40% | +12.5 |
| shallow_50/25/25 | 50% | +10.4 |
| value_20/40/40 | 20% | +8.5 |
| deep_only_50 | 50% | +0.1 |

## Current read (for the 5BG pilot)

- Latest complete daily regime (2026-12-24 00:00:00): bias=ACCUMULATE, DXY trend=up (20d 0.0230539156155245), dn_h5 bin=0.50-0.80 (score 0.5515873015873016).
- Live dip signal through 2026-12-27: dn_h5 score **0.42857142857142855**, ret5 **-0.013864296637546425**, fired **False** (newer than the price marks above).
- Market snapshot from state: XAU 3644.4 , USDTHB 34.02 , THB/BG 58631.0 .

Suggested 5 BG pilot (advisory): **2.0 BG now**, **1.5 BG** tranche if mark ≤ -0.5% within 3d else buy at day-3 close, **1.5 BG** tranche if mark ≤ -1.0% within 5d else buy at day-5 close. Trigger marks on ~58,631 THB/BG: -0.5% ≈ 58,338, -1% ≈ 58,045, -2% ≈ 57,458. Expected edge vs all-now is ≈ +12.5bp on the primary same-day-low proxy but only ~breakeven under the FX-at-close sensitivity — size as discipline/risk management, not alpha. Avoid -2%/-3% as primary rungs; keep a small -2% tranche only when dn_h5 is top-decile or bias=DISTRIBUTE (see regime table).
