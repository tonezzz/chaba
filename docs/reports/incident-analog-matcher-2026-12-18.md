# Incident→analog matcher — pipeline build + first walk-forward backtest (OPS-2559)

**Date:** 2026-12-18 · **Card:** ops-incident-analog-matcher
**Trigger:** Tony idea 2026-12-15 (expanded) — "when an incident occurs,
relate it to history, match with PROVED theories, get ahead of the wave
and jump off at the right time. Everything backtested, number-supported."

## TL;DR

- **The matcher is built and runs end-to-end** —
  `experiments/incident-matcher/` fingerprints every cataloged event,
  retrieves strictly-past k-NN analogs, gates positions through a
  walk-forward "PROVED" test, and replays all **197 events / 1,320
  candidate trades** point-in-time. Code + generated `playbooks.yml` are
  committed; data artifacts are gitignored/regenerable.
- **Dependency gap, stated plainly:** OPS-2558 (geopolitical catalog +
  H1–H7 results) is still in backlog — its catalog does not exist, so the
  matcher ran on the catalogs that DO exist (96 tech-shock, 29+9 FDI,
  58 macro, 5 news). The geopolitical adapter + H1–H7 theory slots are
  wired and documented; they activate when OPS-2558 lands.
- **Walk-forward verdict: mechanically validated, economically thin.**
  The PROVED gate took **163 trades across 78 events** (per-event mean
  **+0.57% net excess**, hit 62.8%) — positive but regime-dependent
  (2021 −14.5%, 2022 −6.4% vs 2023–25 positive) and below what TH
  transaction costs leave for TH-side cells. **No cell earns
  "tradeable" status; three cells earn "paper-forward" status.**
- **Best cells (walk-forward + placebo):**
  `fdi-th-inbound-fade × power basket` (+2.67%/trade, t=3.11, hit 90%,
  placebo edge +8.5%, n=10 taken / 18 candidates) and
  `ts-announcer-fade` US (+1.91%/trade, placebo edge +2.9%, n=47).
- **Wave-riding answer to "when to jump in/off":** long-side event
  patterns are **front-loaded** — peer edge decays from +1.6% (t0 entry)
  to +0.7% by t0+2; fade patterns **persist** — announcer-fade peaks at
  t0+1 (+3.5%) and holds to ~+20d before decaying. Sprint for longs,
  drift for fades.

## 1. What was built

`experiments/incident-matcher/` (Python, pandas/numpy/yaml, stdlib fetch):

| file | role |
|---|---|
| `matcher.py` | fingerprint schema, catalog adapters (incl. OPS-2558 contract), k-NN analog distance, TH/US price+basket panels, groups.yaml ownership overlay |
| `theories.yml` | pattern/hypothesis registry — 12 patterns incl. reserved OPS-2558 H1–H7 slots; per-pattern `promote` thresholds |
| `run_backtest.py` | walk-forward replay: candidate ledger → PROVED gate → taken trades → placebo |
| `entry_timing.py` | entry-lag sensitivity (measurement) |
| `fetch_us_prices.py` | Yahoo adjclose cache → `data/us_prices/` (98/102 tickers; 4 misses = known delistings FSR/NKLA/UDC/VZIO) |
| `playbooks.yml` | **generated** catalog of proved cells (committed) |

**Point-in-time discipline** (the part that makes the backtest honest):
analog retrieval sees only events dated strictly before the query; the
PROVED gate sees only prior trades whose `exit_date` strictly precedes
the event date; regime features use trailing benchmark returns only.
Same-day events never see each other.

## 2. Catalog coverage vs the card's intent

The card's world is *incidents* (wars, sanctions, accidents, tax walls).
OPS-2558 was to build that catalog — it hasn't run yet. What exists:

| catalog | n | what it is | matcher role |
|---|---|---|---|
| tech-shock events (OPS-2490) | 96 | US tech announcements | role-level positions (announcer/peer/supplier/…) |
| FDI TH | 29 | inbound/outbound investment announcements | sector-basket positions via exposure matrix |
| FDI US | 9 | fab/battery capex announcements | sector-ETF positions |
| MOC trade releases | 58 | scheduled Thai trade prints + surprise sign | basket positions, follow/fade the surprise |
| news events | 5 | promoted news items | **0 candidates — all Dec-2026, exit window still open (correct, not a bug)** |
| geopolitical | 0 | OPS-2558 — pending | adapter ready |

Scheduled policy classes (BOT MPC, FOMC, SET review, Motor Expo) are
intentionally out of scope — already covered by the lab-event-window
fade/preposition studies; the same adapter pattern extends to them.

## 3. Backtest results

`python3 run_backtest.py --placebo 5` → `data/backtest_results.json`.

**Funnel:** 197 events → 1,320 candidate (event×pattern×instrument)
trades → gate evaluated 1,151 (pattern×group) cells → **115 proved** →
**163 trades taken** on 78 events.

**Taken portfolio:** per-trade mean **+0.75%** net (costs: TH 0.70% RT,
US 0.10% RT), hit 55.8%; **per-event** (mean across an event's
instruments — the honest "one incident = one bet" view) mean **+0.57%**,
hit 62.8%, sum +0.44 over ~5.5y.

**Regime dependence (card caveat confirmed):** per-event-year means —
2020 +5.7% (n=6), 2021 **−14.5%** (n=5), 2022 **−6.4%** (n=7),
2023 +1.4% (n=35), 2024 +2.3% (n=37), 2025 +1.1% (n=58), 2026 n=1 −15%.
The edge is a 2023–25 phenomenon; it evaporated in the 2021–22 bear.

### Per-cell results (taken trades)

| cell | n | mean net | t | hit | placebo edge | verdict |
|---|---|---|---|---|---|---|
| fdi-th-inbound-fade × basket:power | 10 | **+2.67%** | +3.11 | 0.90 | **+8.5%** | paper-forward ★ |
| ts-announcer-fade × role:announcer (US) | 47 | +1.91% | +0.87 | 0.64 | **+2.9%** | paper-forward ★ |
| ts-supplier-long × role:supplier (US) | 48 | +1.93% | +1.52 | 0.60 | +0.2% | beta, not alpha |
| ts-peer-long × role:peer (US) | 43 | −1.26% | −0.58 | 0.42 | +1.3% | walk-forward FAILED |
| macro-th-surprise-follow × suppliers/elec | 8 | −2.6% | — | 0.13 | +1.6% | dead (cost) |
| fdi-th-inbound-long × banks | 1 | −9.3% | — | 0 | −1.6% | noise |

Placebo = same instrument/side/window at random nearby dates
(±60td, ±14d excluded around catalog events, 5 draws/trade).

### The two cells worth keeping

**`fdi-th-inbound-fade × power`** — short the power basket 1 day after
inbound FDI announcements, exit +20d. Full-sample group stats: n=18,
+2.4%, **t=3.49, hit 88.9%**; decay scan shows the drift *grows* to
+7.8% at +60d (t=3.57) — a slow underperformance, not a spike. Context:
the same events' LONG side on power is −3.8% (t=−5.53, hit 11%) — the
signal is robust in sign. Plausible mechanism: FDI announcements
cluster in capex-boom windows that mean-revert; power names are the
most rate/capex-sensitive link in the chain. **Caveats:** n=18
candidates total, concentrated in the 2024–25 FDI wave; ~30 basket
cells tested for this pattern alone (multiple-comparison exposure);
TH has no retail short — the actionable form is *avoid/underweight
power-linked names into FDI announcement clusters*, or the hypothetical
short for sizing only.

**`ts-announcer-fade`** — short the announcing ticker t0+1 → +20d.
Full-sample n=77, +3.5%, t=2.01; walk-forward n=47, +1.9%; placebo edge
+2.9% — the only US cell where real AND placebo-adjusted are both
positive with meaningful magnitude. Consistent with OPS-2490's
sell-the-news finding, now confirmed under a stricter entry convention
and walk-forward gating.

### Cells that failed honestly

- **`ts-peer-long`** — the OPS-2490 headline result (+3.3% peers)
  **did not survive walk-forward**: promoted on trailing stats, then
  lost −1.26%/trade. Likely cause: OPS-2490 measured CAR from t0
  (including the announcement-day pop); entering at t0+1 close misses
  the front-loaded part — the entry-timing scan confirms the peer edge
  decays ~60% by lag2. Lesson: *theory proved on CAR windows ≠ proved
  on tradeable entry timing.*
- **`ts-supplier-long`** — +1.9% taken but placebo edge only +0.2%:
  the profit is window beta (suppliers rose in 2023–25 anyway), not
  event alpha. OPS-2490's "suppliers flat" was closer to right.
- **`macro-th-surprise-*`** — both directions lose net: gross edge
  ~+0.3% < 0.7% TH round-trip cost. The surprise sign does not clear
  Thai trading costs at a 20d horizon — a clean kill, not a maybe.
- **`fdi-us-*`** — n=19 candidates, never enough trailing proof;
  nothing promoted. Underpowered, not disproven.

## 4. Wave-riding rules — measured, not guessed

`entry_timing.py` + decay scan (full-sample, net of cost, exit +20d
unless noted):

| pattern | lag0 | lag1 | lag2 | best exit |
|---|---|---|---|---|
| ts-peer-long | **+1.59%** | +0.98% | +0.68% | +40–60d (+2.4%) |
| ts-announcer-fade | +2.31% | **+3.46%** | +2.93% | ~+20d (+3.5%), decays by 60d |
| ts-supplier-long | +2.51% | **+3.08%** | +2.45% | grows to +60d (+7.3%, t=3.2) |
| fdi-th-inbound-fade (all baskets) | +0.18% | +0.23% | +0.49% | power cell only |
| macro-th-surprise-follow | −0.40% | −0.43% | −0.53% | dead at all lags |

**Rules that survived measurement:**

- **Sprint for longs, drift for fades.** Long-side event exposure must
  be on within ~1 trading day of the event — by t0+2 most of the edge
  is gone (peer: −57%). Fade/short patterns are entered at t0+1 (the
  confirmation day — you don't need to beat the headline) and ridden
  ~20 trading days before the drift mean-reverts.
- **"Getting ahead" is anticipation, not prediction.** OPS-2490 showed
  +1.9% pre-event run-up vs ~0% placebo — for scheduled/telegraphed
  events the position must precede the event; for unscheduled incidents
  the first credible signal is t0+1 close (announcement confirmed,
  day-0 noise filtered). The matcher encodes exactly this: `entry_lag`
  per pattern, chosen from this decay table — lag1 for fades, lag0–1
  for longs where feasible.
- **Exit at drift-end, per pattern class:** fades ~+20d; slow-drift
  patterns (supplier, power-fade) keep accruing to +40–60d — but longer
  windows import more regime risk; +20d is the conservative default,
  +40d the measured optimum for the drift cells.

## 5. Playbook catalog

`experiments/incident-matcher/playbooks.yml` (generated, committed):
three cells at `proved_walkforward` — the two ★ cells above plus
`ts-supplier-long` (kept but flagged beta-not-alpha by its +0.2%
placebo edge); six further cells recorded `thin` with their failure
stats so the next catalog growth re-tests them honestly.

## 6. Honest caveats (pre-registered kill criteria — status)

| caveat from card | status in this run |
|---|---|
| small-n per analog class | confirmed — best cell n=18 candidates; nothing clears Bonferroni-grade significance across ~1,150 cell evals |
| regime dependence | confirmed — edge is a 2023–25 phenomenon; 2021–22 negative |
| anticipation ≠ prediction | confirmed & quantified — longs must enter ≤t0+1; pre-event drift documented upstream |
| paper-track only | held — no live trading claims; shorts are hypothetical/prize-sizing |
| backtest-first, kill losers | held — peer-long, macro-surprise, supplier-as-alpha all killed or downgraded by the walk-forward gate itself |

## 7. What's next (carded implicitly by pending slots)

1. **OPS-2558 lands** → drop its catalog at
   `experiments/incident-matcher/catalog/geopolitical_events.jsonl`,
   define H1–H7 patterns in `theories.yml`, rerun — the matcher is
   ready; the binding constraint remains catalog density, same as every
   sibling study.
2. **Forward paper track:** log matcher outputs on new catalog events
   (news pool is already accumulating) — the real test of walk-forward
   discipline is live, not replayed.
3. **v2 sizing:** position size ∝ trailing hit-rate × |mean excess|
   (scaffolding exists in trailing_stats; not wired).
4. **Exit-at-drift-end rule:** replace fixed +20d with a rolling
   abnormal-return termination rule for the drift cells.

## Reproduce

```bash
cd experiments/incident-matcher
python3 fetch_us_prices.py     # once (~100 Yahoo tickers)
python3 run_backtest.py --placebo 5
python3 entry_timing.py
```

TH data path: `$INCIDENT_MATCHER_TH_DATA` (default
`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data` on
tony-dell — `set_pit_stocks/`, `usd_thb.csv`).
