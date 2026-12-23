# Scheduled-events anomaly 1 — SET index reconstitution

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha (OPS-2609)
**Canonical deliverable:** `docs/reports/set-index-reconstitution-2026-12-16.md`
+ `.json` (card OPS-2624 / set-index-reconstitution-event-study)
**Eval code:** `experiments/gold-thb-usd-causality/research/set_recon_event.py`

This anomaly was fully tested by a same-program sibling dispatch
before this card ran; this file records the verdict for the
OPS-2609 anomaly checklist. Numbers below are quoted from the
canonical report/JSON.

## Verdict (carried forward): WEAK — short-side only

- **Raw CARs show the classic index effect** (published era 2015+,
  n≈290 adds / 277 drops): adds **+2.9%** announcement-window CAR
  (t=4.2), drops **−2.4%** (t=−3.9); review-clustered t = +3.7 / −3.0
  over 48 reviews. Volume response real: 1.6–1.8× median dollar
  volume days 0–5.
- **Placebo correction removes most of it.** Per-event placebo
  (same symbol, same year, random dates): adds +0.8% (t=1.2),
  drops −1.0% (t=−1.5) — index adds are already-momentum names
  (+1.5% abnormal in the 10d *before* announcement), drops already
  fading.
- **Tradeable variant** (buy adds / short drops, enter day-after-
  announcement open, exit effective close, net 0.15%/side +
  3.5%/yr borrow): **+1.65%/review combined, t=3.2, 71% positive,
  n=48 reviews** — but placebo-corrected per-position alpha only
  ~**+0.6% combined** (drops +0.9% t=1.9, adds +0.2% n.s.).
- **Regime conditioning:** shorting drops earns in BOTH regimes,
  strong only when SET mom6<0 (+3.8%/event, t=5.0); buying adds
  only works in mom6>0.
- Adds show pre-announcement drift (+1.5% abnormal in 10d before)
  and an effective-window *give-back* (car_eff_0_10 −2.6% for
  SET50 adds) — the pop is sold into the effective date.

## Assessment vs card spec

Timing is known (semi-annual reviews, announced ~2–4 weeks pre-
effective) and the machinery ([pre,post] windows, placebo,
per-name splits, PIT prices) was applied exactly as OPS-2609
prescribes. Edge survives costs only in thin form, concentrated
in the short leg with borrow/recall risk — verdict: plausible
input to a reconstitution-timing overlay or gated LS book, **not
a standalone candidate**.
