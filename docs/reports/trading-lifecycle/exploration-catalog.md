# Trading Exploration Catalog — 2026-12-28

Unified cross-catalog view mapping Chaba's 5 trading registries + scheduled jobs onto the 7-step scientific method (`docs/ssot/trading-exploration-catalog.yml#scientific_method_crosswalk`).

- **Generated**: `2026-12-28` · **Board source**: `board-api`
- **Total unified entries**: **120** (82 active, 38 graveyard)
- **Sources**: strategy-registry=37, TRL-artifacts=10, theories=17, idea-register=28, event-taxonomy=28, paper-jobs=10
- **Regenerate**: `python3 scripts/trading/exploration-catalog.py`

## Funnel Summary (Scientific Step × Count)

| Step | Stage | Count |
|---|---|---|
| 7 | 7. Theory (Live / Pilot) | 6 |
| 6 | 6. Replication & Peer Review (Forward OOS / Shadow) | 33 |
| 5 | 5. Analysis & Revision (Stress / Verdict) | 12 |
| 4 | 4. Experimentation & Data Collection | 12 |
| 3 | 3. Hypothesis (Pre-Registered) | 5 |
| 2 | 2. Speculation / Conjecture | 11 |
| 1 | 1. Observation / Idea | 3 |
| — | Graveyard (Falsified / Retired) | 38 |

## Catalog Drift & Hygiene Checks

- **Uncataloged paper jobs** (1): `set-factor-paper`
- **Active strategy-registry entries missing TRL `stage-*.json` artifacts** (16): `donchian-overlay`, `gold-champion-ladder`, `gold-dip-conditioned-accumulate`, `limit-order-execution-overlay`, `mai-dual-momentum`, `mai-dual-momentum-sma200-entry`, `mai-ord100-flat`, `meta-regime-map-v1`, `sector-mom12-ls`, `session-intraday`, `set-jump-hazard`, `set-usd-pressure-regime-filter`, `trend-donchian`, `trend-donchian-index`, `trend-pivot-trendline`, `vi-quality-value`
- **`event-taxonomy` PROMOTE classes absent from `strategy-registry.json`** (2): `ma_announcement`, `political_event`
- **Parked ideas past due** (0): none
- **Uncataloged active trading board cards** (55): see table below

### Uncataloged Active Trading Cards (sample, max 40)

| Column | Card ID | Title |
|---|---|---|
| backlog | `asset-allocation-report-card-tg-38eeb3` | Asset allocation report card for TG — SET re-eval + gold/USD + VI top3 |
| backlog | `chirp-non-price-domains-pm25-lab-and-sol-6f9f7f` | Chirp non-price domains pm25-lab and solar scheduled-structure scan |
| backlog | `colab-lane-auto-start-queue-on-runtime-r-a0d597` | colab lane: auto-start queue on runtime registration + set monthly GPU budget |
| backlog | `colab-pack-llm-scored-thb-set-news-senti-6ef514` | colab pack: LLM-scored THB/SET news sentiment backfill — replace weak lexicon construct |
| backlog | `daily-trading-loop-phase-3-weekly-learni-2547b1` | Daily trading loop Phase 3 — weekly learning digest (Sunday) |
| backlog | `forecast-report-cms-timeout` | gold-forecast-eval: cms=failed read-timeout after UTC fix — investigate endpoint |
| backlog | `gold-quote-cli-ylg-basis-980885` | gold-quote-cli-ylg-basis |
| backlog | `gold-sell-side-mtf-cap-oos` | Gold paper-trade: sell-side MTF cap variant (sell_max<=3 / max-hold) to OOS tracking |
| backlog | `gold-thb-usd-lab-fresh-data-csvs-live-on-f89-spec-gap-e1044b` | gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27-spec-gap: spec-gap remainder (1 item(s)) |
| backlog | `lyapunov-follow-up-volatility-preserving-5245b1-spec-gap` | lyapunov-follow-up-volatility-preserving-5245b1: spec-gap remainder (2 item(s)) |
| backlog | `mddb-cms-int8-recall-tradeoff-decision` | Decision: mddb-cms int8 recall residual vs checkpoint persistence |
| backlog | `memory-golden-miss-watch` | Recall golden-set miss watch (standing) |
| backlog | `ops-jump-risk-scores-tier-gap` | set_jump_risk_scores.csv stranded in tony-dell local tier — not in canonical source, neve… |
| backlog | `radar-bid-depth-switch-default-3-rung-to-5656db` | Radar bid depth — switch default -3% rung to vol-adjusted (-1.5% low-vol, -3% high-vol) |
| backlog | `radar-jump-risk-overlay` | Radar jump-risk overlay — surface set_jump_risk_scores in daily brief + sector_potential |
| backlog | `sector-mom12-ls-record-monthly-borrow-qu-1ceff3` | sector-mom12-ls: record monthly borrow quote in LS ledger + SBL fee-drift watch |
| backlog | `sector-mom12-oos-ledger-feb1-check` | sector-mom12 OOS ledger sanity check (post Jan-2 run) |
| backlog | `set-anomaly-scan-tracker` | SET anomaly scan — daily gainer/loser hypothesis tracker |
| backlog | `set-dist-climax-scanner` | SET distribution-climax scanner — daily anomaly rule for manipulated microcaps |
| backlog | `set-dist-climax-tracker` | SET dist-climax scanner — daily tracker (DEV-3208) |
| backlog | `set-news-sentiment-direction-dig-219542` | set-news-sentiment-direction-dig |
| backlog | `set-pump-watch-tracker` | SET pump-watch — daily holdings/flow/climax brief |
| backlog | `set-sector-mom12-flow-veto-paper-variant-ac91dd` | SET sector-mom12 flow-veto paper variant — implement --flow-veto netint + monthly flow da… |
| backlog | `set-usd-pressure-strict-validation` | Strictly validate SET USD-pressure regime feature |
| backlog | `settrade-aihub-portfolio-catalog` | SETtrade WMA portfolio catalog via AI Hub -> MDDB |
| backlog | `settrade-api-market-data-investigation` | Settrade API investigation — odd-lot + intraday market data access |
| backlog | `settrade-fills-blotter-e-report-doc-endp-925304-spec-gap` | settrade-fills-blotter-e-report-doc-endp-925304: spec-gap remainder (1 item(s)) |
| backlog | `shadow-eval-prune-stale-worktrees` | shadow_eval prune_runs leaves stale git worktree registrations |
| backlog | `timer-alert-idc03-god-benchmark-wiki-refresh` | Timer god-benchmark-wiki-refresh on idc03 failing |
| backlog | `trading-data-feed-freshness-monitor` | Trading data — per-ticker feed-death vs halt monitor in the daily refresh chain |
| backlog | `trading-lifecycle-program` | Trading Research Lifecycle (TRL): stage-gate pipeline for all strategy exploration — noth… |
| backlog | `trading-meta-policy-forward-shadow-install` | Install meta-policy forward shadow runner on tony-dell (monthly, after set-sector-paper) |
| backlog | `trading-program-tg-milestone-events` | TG milestone events for trading-program verdicts/holdout closes |
| backlog | `trading-research-repo-create` | Create dedicated trading/research repository and assign host (owner directive 2026-12-22) |
| backlog | `trading-shared-purged-wf-harness` | Shared purged/embargoed walk-forward harness (program gap G1) |
| backlog | `trading-skill-gym-tools-for-clawbot-herm-2eef71` | Trading skill gym: tools for clawbot + hermes to learn and test trading skills |
| backlog | `trl-sector-mom12-s4-d19648` | TRL BOOK: sector-mom12 (from edge-exhaust-sector-mom12-pit) |
| backlog | `vi-paper-fetch-sectors-reads-dead-yahoo-0f4312-spec-gap` | vi-paper-fetch-sectors-reads-dead-yahoo-0f4312: spec-gap remainder (1 item(s)) |
| backlog | `vi-shadow-race-wait-spec-gap` | vi-shadow-race-wait: spec-gap remainder (3 item(s)) |
| backlog | `vi-us-edgar-fox-shares-0-421-unit-scale-b178e5` | vi-us-edgar: FOX shares=0.421 unit-scale bug — stale dei cover fact (val=1, 2019) poisons… |
| … | +15 more | |

## 7. Theory (Live / Pilot) (6)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `gold-bias-ladder-trend` | gold | theories | s8~ | theory:live (advisory/paper-live) | r5_xau<=0 + USD/THB below hysteresis med20 (+SMA200 trend gate) -> XAU_THB_BG is relatively cheap, ACCUMULATE; r5>+3% + THB above -> DISTRIBUTE; otherwise HOLD. Live 30m overlay +… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `gold-jump-hazard-regime` | gold | theories | s8~ | theory:live (advisory/paper-live) | Jump-hazard regime advisor (BEN-2588): ensx=max(evt,ext200-PIT-rank) is the positioning-aware detector. HOT_EXT (ensx_h5>=0.9 AND ext_h5>=0.9) -> DISTRIBUTE into +0.4/+0.8/+1.2% o… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `gold-paper-oos` | gold | theories (jobs: gold-paper-trade) | s8~ | theory:live (advisory/paper-live) | Daily-close paper ledger: BUY when r5_xau<=0 & thb_state=below & thb<=REGIME_HI; SELL_GOLD when r5>+3% & thb_state=above in neutral regime; CONVERT USD proceeds within 21d. 96.5%… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `dr80-buy-zone-ladder` | set | theories | s8~ | theory:live (advisory/paper-live) | DR80 depositary-receipt screen (MED-0122): DR80 names in dr80_stock_screen BUY_ZONE (close>SMA200 & r5<=0) get the same mechanical -3/-6/-9% buy ladder as set-buy-zone-ladder. Tes… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `set-buy-zone-ladder` | set | theories | s8~ | theory:live (advisory/paper-live) | SET stock advisor (BEN-2588): names in the daily set_stock_screen BUY_ZONE get a mechanical buy ladder at -3/-6/-9% off screen EOD px (equal tranches). Tests whether screen buy-zo… | Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline. |
| `vi-rank-pilot-300k` | vi | pilot-ledger | s8~ | pilot:live-tracking | Stage-1 live pilot ledger (budget=300000 THB, holdings=21, created=2026-12-18). | Monitor live pilot vs pit:rank sim and kill bar; scale/retire at quarterly review. |

## 6. Replication & Peer Review (Forward OOS / Shadow) (33)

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
| `set-lowvol-anomaly` | set | idea-register (jobs: set-lowvol-paper) | s7~ | idea:ledger | FORWARD PAPER (Leg B, live since 2026-12-19): job set-lowvol-paper (tony_dell, daily 08:10, condition_path gated until merge) marks three whole-history-recomputed ledgers — unfloo… | Accumulate forward paper evidence; revisit 2027-03-19 (3 months of forward paper) — evaluate gate (c); kill earlier if forward sign decisively contradicts. |
| `trend-donchian` | set | strategy-registry | s7~ | registry:candidate | phase-1 scored 2026-12-19: verdict INCUBATE-FORWARD (weak) — not falsified but no demonstrated excess (all 18 tradeable cells NW-t<0 vs own bench; systematic ~40-60% maxDD reducti… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `trend-pivot-trendline` | set | strategy-registry | s7~ | registry:candidate | phase-2 scored 2026-12-19 (gate met: phase-1 T1 INCUBATE-FORWARD not-falsified + OPS-2708 donchian-overlay incubate-forward cells on same frozen T1 machinery): verdict INCUBATE-FO… | Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts. |
| `vi-gate-threshold-tune` | vi | board-card | — | board:backlog | Active Kanban card in column=backlog | Monitor shadow fallback selectors (3/140 pass score>=60 + MOS) without changing live gate. |
| `vi-quality-value` | vi | strategy-registry (jobs: vi-paper-refresh) | s7~ | registry:incubate-paper | evaluated-insample-PIT; forward OOS accumulating via vi-paper-ledger | Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate. |
| `vi-shadow-race-wait` | vi | board-card | — | board:review | Active Kanban card in column=review | Hold shadow race open (dividend-owner + v1-no-quality) until 2027 verdict date. |
| `vi-us` | vi | idea-register (jobs: vi-us-paper-refresh) | s7~ | idea:ledger | US shadow book (mark-only, mirrors vi-paper.py) accumulating evidence alongside the Thai book. | Accumulate forward paper evidence; revisit at promotion gate. |

## 5. Analysis & Revision (Stress / Verdict) (12)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `event-calendar` | macro | idea-register | s6~ | idea:verdict-survives | Trade-level verdict on the scheduled-event lane: NULL. Generic backtester (experiments/fdi-sector-impact/backtest.py) scored 50 pre-registered rules (4 TH classes x 5 baskets x 2… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `political_event` | macro | event-taxonomy | s5~ | event:verdict/PROMOTE | n=24; political-alignment catalog — benefit-tagged events for alignment scoring. Pipeline 2026-12-19: SET-index CAR [-1,+21] mean +3.71% vs ancho… | Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper. |
| `corporate-political-event-classes` | set | idea-register | s6~ | idea:verdict-survives | 8 classes scored on 266,712 SET filings (2022-01..2026-12, API's full reach) + 2 political calendars. BUYBACK PROMOTE — strongest corporate-event anomaly yet: +2.86% announce-day,… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `ma_announcement` | set | event-taxonomy | s5~ | event:verdict/PROMOTE | n=428; TH leg studied (US leg still untested): m1p21 CAR -3.44% (t=-2.5, pA=pB=0.0005) — reliable NEGATIVE month-drift after M&A announcements. CA… | Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper. |
| `set-buyback-announcement` | set | strategy-registry, trl, event-taxonomy | s3✓ | registry:candidate / event:verdict/PROMOTE | TRL stage-3 marginal 2026-12-28 (buyback-tradability-2026-12-28): causal entry survives cost-model-v2 1x/2x on all (E1 H21 +2.47%/+1.98%, p=0.004; E2 H21 +1.96%/+1.48%, p=0.014, b… | Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper. |
| `set-foreign-flow` | set | idea-register | s6~ | idea:verdict-survives | OPS-2625 sibling (monthly index alignment). Index-level timing NULL confirmed harder: corr(flow,ret) k=0 ~0.55 contemporaneous, forward k=+1..3 <=0.12 fully explained by return au… | Translate surviving finding into cost/tradability stress test and forward paper ledger. |
| `vi-bank-scorecard` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Separate bank scorer variant (avoid forcing BBL bal/moat neutral). |
| `vi-cost-model-realistic` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Align vi-evaluate BASE_COST from 0.15% RT to live 0.4% RT and re-verify verdicts. |
| `vi-moat-proxy-replace` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Replace flat 0.33 moat score with measurable capex/rev, R&D/rev, margin-CV proxies. |
| `vi-set-pit-fundamentals` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Finish filing-date-keyed PIT fundamentals to remove Yahoo period-end lookahead (+20.7pt bias). |
| `vi-thai-cashflow-fix` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Derive FCF for Thai names where Yahoo cashflow module lacks OCF/capex. |
| `vi-turnover-target` | vi | board-card | s5~ | board:backlog | Active Kanban card in column=backlog | Add >=2-quarter min-hold shadow variant to measure turnover drag reduction. |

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

## 3. Hypothesis (Pre-Registered) (5)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `trading-cand1-breadth-tilt-card` | intraday | board-card | s1~ | board:backlog | Active Kanban card in column=backlog | Pre-register exact rules and run cheapest honest screen for CAND-1 breadth-conditioned PM tilt. |
| `robustness-pass-political-event-promote-6a09ca` | macro | board-card | s1~ | board:backlog | Active Kanban card in column=backlog | Run subtype-split (court_ruling vs electoral) + <30d cluster dedup + tradability check. |
| `bank-momfit-cluster-follow-through-is-th-b4ed92` | set | board-card | s1~ | board:backlog | Active Kanban card in column=backlog | Verify whether the 2026-12-22 BANK momfit-cluster fire persists on forward data. |
| `limit-order-execution-overlay` | set | strategy-registry | s1~ | registry:candidate | limit orders NOT free (-2 to -23bp mean vs market on unfilled tails) but deeper offsets mildly better in expectation; per-name fill table validates live BANPU/OSP/CBG orders | Run cheapest honest screen under flat-15bps-side + clustered inference. |
| `set-jump-hazard` | set | strategy-registry | s1~ | registry:candidate | Port of the gold jump-hazard framework to SET: predict P(\|move\|>threshold) per index/sector/name; conditioned directional variants may follow the gold OPS-3330 pattern (vol foreca… | Run cheapest honest screen under flat-15bps-side + clustered inference. |

## 2. Speculation / Conjecture (11)

| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |
|---|---|---|---|---|---|---|
| `etoro` | brokerage | idea-register | s0~ | idea:parked | Catalogue eToro's tradeable universe and run our screens so a ready watchlist exists when account access returns. | Parked — revisit on eToro account access return. |
| `fx_intervention` | cross-asset | event-taxonomy | s0~ | event:verdict/MONITOR | n=40; BOT publishes NO intervention dates/amounts (bot.or.th net-FX page = single semi-annual aggregate; apigw dead; IMF WPFXI key-gated). Harves… | Keep harvesting (n=40); revisit once powered for pooled/cross-sectional test. |
| `index_review` | cross-asset | event-taxonomy | s0~ | event:verdict/MONITOR | n=567; Classic index effect real raw (+2.9%/-2.4% CAR) but placebo correction removes most; WEAK — plausible short-side only with borrow/recall ri… | Keep harvesting (n=567); revisit once powered for pooled/cross-sectional test. |
| `trading-meta-policy-chess-layer` | cross-asset | board-card | s0~ | board:review | Active Kanban card in column=review | Write falsifiable regime-switching spec + graveyard search before any backtest. |
| `intraday-chirp-tier-microstructure-match-4bb729` | intraday | board-card | s0~ | board:backlog | Active Kanban card in column=backlog | Audit set_intraday bar depth and run graveyard check against dead chirp-matched-filter-suite. |
| `seasonal` | macro | idea-register | s0~ | idea:parked | OPS-1743 gauntlet on H10 with the spliced 1991+ XAU series (n=426mo, ~34 Januaries vs sweep's 15): Jan-vs-rest diff falls to +1.49%/mo (p_placebo=0.035) and is ERA-CONCENTRATED —… | Parked — revisit 2027-12. |
| `dividend_declaration` | set | event-taxonomy | s0~ | event:verdict/MONITOR | n=7342; REAL anomaly but thin margin: cum-div ~10td pre-ex -> sell before ex = +0.86% gross vs ~0.70% RT cost. Second-order value only — post-fade… | Keep harvesting (n=7342); revisit once powered for pooled/cross-sectional test. |
| `dr80-us-stock-screen` | set | board-card | s0~ | board:backlog | Active Kanban card in column=backlog | Audit DR80 liquidity/history depth and decide whether to expand screen or park. |
| `rights_issue` | set | event-taxonomy | s0~ | event:verdict/MONITOR | n=185; Two anchors studied 2026-12-19, different lenses. Announcement anchor (79 rows, CAR vs matched+anchor placebos): mechanical KILL at m1p1 (+… | Keep harvesting (n=185); revisit once powered for pooled/cross-sectional test. |
| `trading-pairs-hedged-groups-explore` | set | board-card | s0~ | board:review | Active Kanban card in column=review | Define universe, borrow constraints, and spread hypothesis; file TRL stage-0. |
| `political-alignment-vi-interaction-join` | vi | board-card | s0~ | board:backlog | Active Kanban card in column=backlog | Check sample size of political-alignment x VI join before pre-registering test. |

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
