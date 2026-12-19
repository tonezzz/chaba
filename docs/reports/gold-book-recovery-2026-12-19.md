# Gold book recovery study — 2026-12-19

Card `lab-gold-book-recovery-study` (OPS-2652), dispatch
`25691219-123804-tony-approved-chat-2026-12-19-` on tony-dell.
**Deliverable: ANALYSIS + ADVISORY. No trades, no orders, no auto-posts.**
All position/state files read-only; `gold_position.json` not edited.

Marks used: GC=F / USDTHB daily closes through **2026-12-18**
(`experiments/gold-thb-usd-causality/data/`, exec checkout) plus the
**live YLG public board quote 2026-12-19 12:43 ICT**
(`bar96.tin 59,300 / tout 59,385 THB per BG`, spot ~3,656.5, FX ~34.28).
watch.py convention throughout: `BG_OZ = 0.4729`,
`usd_bg = xau*0.4729`, `xau_thb_bg = xau*thb*0.4729` (fine-gold parity,
no dealer spread — see Caveats).

## 0. Headline

| metric | value |
|---|---|
| Book | **51.0 BG**, 23 held lots (YLG stmt-verified) |
| Cost — as filed | $107,942.26 → avg **$2,116.51/BG** (see §1 flag) |
| Cost — corrected | **$106,280.09 → avg $2,083.92/BG** |
| THB cost basis | **฿3,420,203** → avg ฿67,063/BG (eff purchase fx 32.18) |
| Mark (parity, Fri close) | USD/BG $1,737.95 · XAU-THB ฿59,421/BG |
| Mark (live YLG board, Sat) | ฿59,300/BG sell-out |
| GATA floor | ฿60,750/BG → **−2.19% parity / −2.39% live** |
| P&L USD-basis | **−$17,644 (−16.6%)** |
| P&L THB-basis | **−฿389,748 (−11.4%)** parity · −฿395,903 (−11.6%) live |
| Mechanical state | sell_window OFF · regime neutral · floor below · zone unknown · armed |
| Machinery verdict | **HOLD is the only consistent state** — no trigger is armed (§5) |

The card's "−18%" used the as-filed cost; corrected it is **−16.6% USD /
−11.4% THB**. Direction unchanged: deep underwater, recovering needs
XAU ~$4,150 (THB basis) to ~$4,407 (USD basis).

## 1. Data-quality flag — `buy_lots` stale `usd_total` (cost overstated $1,662)

`gold_position.json` → `buy_lots` entry `B-20251006-905` (2025-10-06)
records `bg: 1.1, usd_bg: 1846.85, usd_total: 3693.70`. The stmt-verified
`ylg_ledger.jsonl` says the order was **2.0 BG / $3,693.70**.

Reconciliation: 2025 tranche = 67 BG bought, Dec-2025 sells = 47 BG.
The "late" tranche (orders from 2025-10-08 on) totals 46.1 BG — so the
Dec sells consumed all of it **plus 0.9 BG of the early tranche**. The
curator correctly shrank 905 to its 1.1 BG remainder but left
`usd_total` at the full-order value. Correct held cost for that lot =
1.1 × 1846.85 = **$2,031.54**, not $3,693.70.

- Held BG is unaffected: 51.0 (matches daily statement).
- Held cost: $107,942.26 → **$106,280.09** (−$1,662.17, −1.5%).
- Avg cost: $2,116.51 → **$2,083.92/BG**; the position-file `note`'s
  "avg $2,116.51" inherits the bug.
- Uncertainty ±~$110 (which early-tranche order the 0.9 BG sell relieved
  — LIFO points to 905 itself @1846.85).
- `cost_basis_audit.py` cannot catch this: it checks held-bg sum vs
  `position_bg` and `usd_bg`-vs-parity, never `usd_total` vs
  `bg*usd_bg`. **Recommend a one-line fix in the file (sync-owned — not
  edited here) and/or an audit check `usd_total ≈ bg*usd_bg`.**

## 2. Q1 — Floor map

Floor mechanics verbatim from `live/watch.py`:

```python
xau_thb_bg = xau_now * thb_now * BG_OZ          # BG_OZ = 0.4729
cur_fl = "above" if xau_thb_bg >= FLOOR_THB_BG else "below"
FLOOR_THB_BG = POS["floor_thb_bg"]              # 60,750
```

Floor is a **tracked state, not an action trigger** — it only fires a
Telegram alert on transition. The floor line in the (XAU, USDTHB) plane
is `xau*thb = 60,750/0.4729 = 128,462.7`:

| XAU (GC=F) | USDTHB needed for floor |
|---|---|
| 3,400 | 37.78 |
| 3,600 | 35.68 |
| 3,675 (now) | **34.96** |
| 3,700 | 34.72 |
| 3,800 | 33.81 |
| 4,000 | 32.12 |
| 4,140 (RBA avg) | 31.03 |
| 4,400 | 29.20 |

Current (3,675.1, 34.19) sits **+2.24% below** the line — identical %
distance via either leg alone (XAU → 3,757.3, USDTHB → 34.955), because
the floor is a pure product.

**Which leg moves the needle: gold USD, decisively.**

- USDTHB > 34.955 has not printed since **2024-08-15**; > 34.85 (weak
  regime) zero times in the last 252 sessions. The THB leg is pinned.
- XAU +2.24% is routine: the last-20d range (3,535–3,834) already spans
  the 3,757 trigger; P(5d composite rise >2.24%) ≈ 11.8% of days.
- Vol: XAU 20d σ ≈ 1.40%/d (22% ann) vs USDTHB 0.34%/d (5.3% ann) —
  gold reaches the gap ~4× faster in vol terms.
- Regime interplay: at XAU < ~3,686 the floor can only be regained via
  USDTHB > 34.85 = **weak-baht regime, which blocks sell_window**
  (`thb_now <= pt.REGIME_HI` fails). A gold-led recovery keeps regime
  neutral and keeps the sell trigger eligible — another reason the gold
  leg is the operative path.

Floor history: only **2 above-floor episodes in 3,159 days** —
2025-10-06 → 2026-11-17 (>13 months) and 2026-12-06 → 12-09. Current
below-floor streak: ~8 trading days (since ~Dec-10), driven by gold's
pullback (XAU −28% from the 5,318 ATH of 2026-01-29) more than FX.
All-time max XAU-THB/BG ฿78,797 (2026-03-02, +30% over floor).

## 3. Q2 — Basis split (THB vs USD)

Cost was incurred in THB→USD conversions at an effective **fx ≈ 32.18**
(bought when the baht was stronger: monthly eff-fx 31.6–33.9). Current
USDTHB 34.19–34.28 — the baht is ~6.2% weaker than the average purchase
rate. Proceeds settle **THB-direct** (Paotang rail; `usd_lots` empty).

- USD-basis return = `usd_bg_now / avg_cost − 1` = 1,737.95/2,083.92 − 1
  = **−16.6%** (FX-independent).
- THB-basis return = `xau_thb_bg_now / (avg_cost × fx_purchase) − 1`
  = 59,421 / 67,063 − 1 = **−11.4%**.
- THB-basis equals USD-basis iff USDTHB = eff purchase fx = **32.18**.
  Now 34.19+ → **THB basis is BETTER by the FX gap** — baht weakness
  *helped* recovery by ~฿214k vs what the USD P&L would imply.
- THB-basis breakeven: XAU **≈ 4,148** at thb 34.19 (needs +12.9%);
  at current XAU it would need USDTHB **38.6** (unreachable near-term).
- USD-basis breakeven: XAU **4,407** (+19.9%) regardless of FX.

Net: the book's *economic* (THB) hole is ~฿390–396k, not the ~$17.6k
the USD view suggests at today's FX. Baht strength back toward 32–33
would *hurt* the THB mark (each −1.0 USDTHB ≈ −฿88k on the book).

## 4. Q3 — Lot-level

23 held lots, corrected per-lot cost (bg × usd_bg). Marks at
XAU 3,675.1 / USDTHB 34.19 (USD/BG $1,737.95):

| cluster | BG | avg $/BG | XAU-equiv BE | P&L now | BE needs XAU |
|---|---|---|---|---|---|
| Sep–Oct 2025 (12 lots) | 20.0 | $1,808 | ~3,824 | −$1,404 (−3.9%) | ~3,824 |
| **Mar 2026 (8 lots)** | **19.0** | **$2,431** | **~5,141** | **−$13,172 (−28.5%)** | **~5,141** |
| May 2026 | 5.0 | $2,083 | ~4,405 | −$1,725 (−16.6%) | ~4,405 |
| Aug 2026 | 2.0 | $2,160 | ~4,568 | −$844 (−19.5%) | ~4,568 |
| Nov 2026 | 5.0 | $1,838 | ~3,886 | −$499 (−5.4%) | ~3,886 |

- **Deepest underwater:** the Mar-2026 cluster — 19 BG (37% of book)
  bought at XAU ~5,033–5,287, i.e. within days of the 5,318 ATH.
  Needs XAU ~5,141 (+39.9%) to break even — above every price since
  mid-March.
- **Near breakeven:** the Sep–Oct-2025 cluster — 20 BG at XAU-equiv
  ~3,824, only −3.9% away; at XAU 3,800 (within the last-20d range)
  5 BG turn profitable, at XAU 4,000 **25 BG (half the book)** do.
- Only **1.0 BG** (the 2025-09-12 lot @1725.59) is profitable today
  (+0.7%).

**Does lot-level treatment change recovery math? Yes — but only the
accounting, not the cash.** BG is fungible at YLG; "which lot" is a
ledger convention (FIFO/LIFO/avg — `costbasis.py` gives remaining-cost
$104.8k/$107.1k/$104.1k, unrealized −$15.5k to −$18.5k at $1,738; all
agree: deep underwater). What changes is *which tranche's economics a
sale is booked against*:

- **Harvest cheap-first** (Sep–Oct+Nov, 25 BG) at XAU 4,000: proceeds
  $47,290 vs cost $45,352 → realizes ≈ **+$1.9k**; the remaining 26 BG
  (Mar/May/Aug) avg cost rises to $2,343 → book BE moves to XAU ~4,954.
  Better realized P&L, worse remaining-book optics.
- **High-cost-first** (Mar cluster) at XAU 4,000: books ≈ **−$10.3k**
  realized; remaining 32 BG avg drops to ~$1,878 → BE ~3,970. Worse
  reported P&L, faster statistical recovery.
- **Proportional:** avg stays $2,084 → BE XAU 4,407.

Lifetime context (USD cash basis, `ylg_ledger.jsonl`): gross buys
$254,811 (128 BG) − sell proceeds $157,111 (77 BG) + current value
$88.6k → net ≈ **−$9.1k (−3.6%) on deployed capital**. The past sells
*were* profitable (+$6–9k realized, convention-dependent) — they just
can't offset a 19-BG core bought at the top.

Advisory read: the cash is identical either way; the choice is whether
to bank the recoverable half early (cheap lots) or keep optionality on
the deep core. Neither changes the price level needed to fix the whole
book (~XAU 4,150 THB-basis / 4,407 USD-basis).

## 5. Q4 — Regime hold/wait: is "do nothing" mechanically correct?

**Yes.** Verified against `watch.py` + `my_gold.py`:

- watch.py is **alert-only** — it sends Telegram on state *transitions*
  and writes `watch_state.json`; nothing in the pipeline places or
  suggests orders automatically. `my_gold.py` only re-renders the wiki
  page on state change / >20h.
- Current tracked states (`watch_state.json` 2026-12-19 07:32 ICT):
  `sell_window: off, zone: unknown, floor: below, regime: neutral,
  usd_convert: na, usd_deadline: na`, `armed: true`.
- sell_window verbatim:
  `sell_win = bool(r5 > SPIKE and thb_st == "above" and thb_now <= pt.REGIME_HI)`
  with `SPIKE=0.03`, `REGIME_HI=34.85`, `MED_N=20`, `HYST_BUF=0.03`.
  r5 = −0.2% (watch convention) — nowhere near +3%.
- `zone()` returns "unknown" because `asks: []` — **no working orders
  exist**, so no order-zone alerting is possible either.
- `usd_convert`/`usd_deadline` are `na` because `usd_lots` is empty
  (Dec proceeds settled THB-direct) — the 21-day conversion machinery
  is dormant.
- `my_gold.py suggestion()` currently returns **HOLD** — "no signal —
  keep asks working, wait for next setup" (text slightly stale: there
  are no working asks).
- The paper strategy itself (`paper_trade.py`, 1-bar unit) is **LONG
  and underwater**: bought 2026-12-10 @ ฿59,944/BG, mtm −฿559/bar; its
  prior round-trip (Sep→Nov) lost −16.9%. The rule set has **no
  stop-loss** — it only sells into +3%/5d spikes with cooperative THB.
  Holding through drawdown *is* the designed behavior.

What flips the state (per the grid in §6):

- **SELL call arms** only if gold prints r5 > +3%/5d while
  `thb_state=="above"` (USDTHB > ~33.97) and `30.90 ≤ USDTHB ≤ 34.85`.
  In the scenario grid that means the XAU 4,000/4,140 rows at
  USDTHB 33.5–34.19 — *except* 33.5 sits below med20 → thb_state
  "below" → blocked; effectively only the 34.19 column qualifies.
- **BUY-bias** appears if r5 ≤ 0 while USDTHB < ~33.90 — the low-XAU /
  33.5 cells. For a holder the wiki text reads "don't sell; add in
  clips only if you want more."
- **USDTHB > 34.85** (weak regime): sell_window blocked *even on a
  gold spike* — the strongest THB-price recoveries coincide with the
  regime that disables the trigger.
- Floor crossing above/below only changes an alert label; nothing
  downstream consumes it.

## 6. Q5 — Scenario table (51 BG, parity convention)

Cell = `USD/BG | THB value | THB P&L% vs ฿3.42M cost | floor distance%`
(* = above the ฿60,750 floor). THB P&L uses the corrected ฿3,420,203
cost basis; USD P&L% = `51×usd_bg / $106,280 − 1`.

| XAU \ USDTHB | 33.50 | 34.19 | 35.00 |
|---|---|---|---|
| **3,600** | $1,702 · ฿2.91M · −15.0% · −6.1% | $1,702 · ฿2.97M · −13.2% · −4.2% | $1,702 · ฿3.04M · −11.1% · −1.9% |
| **3,700** | $1,750 · ฿2.99M · −12.6% · −3.5% | $1,750 · ฿3.05M · −10.8% · −1.5% | $1,750 · ฿3.12M · −8.7% · **+0.8%*** |
| **3,800** | $1,797 · ฿3.07M · −10.2% · −0.9% | $1,797 · ฿3.13M · −8.4% · **+1.1%*** | $1,797 · ฿3.21M · −6.2% · **+3.5%*** |
| **4,000** | $1,892 · ฿3.23M · −5.5% · **+4.3%*** | $1,892 · ฿3.30M · −3.6% · **+6.5%*** | $1,892 · ฿3.38M · −1.3% · **+9.0%*** |
| **4,140** | $1,958 · ฿3.34M · −2.2% · **+8.0%*** | $1,958 · ฿3.41M · **−0.2%** · **+10.2%*** | $1,958 · ฿3.49M · **+2.2%** · **+12.8%*** |

USD-basis P&L% by XAU (FX-independent): 3,600 −18.3% · 3,700 −16.1% ·
3,800 −13.8% · 4,000 −9.2% · 4,140 −6.0%. USD-basis book breakeven
needs XAU ≈ **4,407**; THB-basis ≈ **4,148** at USDTHB 34.19.

Sell-window eligibility (needs r5>+3% on the path + thb_state "above" +
30.90≤thb≤34.85): only the **34.19 column** can produce a SELL call
(33.5 is below med20 → thb_state "below"; 35.0 is weak regime →
hard-blocked). The 35.0 column does show the largest THB P&L — baht
weakness helps the mark but disables the trigger.

**RBA-sale context** (`lab-news-event-stock-study` seed, 2026-12-15:
RBA sold 36t gold, ~half reserves, **avg US$4,140/oz**, A$7.2B to FX):

- XAU 4,140 is the **THB-basis breakeven zone** (−0.2% at 34.19, +2.2%
  at 35.0, −2.2% at 33.5) while still −6.0% USD-basis. A real sovereign
  seller distributed into exactly this level — precedent that 4,100+
  meets supply.
- At 4,140 the profitable lots are the 25 BG of Sep–Oct-2025 + Nov-2026
  clusters (+$3.6k combined on $49.0k proceeds); the Mar/May/Aug core
  (26 BG, avg cost $2,343 → XAU-equiv ~4,954) stays underwater until
  ~4,950.
- "Sell INTO that level if it returns?" — advisory, not instruction:
  it is the first level where (a) half the book is individually
  profitable, (b) THB cost basis roughly recovers, and (c) the
  sell_window machinery would very likely already be ON during the
  rally (if THB cooperates). The cost of selling there: book avg-cost
  recovery is abandoned — remaining core needs ~4,950–5,140. The cost
  of waiting: the RBA print is a live bearish-supply headline; if the
  market digests it, 4,140 could be a lower high. Both are Tony's call;
  the machinery only *alerts*.

## 7. Advisory draft for My-Gold-Portfolio (DO NOT AUTO-POST — for review)

Proposed wikitext section, matching `my_gold.py` render style. Suggest
appending after `== Strategy state ==`:

```wikitext
== Recovery study — 2026-12-19 (analysis, not advice) ==

* Cost basis corrected: 51 BG held, avg '''$2,083.9/BG''' (฿67.1k/BG THB-cost).
  buy_lots B-20251006-905 usd_total was stale by $1.7k (partial lot) —
  filed avg $2,116.5 overstates cost ~1.5%.
* Mark: XAU-THB ฿59.3k/BG (YLG board) vs GATA floor ฿60,750 → '''-2.4%'''.
  USD-basis -16.6% · THB-basis -11.6% (baht ~6% weaker than avg purchase
  fx 32.2 → THB view is the kinder one).
* Floor retest needs XAU ~3,757 (+2.2%) at current FX — the gold leg
  does the work; USDTHB >34.96 hasn't printed since 2024-08.
* Breakeven: THB-basis ≈ XAU $4,148 · USD-basis ≈ $4,407.
  XAU 4,140 = RBA avg-sale level ≈ THB-basis breakeven.
* Lot map: 20 BG Sep–Oct-25 near BE (XAU~3,824) · 19 BG Mar-26 deep
  (XAU~5,141) · 12 BG May/Aug/Nov mid. At XAU 4,000 the cheap 25 BG
  are profitable; Mar core needs ~4,950+.
* Machinery: sell_window OFF (r5 -0.2% << +3%), no working asks,
  regime neutral → HOLD is the only consistent state. Sell trigger
  arms only on a +3%/5d spike with USDTHB above med20 and ≤34.85.
```

## 8. Caveats & provenance

- **GC=F vs realizable**: futures trade ~+0.4–0.6% above YLG spot
  (KB `gold-trading-ylg.md`); bar96 RT spread ~0.12–0.28%. Real fills
  land ~0.5–0.7% below parity → all BE/floor distances shift ~+0.5%.
- **THB cost basis** uses usd_thb close on each buy date; actual
  Krungthai conversion ±~0.3% (two Dec slips verified ~33.9–34.1 vs
  mid ~34.0). eff fx 32.18 ± ~0.2 — conclusions robust.
- **buy_lots bug** (§1): corrected numbers used throughout; the
  position file itself is sync-owned and was NOT edited. The wiki
  cost-basis table (FIFO/LIFO/avg from `costbasis.py`) is unaffected —
  it reads `trades.jsonl`, not `buy_lots`.
- Live YLG board quote is the public Saturday quote; the in-app quote
  is unverified per KB. watch.py resumes alerting when GC=F reopens
  (currently SKIPping on stale feed — normal weekend).
- r5 differs by convention: watch snap −0.2% (5 completed daily bars
  back) vs pandas shift(5) −2.1% — both ≪ SPIKE +3%; immaterial.
- Scripts/data: analysis scratch `.dispatch-scratch/gold_book_analysis.py`
  (worktree); inputs `~/gold-eval/{gold_position,watch_state}.json`,
  `ylg_ledger.jsonl`, lab CSVs via exec checkout (read-only).
