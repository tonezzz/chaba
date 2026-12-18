# Signal-geometry program — ledger — 2026-12-19

Parent card: `edge-exhaust-signal-geometry` (OPS-2573, program
`edge-exhaust-signal-geometry`). Tony directive 2026-12-15: expand the
edge search beyond 1-D price rules into frequency domain and 2D/3D+
state-space analysis. This is the living ledger for the program: every
child screen, its verdict, the survivors, and the cards carrying the
remaining gate work.

Gate order (per parent spec, identical to edge-exhaust):
**screen → clustered_edge inference → PIT universe → costs →
tournament.** Honest prior (Tony): most children yield
features/regime overlays, not standalone signals — that is still useful
(the MTF overlay proved regime conditioning matters for gold). The
program's result below matches that prior almost exactly.

Machine-readable sources: the per-study reports in this directory,
`experiments/trading-strategy-eval/strategy-registry.json`
(`trials.cumulative_scored_variants = 1,119`, census 2026-12-15:
2,763 variants / 4,686 runs), and card comms on the board.

## 1. Child scoreboard

The spec named four children; seven screens actually ran (three extra
children were carded the same day). All are `done`.

| child card | ref | screen | verdict |
|---|---|---|---|
| `signal-geom-spectral-screen` | MED-2574 | wavelet/EMD multiscale bands {2-4d..64d+} → fwd returns 1/5/20/63d | **0/672 causal cells survive** FDR+cost+IS/OOS. Bands = regime-feature only (band energy → \|ret\| h≤5d on equity complex, IS/OOS-consistent); 64d+ dead; direction leg dead. Real finding: zero-phase DWT manufactures lookahead t-stats — causal band-pass is the honest check (`spectral-screen-2026-12-15.md`) |
| `signal-geom-determinism-screen` | MED-2575 | perm-entropy + RQA DET/LAM/L + VG-Hurst, W=126/252 step 5d | **det PASS on MAI returns** — ret63 IC +0.21/+0.22 (t≈3), all mtf regimes, quintile spread +6–8%, beats mtf_score benchmark on returns. vg_h/vg_deg PASS-leaning MAI+SET. pe WEAK MAI-only (saturated). Elsewhere features are vol legs, not return signals (`determinism-screen-2026-12-15.md`) |
| `signal-geom-tda-pilot` | OPS-2576 | Takens embed + VR persistent homology crash early-warning | **documented negative** — no consistent pre-onset warning; best cell embedding-fragile, FAR 1.5–3× vol baseline; threshold sweep kills survivors; during-drawdown detection ≠ early warning (`tda-pilot-2026-12-18.md`) |
| `signal-geom-cross-recurrence` | OPS-1714 | CRQA lead-lag between asset pairs | **armed 2026-12-19** (this dispatch) — the named child that was never carded; nonlinear complement to the TE screen |
| `signal-geom-causality` (extra) | OPS-2577 | transfer entropy + wavelet coherence/coherence phase, 6 nodes × 8 lags × 3 horizons | card hypotheses **refuted**: THB does not lead goldTHB, DXY does not lead XAU (both coincident). Survivor: global→Thai next-day channel — dxy→thb TE=0.034, xau→thb .025, dxy→mai .015, all [0,1]-cell, ≤0.034 bits = feature/regime input, not a book (`causality-screen-2026-12-15.md`) |
| `signal-geom-ordinal-grammar` (extra) | OPS-2578 | SAX/n-gram market states → Markov transitions, 4,809 cells | rv20 vol states PASS (quiet→−17..−33% rel vol, whipsaw→+vol — vol clustering as vocabulary) on SET/MAI/DXY; **MAI downside-ordinal patterns PASS-leaning return signal** ('100','011','001','020','010','110' → −0.3..−2.9%/event); SET/DXY/XAU returns FAIL; Markov letter-level FAIL (`ordinal-grammar-2026-12-15.md`) |
| `signal-geom-intraday` (extra) | OPS-2579 | 1h archive: hour-of-day seasonality + vol signature + ON/ID decomposition | SET ICT hour-10 bar reliably negative (−4..−6.5bp, t−2..−3 across indexes+pooled) but ~8–11bp gross vs 30bp RT = **sub-cost, conditioning not signal**; vol signature = cheap data-quality canary; overnight anomaly is stock-level (82% breadth) (`intraday-structure-2026-12-15.md`) |
| `signal-geom-lyapunov` (extra) | OPS-2580 | Rosenstein λ + GP correlation dimension, 500d rolling, phase-randomized surrogates | **NULL** — returns consistent with stochastic + weak vol clustering; no deterministic-chaos predictability horizon; kills the strange-attractor direction cheaply (`lyapunov-2026-12-15.md`) |

## 2. Gate-advance cards (where survivors sit now)

| card | ref | gate stage | status |
|---|---|---|---|
| `edge-exhaust-mai-ordinal-basket` | OPS-2622 | gates 1–3 (PIT basket + costs) for ordinal MAI phenomena | **done** — '100'→FLAT-20d **survives-basket** (+237.5% gross / +182.1% SR0.80 @1x / +135.8% SR0.67 @2x vs always-long +7.6%/SR0.13); '2'-run LONG **cost-dead**. Caveat: in-sample same-regime transfer, crisis-alpha concentrated (`mai-ordinal-basket-2026-12-15.md`) |
| `edge-exhaust-mai-ord100-paper` | OPS-1717 | gate 5 (register + forward paper) for ord100-flat | **armed 2026-12-19** — JOB card: registry entry `mai-ord100-flat` status=candidate + daily paper ledger + ssot.jobs.yml install evidence |
| `signal-geom-mai-det-basket` | OPS-1715 | gates 1–3 for det/vg_h/pe MAI return features | **armed 2026-12-19** — same basket machinery as OPS-2622; benchmarks include ord100-flat |
| `signal-geom-regime-overlay` | OPS-1716 | overlay integration for all feature/regime survivors | **armed 2026-12-19** — spectral band energy, det/vg vol legs, ordinal rv20 states, TE global→Thai channel tested as conditioning on sector-mom12 / MAI dual-mom / gold MTF / vi-paper |
| `lyapunov-follow-up-volatility-preserving` | OPS-2629 | loophole-closer for the NULL | backlog, low — AAFT/GARCH surrogate null; optional |

## 3. What the program established

- **No standalone directional signal survived.** Across ~7 screens and
  tens of thousands of scored cells, zero frequency-band, entropy,
  ordinal, TDA, Lyapunov, or recurrence-directional candidate cleared
  FDR + cost + IS/OOS as a tradeable return signal on SET/gold/FX.
  That is a real (negative) result: the 1-D daily-frequency edge space
  on these instruments is close to exhausted at this cost model.
- **The survivors are exactly the predicted kind: features and regime
  overlays.** det (RQA determinism) is a genuine MAI return feature;
  vg_h/vg_deg and pe add ensemble diversity on MAI; spectral band
  energy, det/vg vol legs, and ordinal rv20 states are vol/regime
  features; the TE channel is a next-day information lead. None is a
  book by itself — `signal-geom-regime-overlay` (OPS-1716) is the card
  that prices them as conditioning on existing books.
- **One phenomenon survived the full local gate stack:** ord100-flat
  on the PIT small-cap basket. It is the program's best risk-adjusted
  result but carries the same caveat class as every MAI index finding
  — in-sample same-regime transfer, crisis-alpha concentrated. Its
  path forward is forward-OOS paper accumulation (OPS-1717), which is
  now the program's binding constraint alongside the rest of the
  edge-exhaust forward books.
- **Measurement lessons encoded:** zero-phase wavelet lookahead trap
  (spectral screen); `clustered_edge.day_baselines` is
  cross-sectional-only (single-series screens need scalar baselines);
  ordpy order-3 permutation entropy saturates on daily returns;
  TDA needs price-level sublevel-set filtration + intraday sampling to
  revisit (documented in tda-pilot "what would change the answer").

## 4. Program status

All spec'd children are now carded (cross-recurrence was the gap —
armed as OPS-1714). Remaining work is downstream of the screens:
OPS-1714 (cross-recurrence screen), OPS-1715 (det-feature basket),
OPS-1716 (regime-overlay integration), OPS-1717 (ord100 register +
forward paper), OPS-2629 (lyapunov surrogate loophole, low). The
program's discovery phase is effectively complete; it now runs on the
same forward-OOS clock as the parent edge-exhaust program.
