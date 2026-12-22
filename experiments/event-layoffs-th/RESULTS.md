# OPS-2698 — Thai factory closures / layoffs / labor events: first-pass results

Card: `docs/ssot/kanban/cards/event-study-thai-factory-closure-layoff-2ad7f3.yml`
Catalog: `catalog/events.jsonl` — 10 events, 2019-09 → 2025-11
Method: `analyze.py` — per-event explicit ticker groups, EW mean daily excess
log-return vs SET index, CAR windows + 400-day seeded placebo.

## Critical data limitation

Only **1 of 10 events has a directly measurable listed company** (KCE).
APEX and SMET — the two biggest documented layoff events — are NOT in the
295-ticker PIT universe. All other events are private/MNC subsidiaries
(Panasonic, Suzuki, AGC, Arçelik, unnamed Amata tenants). Thai labor events
are not SET disclosure items (verified: zero hits for layoff/closure keywords
in the SET news index). Everything below is sector read-across.

## Results — the pattern is regime-dependent, not uniformly negative

### COVID electronics wave (2020) — V-shape, layoffs marked the bottom

| event | basket | day0 | m5p5 | m5p20 | m5p60 |
|---|---|---|---|---|---|
| LAY-0010 systemic emergency (2020-03-26) | etron | −0.71% | −8.61% | −8.02% | +12.66% |
| LAY-0002 SMET closure (2020-04-19) | etron | −0.98% | −1.72% | +11.85% | **+40.81%** |
| LAY-0003 KCE KCEI closure (2020-05-05) | affected=KCE | **−7.18%** | +6.49% | +16.11% | **+56.61%** |
| LAY-0004 Panasonic 800 layoffs (2020-05-21) | etron | −1.47% | +6.26% | +0.14% | +46.48% |

KCE dropped −7.2% on the closure headline then V-recovered to +56.6% excess
by m5p60 — the market read it as COVID-trough cost-cutting, not distress.
Electronics sector bottomed late-March 2020; every subsequent layoff
headline coincided with the recovery.

### 2024-25 industrial/auto slump — persistent negative drift

| event | basket | day0 | m5p5 | m5p20 | m5p60 |
|---|---|---|---|---|---|
| LAY-0008 AGC closure (2024-05-07) | industrial | −0.67% | +0.92% | +1.40% | −11.98% |
| LAY-0005 Suzuki ends Thai output (2024-06-07) | auto | −1.07% | −4.92% | **−10.37%** | **−28.45%** |
| LAY-0007 Amata tenant closure (2024-07-10) | industrial | −0.84% | −3.04% | −8.04% | −5.14% |
| LAY-0006 Suzuki layoff letters (2025-02-07) | auto | −0.42% | +3.78% | +7.79% | −1.50% |
| LAY-0009 Arçelik Rayong halt (2025-11-21) | home | −2.82% | −6.91% | −9.69% | −14.93% |

Auto-parts basket kept bleeding after Suzuki news (−28% m5p60) — Thai
auto was in structural decline (EV transition + Chinese competition + weak
domestic demand) and each closure headline confirmed it. Industrial-estate
basket also drifted negative.

## Hypothesis verdicts

- **H1 affected −CAR persisting m5p20: REJECTED for the one measurable
  case** — KCE +16.1% m5p20. Sector-level: mixed (auto/industrial negative,
  etron-2020 positive).
- **H2 peers ambiguous: CONFIRMED ambiguous** — etron basket +14.7% m5p20
  after KCE news (capacity reallocation read as positive for survivors);
  auto basket −10.4% after Suzuki (sector-wide demand fear).
- **H3 systemic vs idiosyncratic: SUPPORTED descriptively** — the COVID
  systemic wave (LAY-0010) shows crash-then-recovery; 2024-25 idiosyncratic
  closures cluster in already-weak sectors with persistent drift.
- **H4 stimulus overlap: untested** — no stimulus-event co-occurrence
  flagged in catalog.

## The real finding — selection bias, not event alpha

Layoff/closure news clusters where conditions are ALREADY bad (auto 2024-25,
electronics COVID). Negative post-event CARs likely measure sector beta /
continued deterioration, not news alpha. The one clean counter-example
(KCE COVID) shows crisis-era closures can mark bottoms. **Layoff headlines
are a coincident indicator of sector stress, not a leading signal.**

## Caveats

- n=10 but only 1 company-level; 9 sector read-across events
- Events cluster in two eras (COVID-2020, industrial-slump-2024-25) —
  era confound is the dominant effect
- Placebo m5p20 dispersion ±10.9% — individual cells are mostly noise;
  only cluster-level consistency is informative
- Kill criterion (<10 events): borderline met at exactly n=10, but
  effective independent observations ≈ 2 era-clusters

## Verdict

**Inconclusive-to-negative as a signal; valuable as a sector-stress gauge.**
Do not trade layoff headlines directly. The durable output: closure news
in a weak sector = confirmation of ongoing decline (auto-parts basket
−28% m5p60 post-Suzuki is the poster child). If revisited, needs a proper
news-archive harvest (GDELT Thai-language queries) to reach n≥30 with
better era coverage.
