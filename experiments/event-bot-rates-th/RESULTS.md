# BOT MPC rate decisions — first-pass results (unplanned card-free study)

Catalog: `catalog/events.jsonl` — 206 MPC decisions 2000-05 → 2026-10
(direction: 141 Hold / 34 Raise / 31 Cut; source: BOT official XLSX
`table-mpc-*.xlsx` — exact dates + decisions + votes, not reconstructed).
Groups: banks (BANK+INSUR, n=16), property (PROP+CONMAT, n=42),
fin-other (FIN, n=21). CAR = EW excess log-return vs SET index.
Analyzer + 400-day placebo (n=247,200 placebo cells).

## Headline: decisions are priced in — ~zero day0 reaction

| window | Raise → banks | Cut → banks | Hold → banks |
|---|---|---|---|
| day0 | +0.18% | **−0.43%** | +0.06% |
| m1p1 | +0.25% | −0.25% | +0.02% |
| m5p20 | −0.06% | +0.78% | −0.21% |
| m5p60 | −1.12% | +0.40% | +0.09% |

Perverse signs where any exist (cuts *hurt* banks day0, hikes don't);
all cells within placebo dispersion (day0 p10/p90 ≈ ±1%).
Property shows no hike-sensitivity either (+0.06% day0 on raises).

Only suggestive cell: fin-other basket −4.54% m5p60 after raises vs
+0.98% after cuts — but n=34/31, mixed-basket, likely confounded by
the 2022-24 hiking cycle coinciding with SET weakness.

## Interpretation

BOT statements land 14:00 ICT, ~2.5h before SET close — yet day0 CAR ≈ 0.
Thai MPC decisions are heavily telegraphed (BOT communication framework +
forward guidance since ~2015); the *decision* carries no surprise, so no
CAR. Any policy signal lives in the statement/minutes text (NLP territory),
not the rate action itself.

## Caveats

- No consensus-surprise measure — a "hold" that was expected differs from
  a "hold" that surprised; both pooled here
- Sector baskets EW, beta~1 assumption; banks basket includes insurers
- 2000-2010 era had different communication regime (8→6 meetings/yr
  transition 2025) — pooled across regimes
- Special/unscheduled MPC meetings excluded (scheduled only)

## Verdict

**NULL — do not trade MPC decision days.** Cleanest possible negative:
206 events, zero detectable CAR. If revisited, the right design is
text-based (statement tone vs prior meeting) not action-based.
