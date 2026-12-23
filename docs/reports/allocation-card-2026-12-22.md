# Allocation report card — 2026-12-22 (KNB-3096)

Consolidated request from Tony: overnight re-eval of the 5 SET picks,
gold & USD view, VI-book top-3. Distilled version sent to ChabaGold TG.

## 1. SET near52w picks — overnight re-eval (yahoo daily, 2026-12-22)

| pick | price | vs 52w hi | verdict |
|---|---|---|---|
| SCB | 154.00 | −2.8% | intact |
| TU | 14.20 | −1.4% | intact |
| CBG | 66.75 | **0.0% (new high)** | intact |
| BDMS | 20.40 | −3.8% | intact |
| CHG | 1.66 | **−8.3%** (was −3.3% on 12-14) | weakening |

4/5 intact; CHG is drifting away from its high — swap candidates from
the same liq10m book: BJC (−2.3% on 12-14), EGCO (−1.5%). Action:
review at next monthly rebalance; no emergency.

## 2. Gold & USD

**Current state:** Tony holds 51 BG via YLG (~฿3.42M cost, mark ~฿3.03M
= −11.4% THB / −16.6% USD basis). Machinery verdict (gold-book-recovery
2026-12-19): HOLD — no trigger armed, floor ฿60,750/BG.

**If adding to both:**
- Gold_THB cheapest retail: YLG Gold Wallet ~0.12% RT (measured);
  portfolio-native: GLD.BK ~0.5%/crossing + 0.82%/yr fee.
- USD leg: no validated USDTHB timing edge in our scans (BOT-MPC null,
  lead-lag contemporaneous) — USD is a diversifier, not a signal.
  gold_THB already embeds USDTHB, so a gold_THB position IS partly a
  USD-long already.
- Risk: gold ~12–15% ann vol, gold_THB ~15–18%; −30% gold drawdowns
  are historical fact (2022). Sleeve sizing ≤10–15% of portfolio;
  the flat-sleeve research (+650pp context) argues gold_THB belongs
  *counter-cyclical to SET flat regimes*, not as a standalone chase.

## 3. VI book top-3

`pit:rank` ∩ `current80:rank` consensus (score date 2026-09-30, both
universes, most liquid): **PTTEP, KBANK, TISCO**. Equal-weight book of
21; quarterly rebalance; sim excess +47pp/4.5y but Sharpe only 0.48 —
this is a fundamental-value diversifier, weaker risk-adjusted than the
near52w momentum book. Note: the 300k live pilot ledger is still
0/21 pending fills — these are sim selections.

## Consolidation notes

- SET picks overlap VI book on KBANK/BDMS — intentional cross-strategy
  confirmation, but count exposure once.
- No duplicate report found; nearest neighbors are
  `vi-rank-pilot-2026-12-18.md` (pilot status) and
  `gold-book-recovery-2026-12-19.md` (position state) — this card
  links rather than duplicates them.
