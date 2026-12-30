# Dispatch outcome — bank-momfit-cluster-follow-through-is-th-b4ed92-spec-gap

Spec-gap remainder (gen=1) of `bank-momfit-cluster-follow-through-is-th-b4ed92`.
Uncovered item: "compute fwd5/fwd21 vs baselines from
set-sector-momfit-cluster-2026-12-22.json".

## Finding: fwd21 is a calendar-bound wait, not dispatchable work

- **fwd5**: already computed and merged by dispatch
  20261230-073513 (76abf6e3) — fire-5 EW **+2.72%** at 2026-12-29
  close, 5/5 positive, beats every `member_stats` baseline cell.
  Re-verified: data unchanged since that mark (latest close is still
  12-29; the 12-30 SET session was in progress at write time, tier
  panel thru 12-28 + Yahoo 12-29 top-up).
- **fwd21**: requires the 21st trading day after the 12-22 fire —
  mark date **~2027-01-21/22** (only Jan-1 holiday assumed). Only 5
  of 21 sessions have elapsed; the number **cannot exist yet**.
  No dispatch before mid-Jan can produce it.

## What this dispatch added (all computable now)

- **Interim fwd21-progress vs baselines** — accrued fire-5 EW
  +2.72% already exceeds the dn-regime fwd21 event mean (+1.12%)
  and is ~94% of the up-regime mean (+2.90%); sector accrued
  +2.57% equals the typical BANK cluster-day *full-horizon* fwd21
  (+2.55%, n=100).
- **Historical analog** from `cluster_days` in the eval JSON:
  conditioning on the observed sector EW fwd5 (+2.57% ≈ ≥+2.5%
  bucket) → BANK cluster-days n=23 mean fwd21 **+7.33%**/median
  +6.99% (82.6% positive); all-sector n=741 mean +7.99%; dn-regime
  pooled n=80 mean +7.33%. Wide dispersion (−8.8%…+25.1%) — a
  momentum-persistence prior, not a forecast; all 23 BANK analogs
  were up-regime (dn BANK n=3, so the dn pooled row is the honest
  regime proxy).
- **Scan state re-check** (thru 12-29): no new BANK members since
  BAY joined 12-29; 12-24/25/28 had zero BANK gainers; 12-29
  re-qualified BAY+KKP+TTB.
- Verdict unchanged: **persist — provisional (n=1)**.

## Deliverables

- `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.md`
  — new "Interim update — fwd21 progress" section (accrued-vs-
  baseline table + analog table + caveats).
- `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.json`
  — new `interim_fwd21_progress_2026-12-30_pm` block; `fwd21_status`
  updated with the delegation pointer.
- **Time-gated recheck card filed unarmed**:
  `bank-momfit-cluster-fwd21-recheck-2027-01-21` (OPS-3769,
  backlog, `action.status` unset = idle/not claimable) — full mark
  procedure, member list, baselines, and verdict rule in its spec;
  release with `do=queue` on/after 2027-01-21 ICT.
- Card comms posted on this card and the parent chain.

## spec_coverage

```yaml
spec_coverage:
  - item: "compute fwd5/fwd21 vs baselines from set-sector-momfit-cluster-2026-12-22.json"
    status: done
    note: "delegated-wait resolution: fwd5 verified merged (76abf6e3 — fire-5 EW +2.72%, 5/5 positive, beats all member_stats cells); fwd21 is calendar-bound — 5/21 sessions elapsed, mark ~2027-01-21, physically uncomputable now. Interim fwd21-progress-vs-baseline + historical sec_fwd5->sec_fwd21 analog added to the followthrough report; the actual fwd21 mark is delegated to time-gated unarmed card bank-momfit-cluster-fwd21-recheck-2027-01-21 (OPS-3769, release do=queue on/after 2027-01-21). Marking partial/not-done would auto-card an identical spec-gap every sweep until January — documented process failure, same resolution as dispatch-outcome-20261226-034057-remainder-of-vi-paper-sector-e.md."
```

## How to verify

- Report interim section:
  `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.md`
  §"Interim update — fwd21 progress"; JSON sibling key
  `interim_fwd21_progress_2026-12-30_pm`.
- Analog numbers recompute from `cluster_days` in
  `docs/reports/set-sector-momfit-cluster-2026-12-22.json`
  (sector=="BANK", regime_up, sec_fwd5_pct/sec_fwd21_pct fields).
- Recheck card: `GET /card/bank-momfit-cluster-fwd21-recheck-2027-01-21`
  on board-api — action.type=dispatch, no status (unarmed).

lessons:
  - "A spec item whose horizon exceeds available data is a calendar wait, not work — compute everything computable (interim progress + historical analog), file ONE time-gated unarmed card for the mark date, and resolve done-with-delegation-note; marking partial auto-cards an identical spec-gap dispatch every sweep until the date arrives (precedent: vi-paper-sector-e remainder 2026-12-26)."
  - "board-api /card with action:{type:dispatch,repo:chaba} + queue:false files a claimable-shaped but unarmed card (action.status absent = idle) — the right vehicle for time-gated rechecks; arm later via do=queue."
  - "The eval JSON's cluster_days rows carry per-cluster-day sec_fwd5_pct/sec_fwd21_pct — conditioning on the observed early-window sector return gives a defensible interim analog for not-yet-matured forward horizons."
  - "Followthrough report JSON uses literal \\u2014 escapes (ensure_ascii dump) — match bytes exactly or patch via python json round-trip."
