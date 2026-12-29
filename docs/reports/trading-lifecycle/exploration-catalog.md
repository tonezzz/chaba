# Trading Exploration Catalog — 2026-12-29

Unified cross-catalog view mapping Chaba's 5 trading registries + scheduled jobs onto the 7-step scientific method (`docs/ssot/trading-exploration-catalog.yml#scientific_method_crosswalk`).

- **Generated**: `2026-12-29` · **Board source**: `disabled`
- **Total unified entries**: **104** (66 active, 38 graveyard)
- **Sources**: strategy-registry=39, TRL-artifacts=12, theories=17, idea-register=28, event-taxonomy=28, paper-jobs=11
- **Regenerate**: `python3 scripts/trading/exploration-catalog.py`

## Funnel Summary (Scientific Step × Count)

| Step | Stage | Count |
|---|---|---|
| 7 | 7. Theory (Live / Pilot) | 6 |
| 6 | 6. Replication & Peer Review (Forward OOS / Shadow) | 32 |
| 5 | 5. Analysis & Revision (Stress / Verdict) | 5 |
| 4 | 4. Experimentation & Data Collection | 12 |
| 3 | 3. Hypothesis (Pre-Registered) | 2 |
| 2 | 2. Speculation / Conjecture | 6 |
| 1 | 1. Observation / Idea | 3 |
| — | Graveyard (Falsified / Retired) | 38 |

## Live Forward-OOS Scoreboard (Step 6 & 7)

| Strategy ID | Family | Window | Strategy Ret | Bench Ret | Excess | MaxDD | Trades/Periods | Kill Status |
|---|---|---|---|---|---|---|---|---|
| `set-lowvol-anomaly` | SET | `2026-11-30..2026-12-28` | +0.96% | -0.75% | +1.71pp | -0.72% | — | alive (paper) |
| `set-52w-high-momentum` | SET | `2026-11-30..2026-12-28` | +0.74% | -0.12% | +0.86pp | -2.86% | 1 | alive (paper) |
| `mai-ord100-flat` | SET | `2026-12-21..2026-12-28` | +0.00% | — | — | +0.00% | — | alive (paper) |
| `mai-dual-momentum` | SET | `2026-12-14..2026-12-28` | +0.00% | -0.61% | +0.61pp | +0.00% | — | alive (paper) |
| `mai-dual-momentum-sma200-entry` | SET | `2026-12-21..2026-12-28` | +0.00% | -0.75% | +0.75pp | +0.00% | — | alive (paper) |
| `sector-mom12` | SET | `2007-01-31..2026-12-11` | +358.30% | +112.08% | +246.22pp | -44.07% | — | alive (paper) |
| `global-overnight-overlay` | SET | `2007-01-31..2026-12-11` | +206.88% | +119.56% | +87.32pp | -35.56% | 83 | backtest/mark-only |
| `set-buyback-announcement` | SET | `2026-12-28..2026-12-28` | +0.00% | +0.00% | +0.00pp | +0.00% | — | alive (n_days=1) |
| `gold-paper-oos` | Gold | `2026-11-02..2026-12-28` | -4,861 THB (mtm -1,916) | -8.21% | — | — | 2 | alive (LONG) |
| `gold-paper-oos-vol` | Gold | `2026-11-02..2026-12-28` | +0 THB (mtm -1,916) | -8.21% | — | — | 1 | alive (LONG) |
| `gold-paper-oos-sm2t15mh730` | Gold | `2026-11-02..2026-12-28` | +0 THB (mtm -5,699) | -8.21% | — | — | 1 | alive (LONG) |
| `vi-quality-value` | VI | `2026-12-13T06:03:54.411035+00:00..2026-12-13` | -0.15% | +0.00% | -0.15pp | — | 2 | alive |
| `vi-rank-pilot-300k` | VI | `2026-12-18..` | budget 300,000 THB | — | — | — | 21 | alive (live pilot) |
| `vi-us` | VI | `2026-12-14T12:32:04.732347+00:00..2026-12-27` | +4.12% | +4.72% | -0.60pp | — | 3 | alive |

## Catalog Drift & Hygiene Checks

- **Uncataloged paper jobs** (0): none
- **Active strategy-registry entries missing TRL `stage-*.json` artifacts** (16): `donchian-overlay`, `gold-champion-ladder`, `gold-dip-conditioned-accumulate`, `limit-order-execution-overlay`, `mai-dual-momentum`, `mai-dual-momentum-sma200-entry`, `mai-ord100-flat`, `meta-regime-map-v1`, `sector-mom12-ls`, `session-intraday`, `set-jump-hazard`, `set-usd-pressure-regime-filter`, `trend-donchian`, `trend-donchian-index`, `trend-pivot-trendline`, `vi-quality-value`
- **`event-taxonomy` PROMOTE classes absent from `strategy-registry.json`** (0): none
- **Parked ideas past due** (0): none
- **Uncataloged active trading board cards** (0): skipped (disabled)

## 7. Theory (Live / Pilot) (6)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `gold-bias-ladder-trend` | gold | theories | s8~ | theory:live (advisory/paper-live) | r5_xau<=0 + USD/THB below hysteresis med20 (+SMA200 trend gate) -> XAU_THB_BG is relatively cheap, ACCUMULATE; r5>+3% + THB above -> DISTRIBUTE; otherwise HOLD. Live 30m overlay +… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `gold-jump-hazard-regime` | gold | theories | s8~ | theory:live (advisory/paper-live) | Jump-hazard regime advisor (BEN-2588): ensx=max(evt,ext200-PIT-rank) is the positioning-aware detector. HOT_EXT (ensx_h5>=0.9 AND ext_h5>=0.9) -> DISTRIBUTE into +0.4/+0.8/+1.2% o… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `gold-paper-oos` | gold | theories (jobs: gold-paper-trade) | s8~ | theory:live (advisory/paper-live) | Daily-close paper ledger: BUY when r5_xau<=0 & thb_state=below & thb<=REGIME_HI; SELL_GOLD when r5>+3% & thb_state=above in neutral regime; CONVERT USD proceeds within 21d. 96.5%… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `dr80-buy-zone-ladder` | set | theories | s8~ | theory:live (advisory/paper-live) | DR80 depositary-receipt screen (MED-0122): DR80 names in dr80_stock_screen BUY_ZONE (close>SMA200 & r5<=0) get the same mechanical -3/-6/-9% buy ladder as set-buy-zone-ladder. Tes… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `set-buy-zone-ladder` | set | theories | s8~ | theory:live (advisory/paper-live) | SET stock advisor (BEN-2588): names in the daily set_stock_screen BUY_ZONE get a mechanical buy ladder at -3/-6/-9% off screen EOD px (equal tranches). Tests whether screen buy-zo… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `vi-rank-pilot-300k` | vi | pilot-ledger | s8~ | pilot:live-tracking | Stage-1 live pilot ledger (budget=300000 THB, holdings=21, created=2026-12-18). | Monitor live pilot vs pit:rank sim and kill bar; scale/retire at quarterly review. |

## 6. Replication & Peer Review (Forward OOS / Shadow) (32)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `global-overnight-overlay` | global | strategy-registry, idea-register (jobs: set-timing-overlay-paper) | s6~ | registry:reject / idea:ledger | wave-2 tournament 2026-12-19 (trading-wave2-replacement-god-tournament): rejected as a standalone God candidate — in-sample overlay shows no return edge vs its own base (+206.9%/S… | Accumulate forward paper evidence; revisit at promotion gate. |
| `dxy-gold` | gold | idea-register | s7~ | idea:ledger | H-C: DXY is a real additional correlate for XAU — adding it to the USD/THB leg lifts daily XAU-return R2 0.170 -> 0.205 (+3.5pp; dxy-only R2=0.130, beta -0.90). VIX adds ~nothing,… | Accumulate forward paper evidence; revisit at promotion gate. |
| `gold-champion-ladder` | gold | strategy-registry | s7~ | registry:incubate-paper | advisory-live: emits ladders/bias to TG+report; Tony executes manually at Paotang/YLG — no automated orders | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `gold-dip-conditioned-accumulate` | gold | strategy-registry, theories | s7~ | registry:incubate-paper / theory:shadow | When the directional down-jump model dn_AB_combined_h5_hgb is top-decile AND price already fell >3% over 5d, forward returns are positive (capitulation/bounce): conditioned edge o… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `gold-jump-hazard-regime-beargate` | gold | theories | s7~ | theory:shadow | V3-B (BEN-2588): gold-jump-hazard-regime with ACCUMULATE allowed ONLY when bear_comp < 0.5 — the measured sweet spot (USD fwd21 +0.96%/fwd63 +3.34%, THB +1.20%/+3.13% on accumulat… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-bearveto` | gold | theories | s7~ | theory:shadow | V3-A (BEN-2588): gold-jump-hazard-regime with ACCUMULATE suppressed when bear_comp (PIT 5y rank of drawdown-from-high + downtrend + frac-below-SMA200, jh_bear_score.py) >= 0.9. Co… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-extgate` | gold | theories | s7~ | theory:shadow | V4 (BEN-2588): gold-jump-hazard-regime with the COLD/ACCUMULATE gate moved from score_ensx_h5 to score_ext_h5 (same 0.5 threshold). evt saturation pins ensx=1.0 for months at a ti… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-extgate-bearveto` | gold | theories | s7~ | theory:shadow | V5 (BEN-2588): extgate (cold gate on score_ext_h5<0.5) + bearveto (ACCUMULATE suppressed when bear_comp>=0.9). Extgate backtest: THB +38.6bp @21d n=1331 but ungated — includes dee… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-extgate-gdxgate` | gold | theories | s7~ | theory:shadow | V6 (BEN-2588, OPS-0121): extgate cold gate (score_ext_h5<0.5) + miner-leverage gate: ACCUMULATE suppressed when GDX/XAU ratio position vs own trailing-200d mean >= 0. Analysis on… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-flat` | gold | theories | s7~ | theory:shadow | V2-C (BEN-2588): same regime_action thresholds, NO rung levels — direction-only scoring. Isolates whether the regime signal has directional value at all once ladder mechanics are… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-thb` | gold | theories | s7~ | theory:shadow | V2-B (BEN-2588): THB leg only, v1 rung geometry. v1 backtest: THB dec_bp was least-bad (ACCUMULATE +20bp @21d vs USD -6bp) and Tony's exposure is THB gold; USD leg may be diluting… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-regime-wide` | gold | theories | s7~ | theory:shadow | V2-A (BEN-2588): same regime_action thresholds as gold-jump-hazard-regime but ~2.5x wider rungs — sell +1.0/+2.0/+3.0%, buy 0/-1.0/-2.0%. v1 backtest showed tight rungs fill then… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-jump-hazard-trail-overlay` | gold | theories | s7~ | theory:shadow | Position state machine, not a directional forecast (BEN-2588): armed when score_ensx_h5>=0.9 AND score_ext_h5>=0.9; while armed a -3% trailing stop from the running peak is live;… | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-paper-oos-sm2t15mh730` | gold | theories | s7~ | theory:shadow | oos rules + mtf sell-cap 2.0, 15% trailing stop, 730d max-hold, next-open fills — ~96% of unbounded upside with a real exit floor (OPS-2214 v2, Tony-approved). | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `gold-paper-oos-vol` | gold | theories | s7~ | theory:shadow | Same rules as gold-paper-oos plus GC=F volume filter (vol5<=1.0 to buy, vol5>=1.0 to sell) — avoid trading into thin volume regimes. | Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser. |
| `meta-cadence-dual-mom` | meta | strategy-registry, trl | s7✓ | registry:incubate-paper | Pre-registered 2026-12-26 (EXPANSION cadence layering) BEFORE first score; scored once by meta_policy_sim.py — see meta-policy-sim report for the in-sample read. Promotion still n… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `meta-dual-momentum` | meta | strategy-registry, trl | s7✓ | registry:incubate-paper | Scored in-sample 2026-12-26: nav 8.54 (+753.9%, CAGR 11.34%, Sharpe 0.689, maxDD -39.5%) — best CAGR among the 5 registered rules and beats always-sector-mom12 on return (+116pp)… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `meta-vol-target` | meta | strategy-registry, trl | s7✓ | registry:incubate-paper | Scored in-sample 2026-12-26: nav 4.66 (+366.4%, CAGR 8.02%, Sharpe 0.792, maxDD -30.0%) — improves Sharpe vs always-sector-mom12 (0.792 vs 0.772) and cuts maxDD ~4pp but gives up… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `verdict-calibration` | meta | idea-register | s7~ | idea:ledger | Verdict-vs-forward-returns tracker live (2 watch verdicts open: SYNTEC.BK, TOA.BK; +3m/+6m/+12m columns mature over time). Advisory only — feeds no scoring yet. This IS the calibr… | Accumulate forward paper evidence; revisit at promotion gate. |
| `donchian-overlay` | set | strategy-registry | s7~ | registry:incubate-paper | scored 2026-12-19 (card trading-donchian-overlay-on-incubate-books): 8 cells, verdicts 4 incubate-forward / 4 reject / 0 candidate. Hypothesis PARTIALLY confirmed on the idx-set10… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `mai-dual-momentum` | set | strategy-registry (jobs: set-paper-trade) | s7~ | registry:incubate-paper | MAI long exposure is favorable when MAI momentum is positive while USD/THB momentum is negative; the long-term trend filter avoids bear regimes. | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `mai-dual-momentum-sma200-entry` | set | strategy-registry | s7~ | registry:candidate | Same dual-momentum mechanism as mai-dual-momentum, but requiring px >= SMA200 at entry filters counter-trend momentum whipsaws: 50 of the canonical rule's 54 entries occur below s… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `mai-ord100-flat` | set | strategy-registry (jobs: set-ord100-paper) | s7~ | registry:candidate | edge-exhaust basket eval 2026-12-15: +182.1%/SR 0.80 @1x cost vs +7.6%/0.13 always-long and +18.6%/0.25 dual-mom on the same PIT basket — but in-sample same-regime transfer, not t… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `sector-mom12` | set | strategy-registry, trl, idea-register (jobs: set-sector-paper) | s7✓ | registry:incubate-paper / idea:ledger | Sector-level 12-month momentum survives both hard gates: PIT rescore +362.7%/BoP 0.56 on point-in-time membership (vs +183%/0.58 survivorship-biased baseline) and cost-model-v2 +2… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `sector-mom12-ls` | set | strategy-registry | s7~ | registry:candidate | evaluated-insample v1 (OPS-2602) + v2 execution-realistic rerun 2026-12-18 (OPS-2621): rule-complete (cover-on-demotion, real SBL borrow, CA-exclusion) but Sharpe now ~par with LO… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `set-52w-high-momentum` | set | idea-register (jobs: set-52whigh-paper) | s7~ | idea:ledger | FORWARD PAPER LAUNCHED (card lab-set-52w-high-paper): live/set_52whigh_paper.py tracks two whole-history- recomputed ledgers from the 2026-11-30 completed month-end (marking forwa… | Accumulate forward paper evidence; revisit 2027-03-19 (3mo forward-mark checkpoint). |
| `set-buyback-announcement` | set | strategy-registry, trl, event-taxonomy (jobs: buyback-watch, set-buyback-paper) | s7✓ | registry:incubate-paper / event:verdict/PROMOTE | Promoted to forward paper 2026-12-29 (set-buyback-paper, oos_start=2026-12-28) after TRL stage-3 marginal (buyback-tradability-2026-12-28): causal entry survives cost-model-v2 1x/… | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `set-lowvol-anomaly` | set | idea-register (jobs: set-lowvol-paper) | s7~ | idea:ledger | FORWARD PAPER (Leg B, live since 2026-12-19): job set-lowvol-paper (tony_dell, daily 08:10, condition_path gated until merge) marks three whole-history-recomputed ledgers — unfloo… | Accumulate forward paper evidence; revisit 2027-03-19 (3 months of forward paper) — evaluate gate (c); kill earlier if forward sign decisively contradicts. |
| `trend-donchian` | set | strategy-registry | s7~ | registry:candidate | phase-1 scored 2026-12-19: verdict INCUBATE-FORWARD (weak) — not falsified but no demonstrated excess (all 18 tradeable cells NW-t<0 vs own bench; systematic ~40-60% maxDD reducti… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `trend-pivot-trendline` | set | strategy-registry | s7~ | registry:candidate | phase-2 scored 2026-12-19 (gate met: phase-1 T1 INCUBATE-FORWARD not-falsified + OPS-2708 donchian-overlay incubate-forward cells on same frozen T1 machinery): verdict INCUBATE-FO… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `vi-quality-value` | vi | strategy-registry (jobs: vi-paper-refresh) | s7~ | registry:incubate-paper | evaluated-insample-PIT; forward OOS accumulating via vi-paper-ledger | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `vi-us` | vi | idea-register (jobs: vi-us-paper-refresh) | s7~ | idea:ledger | US shadow book (mark-only, mirrors vi-paper.py) accumulating evidence alongside the Thai book. | Accumulate forward paper evidence; revisit at promotion gate. |

## 5. Analysis & Revision (Stress / Verdict) (5)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `event-calendar` | macro | idea-register | s6~ | idea:verdict-survives | Trade-level verdict on the scheduled-event lane: NULL. Generic backtester (experiments/fdi-sector-impact/backtest.py) scored 50 pre-registered rules (4 TH classes x 5 baskets x 2… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `set-political-event-drift` | macro | strategy-registry, trl, event-taxonomy | s3✓ | registry:candidate / event:verdict/PROMOTE | TRL stage-3 marginal 2026-12-29 (political-event-robustness-2026-12-29): all 24 events show causal E_t0_close [0,+21] net 30bps +3.44% (med +3.65%, hit 79%, t=2.89, gross p=0.0360… | Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper. |
| `corporate-political-event-classes` | set | idea-register | s6~ | idea:verdict-survives | 8 classes scored on 266,712 SET filings (2022-01..2026-12, API's full reach) + 2 political calendars. BUYBACK PROMOTE — strongest corporate-event anomaly yet: +2.86% announce-day,… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `set-foreign-flow` | set | idea-register | s6~ | idea:verdict-survives | OPS-2625 sibling (monthly index alignment). Index-level timing NULL confirmed harder: corr(flow,ret) k=0 ~0.55 contemporaneous, forward k=+1..3 <=0.12 fully explained by return au… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `set-ma-announcement-veto` | set | strategy-registry, trl, event-taxonomy | s6✓ | registry:dead / event:verdict/PROMOTE | TRL stage-3/6 dead 2026-12-29 (ma-announcement-veto-2026-12-29): causal E1_causal_open H21 mean is positive (+0.71%, med -0.98%, p_left=0.9231) due to 2024 right-tail outlier skew… | Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper. |

## 4. Experimentation & Data Collection (12)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `xau-ar-surprise-reversal` | gold | idea-register | s1~ | idea:screening | VERDICT (screening, WEAK single cell): XAUUSD signed- surprise top-vs-bottom -> -0.19%/5d fwd excess, p_less=0.017, era-stable (-0.15/-0.22%) — the only prereg-direction survivor… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `session-intraday` | intraday | strategy-registry | s2~ | registry:candidate | eval1 2026-12-15 + gap-fade revival 2026-12-18 both rejected at cost; baseline CAND-1 breadth-conditioned pm tilt remains the only incubate sub-signal | Complete PIT/cost/stress validation or promote sub-signal to forward paper. |
| `news-event-promoted-car` | macro | idea-register, event-taxonomy | s1~ | idea:screening / event:verdict/NULL | Screens-harness eval (dispatch 25691220-035409; subprocess wrap of news_event_study.py via new news_event_es_cells parser — CAR hypotheses now fit the harness as wrapped bespoke s… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `news-sentiment` | macro | idea-register | s1~ | idea:screening | GDELT artlist backfill added +9,2k candidates around 251 catalog/class events (6-host shard, ~10% of plan under brutal throttle); event-news study re-run at 46 scored events (was… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `set-usd-pressure-regime-filter` | macro | strategy-registry | s2~ | registry:candidate | Registered as a regime-feature candidate only. Exploratory conditional-return evidence supports the adverse macro regime, but no stock-specific excess edge or net-of-cost trading… | Complete PIT/cost/stress validation or promote sub-signal to forward paper. |
| `meta-regime-map-v1` | meta | strategy-registry | s2~ | registry:candidate | Frozen monthly regime classifier for the meta-policy chess layer; itself a registered bet (counts as a trial). In-sample read: risk-on covers only ~25% of months — as a standalone… | Complete PIT/cost/stress validation or promote sub-signal to forward paper. |
| `industry-linkage` | set | idea-register | s1~ | idea:screening | Wave-2 downstream fit-out chain (fitout_mep/electrical_dist/ it_dist/interior_mat/home_retail): DEAD at group level under both ever-member and strict-PIT modes — groups co-move, d… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `perm-entropy-vol-regime` | set | idea-register | s1~ | idea:screening | VERDICT (screening): SET50 low-PE tercile -> +0.28%/5d and +0.46%/21d forward \|return\| spread vs high-PE, p=0.001/0.002, era-stable — clears Bonferroni (~14 cells). Signed-return… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `set-cross-sectional-anomalies` | set | idea-register | s1~ | idea:screening | VERDICT (screening, pre-registered): THREE survivors. (a) 5d REVERSAL — bottom-5d-decile beats top by +0.85%/5d spread vs SET, p=0.0025, era-consistent (+0.91/+0.78%); 21d horizon… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `set-index-calendar-timing` | set | idea-register | s1~ | idea:screening | B5 TOM-overlay interaction on the H2 52w-high paper sim (breadth-sweep card): KILL. Compressing the monthly rebalance into the TOM window (tom3/tom4 variants, gauntlet-identical m… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `set-usd-pressure-rotation` | set | idea-register | s1~ | idea:screening | PTT-centered exploratory screen (105 cells, Yahoo adjusted stock bars plus lab SET/foreign-flow data): PTT forward-21d absolute diff -2.85pp (t=-2.71, n=39, split-replicates); PTT… | Resolve screening into PIT/cost/stress check or record clean verdict-dead. |
| `trend-donchian-index` | set | strategy-registry | s2~ | registry:candidate | phase-1 scored 2026-12-19 via shared T1 index cells (+0 trials): verdict INCUBATE-FORWARD (inherits trend-donchian) — index legs are signal-quality/benchmark expressions, not inde… | Complete PIT/cost/stress validation or promote sub-signal to forward paper. |

## 3. Hypothesis (Pre-Registered) (2)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `limit-order-execution-overlay` | set | strategy-registry | s1~ | registry:candidate | limit orders NOT free (-2 to -23bp mean vs market on unfilled tails) but deeper offsets mildly better in expectation; per-name fill table validates live BANPU/OSP/CBG orders | Run cheapest honest screen under flat-15bps-side + clustered inference. |
| `set-jump-hazard` | set | strategy-registry | s1~ | registry:candidate | Port of the gold jump-hazard framework to SET: predict P(\|move\|>threshold) per index/sector/name; conditioned directional variants may follow the gold OPS-3330 pattern (vol foreca… | Run cheapest honest screen under flat-15bps-side + clustered inference. |

## 2. Speculation / Conjecture (6)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `etoro` | brokerage | idea-register | s0~ | idea:parked | Catalogue eToro's tradeable universe and run our screens so a ready watchlist exists when account access returns. | Parked — revisit on eToro account access return. |
| `fx_intervention` | cross-asset | event-taxonomy | s0~ | event:verdict/MONITOR | n=40; BOT publishes NO intervention dates/amounts (bot.or.th net-FX page = single semi-annual aggregate; apigw dead; IMF WPFXI key-gated). Harves… | Keep harvesting (n=40); revisit once powered for pooled/cross-sectional test. |
| `index_review` | cross-asset | event-taxonomy | s0~ | event:verdict/MONITOR | n=567; Classic index effect real raw (+2.9%/-2.4% CAR) but placebo correction removes most; WEAK — plausible short-side only with borrow/recall ri… | Keep harvesting (n=567); revisit once powered for pooled/cross-sectional test. |
| `seasonal` | macro | idea-register | s0~ | idea:parked | OPS-1743 gauntlet on H10 with the spliced 1991+ XAU series (n=426mo, ~34 Januaries vs sweep's 15): Jan-vs-rest diff falls to +1.49%/mo (p_placebo=0.035) and is ERA-CONCENTRATED —… | Parked — revisit 2027-12. |
| `dividend_declaration` | set | event-taxonomy | s0~ | event:verdict/MONITOR | n=7342; REAL anomaly but thin margin: cum-div ~10td pre-ex -> sell before ex = +0.86% gross vs ~0.70% RT cost. Second-order value only — post-fade… | Keep harvesting (n=7342); revisit once powered for pooled/cross-sectional test. |
| `rights_issue` | set | event-taxonomy | s0~ | event:verdict/MONITOR | n=185; Two anchors studied 2026-12-19, different lenses. Announcement anchor (79 rows, CAR vs matched+anchor placebos): mechanical KILL at m1p1 (+… | Keep harvesting (n=185); revisit once powered for pooled/cross-sectional test. |

## 1. Observation / Idea (3)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `macro_cpi_gdp` | cross-asset | event-taxonomy | s0~ | event:untested/N/A | n=0; No curated calendar yet. MOC trade release (macro_moc_trade) is the TH precedent — release-lag ~24-28d verified 2026-12-16. | Curate clean event shard with PIT announcement/release dates before studying. |
| `news_pool` | cross-asset | event-taxonomy | s0~ | event:harvested/N/A | n=10162; Raw harvest staging (data/news_candidates.jsonl, gitignored, mirrored in $DATA_DIR). NOT canonical events — candidates await promote/classi… | Curate clean event shard with PIT announcement/release dates before studying. |
| `set_filing_catchall` | set | event-taxonomy | s0~ | event:harvested/N/A | n=0; The classification overflow class — SET newswire/filing items that don't map to a named class land here until a study claims them. Feeds th… | Curate clean event shard with PIT announcement/release dates before studying. |

## Graveyard (Falsified / Retired) (38)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `chirp-matched-filter-suite` | cross-asset | strategy-registry | s6~ | registry:dead | no-tradable-edge | None — graveyard entry (cite before proposing similar ideas). |
| `donchian-overlay-ext` | cross-asset | strategy-registry | s6~ | registry:reject | scored 2026-12-19 (card trading-donchian-overlay-book-extensions): 10 cells, verdicts 0 candidate / 0 incubate-forward / 10 reject. The idx-set100 Donchian gate's edge does NOT ge… | None — graveyard entry (cite before proposing similar ideas). |
| `fdi_project_announcement` | cross-asset | event-taxonomy | s6~ | event:verdict/NULL | n=38; Announcement->sector CAR null at catalog windows; binding constraint is catalog density not method. Report: docs/reports/fdi-sector-impact-… | None — graveyard (powered NULL/KILL). |
| `health_event` | cross-asset | event-taxonomy | s6~ | event:verdict/NULL | n=28; Shutdown/reopening policy-announcement effects visible but ~1 event deep per phase; not a scoring feature (consistent with OPS-2566 watch v… | None — graveyard (powered NULL/KILL). |
| `product_launch` | cross-asset | event-taxonomy | s6~ | event:verdict/NULL | n=63; Thin class by construction: SET filings only mandate COD/ production-start disclosures (~35 events/5y); true product launches live in media… | None — graveyard (powered NULL/KILL). |
| `geopolitical_risk` | global | event-taxonomy | s6~ | event:verdict/NULL | n=138; Phase1-3 studies: SET transmits at ~3/4 US magnitude (real structural finding) but no tradeable event alpha survives controls — honest-null… | None — graveyard (powered NULL/KILL). |
| `macro_fomc` | global | event-taxonomy | s6~ | event:verdict/NULL | n=95; Timing scheduled (CV 0.14); no pre-event CAR drift vs all-days placebo after cell correction (fomc XLU m60_0 p=0.13 = US drift, not FOMC-sp… | None — graveyard (powered NULL/KILL). |
| `tech_shock` | global | event-taxonomy | s6~ | event:verdict/NULL | n=96; No detectable average transmission to SET; honest-null precedent for geopolitical H6. Report: docs/reports/tech-shock-events-2026-12-14.md. | None — graveyard (powered NULL/KILL). |
| `gold_politics` | gold | event-taxonomy | s6~ | event:verdict/NULL | n=0; Regime study (not event CAR — see prereg gold_politics.yml): WGC goldhub dashboard API fsapi.gold.org is OPEN (xlsx gated) -> quarterly off… | None — graveyard (powered NULL/KILL). |
| `meta-regime-gate-gold` | gold | strategy-registry, trl | s6✓ | registry:dead | TRL stage-6 dead 2026-12-26 (card trading-meta-policy-chess-layer): in-sample CAGR 4.05%/Sharpe 0.362 dominated by always-gold-thb-bh (8.96%/0.557) and the sector-mom12 incumbent… | None — graveyard entry (cite before proposing similar ideas). |
| `budget_reading` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=8; Catalog built (8 House 3rd-reading passages FY2563-FY2570, catalog/budget_reading.yml). Study: SET index window returns vs all-days placebo… | None — graveyard (powered NULL/KILL). |
| `election` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=6; No pump signature across 3 general elections — pre-election run-up absent on SET. Report: docs/reports/election-window-study-2026-12-19.md. | None — graveyard (powered NULL/KILL). |
| `event-window-fade` | macro | idea-register | s6~ | idea:verdict-dead | VERDICT NOT TRADEABLE. 50 pre-registered fade/avoid rules (4 TH classes x 5 baskets x {short,avoid} + 10 fomc->TH secondary) vs 200-draw era-matched placebo. Adverse selection REP… | None — graveyard entry (kept to avoid blind re-runs). |
| `fdi_boi_news` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=43; News-window study NULL at real n (1,984 candidates, 46 scored events); GDELT backfill confirmed the null wasn't a coverage artifact. Promot… | None — graveyard (powered NULL/KILL). |
| `macro_bot` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=38; Scheduled (CV 0.15, freq changed 8/yr->6/yr 2022). Rate-drift study NULL/underpowered (14 changes/37 meetings); preposition backtest NULL.… | None — graveyard (powered NULL/KILL). |
| `moc-trade-release` | macro | idea-register, event-taxonomy | s6~ | idea:verdict-dead / event:verdict/NULL | Data lane BUILT and cheap: tradereport.moc.go.th public JSON API -> 95 months (2019-01..2026-11) exports/imports USD+THB, 271 partners, 12 HS chapters, official release dates (58… | None — graveyard entry (kept to avoid blind re-runs). |
| `news-event-chatter-car` | macro | idea-register | s6~ | idea:verdict-dead | Screens-harness eval (dispatch 25691220-035409; subprocess wrap of research/event_news_study.py via new event_news_study_json parser): 20 cells, 0 survivors on the canonical RSS p… | None — graveyard entry (kept to avoid blind re-runs). |
| `no_confidence` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=6; Catalog built (6 votes 2020-2026, vote-day anchor, catalog/ no_confidence.yml). Study: SET index window returns vs all-days placebo — NULL,… | None — graveyard (powered NULL/KILL). |
| `political_protest` | macro | event-taxonomy | s6~ | event:verdict/NULL | n=15; thai-protest-events catalog (2006-2021). Pipeline 2026-12-19: SET-index window returns, all 3 windows NULL vs anchor-shift placebo (best p=… | None — graveyard (powered NULL/KILL). |
| `meta-dd-breaker` | meta | strategy-registry, trl | s6✓ | registry:dead | TRL stage-6 dead 2026-12-26 (card trading-meta-policy-chess-layer): in-sample CAGR 5.40%/Sharpe 0.518/maxDD -36.4% vs incumbent 10.53%/0.772/-33.7% — breaker stays flat through re… | None — graveyard entry (cite before proposing similar ideas). |
| `meta-regime-gate-flat` | meta | strategy-registry, trl | s6✓ | registry:dead | TRL stage-6 dead 2026-12-26 (card trading-meta-policy-chess-layer): in-sample CAGR 0.35%/Sharpe 0.085 vs incumbent 10.53%/0.772 — regime-gate-to-flat destroys return without cutti… | None — graveyard entry (cite before proposing similar ideas). |
| `candlestick-pattern-reversals` | set | strategy-registry, trl | s6✓ | registry:reject | screened-negative | None — graveyard entry (cite before proposing similar ideas). |
| `exec_change` | set | event-taxonomy | s6~ | event:verdict/NULL | n=1402; Powered NULL (n=1365 scored): CAR ~0 at all windows (m1p1 -0.09%, m1p21 -0.37%), both placebos flat. Routine director turnover does not mov… | None — graveyard (powered NULL/KILL). |
| `god-pit-liquidity-premium` | set | strategy-registry | s6~ | registry:reject | PIT-native framing works (no membership lookahead possible) and the scrubbed bottom-decile does beat the scrubbed EW bench (+75.8% vs +2.4%, Sharpe 0.40), but the edge lives entir… | None — graveyard entry (cite before proposing similar ideas). |
| `liquidity-gated-momentum` | set | strategy-registry | s6~ | registry:retire | Momentum selection may work only after removing names too illiquid to trade honestly; raw momentum otherwise becomes a neglected-small-name proxy. | None — graveyard entry (cite before proposing similar ideas). |
| `mean-reversion` | set | strategy-registry | s6~ | registry:dead | evaluated-reject | None — graveyard entry (cite before proposing similar ideas). |
| `neglect-liquidity` | set | strategy-registry | s6~ | registry:retire | Retired on true-PIT collapse (same p-it-artifact family as stock-mom6). A PIT-native liquidity-premium test across ALL listed names (not index members) is a different strategy and… | None — graveyard entry (cite before proposing similar ideas). |
| `set-5d-reversal` | set | idea-register | s6~ | idea:verdict-dead | VERDICT KILL. G1 PASS — residual retains 98% of the spread (+0.83%/5d, t=3.44, both eras): the reversal is real, NOT a beta artifact. But the portfolio sim is catastrophic: -370.8… | None — graveyard entry (kept to avoid blind re-runs). |
| `set-breadth-divergence-timing` | set | idea-register | s6~ | idea:verdict-dead | VERDICT (screening): TWO survivors, both index-level timing. B2a divergence-top: -0.74%/21d fwd excess vs SET, t=-5.27, p=0.005, era-consistent (-0.68/-0.79%). B2b catch-up mirror… | None — graveyard entry (kept to avoid blind re-runs). |
| `set-breadth-momentum-nb10` | set | idea-register | s6~ | idea:verdict-dead | VERDICT: NULL — dead as a sign-state timing/onset signal. Pre-registered (research/breadth_momentum_nb10.yml, commit f4eb310115c) gap-21 episode test, the honest null: NEG nb10<0… | None — graveyard entry (kept to avoid blind re-runs). |
| `set-daily-gainer-ls` | set | strategy-registry | s6~ | registry:reject | v2 realism tests (OPS-2638): borrow coverage 38.6-46.8% <50% bar; borrow-masked tradeable sim net Sharpe -0.10..+0.33; pooled volume filter destroys the edge; dead-cat cohort = le… | None — graveyard entry (cite before proposing similar ideas). |
| `set-pead` | set | idea-register, event-taxonomy | s6~ | idea:verdict-dead / event:verdict/NULL | VERDICT: NULL for tradeable PEAD — real announcement-window signal, no harvestable drift. 1,003 F45 earnings events, 50 tickers, 19 cohorts 2022Q1-2026Q2; Yahoo estimate-surprise… | None — graveyard entry (kept to avoid blind re-runs). |
| `shareholder_meeting` | set | event-taxonomy | s6~ | event:verdict/NULL | n=1582; kind=meeting rows; governance-calendar events. Pipeline 2026-12-19: per-ticker CAR vs SET on effective_date anchor, 726 cells / 119 powered… | None — graveyard (powered NULL/KILL). |
| `stock-dualmom` | set | strategy-registry | s6~ | registry:dead | p-it-artifact | None — graveyard entry (cite before proposing similar ideas). |
| `stock-mom6` | set | strategy-registry, trl | s6✓ | registry:dead | p-it-artifact | None — graveyard entry (cite before proposing similar ideas). |
| `stock-trend` | set | strategy-registry | s6~ | registry:dead | p-it-artifact | None — graveyard entry (cite before proposing similar ideas). |
| `trend-regression-channel` | set | strategy-registry | s6~ | registry:reject | phase-1 scored 2026-12-19: verdict REJECT — falsified on every tradeable expression (net -38.7%/-29.2% set50, -34.6%/-19.4% set100, -31.7%/+4.3% basket-ew; whipsaw churn 69-87 RT/… | None — graveyard entry (cite before proposing similar ideas). |
| `mid-cap` | vi | idea-register | s6~ | idea:verdict-dead | VERDICT NO — the edge does not extend. Score fails in tier: negative quintile spread at every horizon, gate picks ~0%/qtr, replay universe 80->150 flips excess +19.7pp -> -10.3pp.… | None — graveyard entry (kept to avoid blind re-runs). |
