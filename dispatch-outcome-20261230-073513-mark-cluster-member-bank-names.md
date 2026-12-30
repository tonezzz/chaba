# Dispatch outcome — bank-momfit-cluster-follow-through-is-th-b4ed92

## What was done

Marked the 12-22 R1 `sector-momfit-cluster` BANK fire forward and
computed fwd returns vs the parent eval's baselines.

- **Members reconstructed rigorously** from the scan state file
  (`$DATA_DIR/gold-thb-usd-causality/data/set_anomaly_scan/state.json`,
  tier mirror): the 12-22 trigger ("5 mom6>0 gainers across 2 runs
  since 12-15") = TCAP+KKP on the 12-21 run + BBL+TTB+KBANK on 12-22.
  Extended set adds KTB (12-23) and BAY (12-29) — the anomaly is still
  firing. Earlier card comms' 8-name list wrongly included SCB/TISCO
  (BANK sector members that never qualified as momfit gainers).
- **Prices**: `set_pit_stocks` panel through 2026-12-28 (tier) + Yahoo
  `.BK` raw closes for 2026-12-29 (same source/convention as
  `live/set_anomaly_scan.py`; cross-validated against the 12-29 scan's
  reported chg_pct). SET 12-29 index derived from the scan's
  `set_mom6m_pct` backout (≈1485.4, +1.1% — flagged derived in report).
- **fwd5 complete** (mark = 12-29 close, eval `P.shift(-h)/P-1`
  convention): fire-5 EW **+2.72%**, median +2.32%, hit 5/5
  (BBL +4.63, TTB +3.08, KKP +2.31, KBANK +2.02, TCAP +1.54).
  Extended-7 +2.86%; BANK sector EW (9 names) +2.57%; SET +2.11% →
  excess ≈ +0.6pp.
- **vs baselines** (`member_stats` in the eval JSON): +2.72% beats
  every fwd5 cell (up event +0.70 / dn event −0.15 / top-terc +0.49 /
  all-eligible +0.27 up; dn cells negative) — but ~77% is the 12-29
  beta rally. Fire-day regime was FLAT → dn cells are the honest comp.
- **Verdict: persist — provisional (n=1).** Nothing decayed (marks
  accelerated into fwd5, all members positive); not "edge confirmed"
  (single event, modest excess-over-market). **fwd21 not answerable
  until ~2027-01-21/22** — that mark vs +2.90% up / +1.12% dn event
  means is the real test.

## Deliverables

- `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.md`
- `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.json`
  (full per-name marks, aggregates, embedded baselines)
- Card comms posted with the verdict + member correction.

## spec_coverage

```yaml
spec_coverage:
  - item: "Mark cluster-member BANK names forward from 12-22 fire date using set_pit_stocks daily bars"
    status: done
    note: "5 fire-date members + 2 post-fire joiners marked 12-22 close -> 12-29 close; panel thru 12-28, Yahoo .BK for 12-29 (tier mirror lags one session)"
  - item: "compute fwd5/fwd21 vs baselines from set-sector-momfit-cluster-2026-12-22.json"
    status: partial
    note: "fwd5 done vs all member_stats + sector_fwd_baseline cells; fwd21 not-done — requires ~21 trading days post-fire (mark ~2027-01-21/22), data does not exist yet"
  - item: "verdict persist/decay/noise"
    status: done
    note: "persist-provisional: fwd5 +2.72% EW (5/5 positive) clears every baseline but excess vs SET only ~+0.6pp; fwd21 is the decider"
```

## How to verify

- `docs/reports/set-bank-momfit-cluster-followthrough-2026-12-30.json`
  carries per-name closes/marks and the embedded baseline cells.
- Recompute: panel CSVs at
  `$DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks/<SYM>.csv`;
  member list from `data/set_anomaly_scan/state.json` runs 12-21/12-22
  (`stock_mom6m_pct>0`, sector=BANK).
- fwd21 recheck ~2027-01-21: same 5 names, compare EW fwd21 vs
  +2.90% (up) / +1.12% (dn) event means.

lessons:
  - "set_anomaly_scan state.json IS mirrored into the data tier (data/set_anomaly_scan/) — cluster member sets can be reconstructed exactly from runs[].gainers instead of guessing from comms."
  - "The tier price mirror lags ~1 session on dispatch mornings (synced ~07:30 ICT, before that day's close) — top up the last mark with Yahoo .BK raw closes (same source the scan uses) and validate against the day's scan chg_pct."
  - "Yahoo ^SET chart API returns only 1 bar — derive the index's latest close from the scan-reported set_mom6m_pct backout against panel lag prices (validated to ~0.02%)."
  - "Prior comms on follow-through cards drift on member lists — always rebuild the member set from the scan state/rule, not from earlier summaries."
