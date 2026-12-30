# Dispatch outcome — set-anomaly-sector-energ (2026-12-23)

## What was done

The recurring R1 anomaly `sector-momfit-cluster` fired for ENERG (6
mom6>0 gainers across 2 runs since 2026-12-16). The parent event-study
eval was already merged upstream by sibling card `set-anomaly-sector-bank`:
`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}` +
`experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`
(commit dd181e00a4b). Per the harvested pitfall, per-sector addenda are a
~20-line cut of the JSON `cluster_days` rows — no rerun needed.

Computed the ENERG per-sector cut (sector EW fwd21, n=571 cluster-days
all-time / 370 repeat) and appended an **ENERG addendum** to
`docs/reports/set-sector-momfit-cluster-2026-12-22.md`, matching the
TRANS addendum convention.

## Findings

- ENERG repeat-up sec fwd21 mean **+1.26%** (n=333) vs all-sector
  repeat-up **+2.26%** — below the cross-sector cluster average and far
  below standout sectors (BANK +5.49%, CONMAT +5.20%, CONS +4.10%).
- Non-repeat up-regime cluster days: +0.50% mean, hit>0 0.53 —
  coin-flip, no edge.
- Today's tape shows intra-sector dispersion (gainers RPC/AI/BAFS
  alongside SUPER −8.3% breakdown and TOP/GPSC/BGRIM −3 to −4%
  pullbacks, all ENERG 4/17,T) — not clean sector momentum.
- Regime is FLAT (SET mom6 −8.4%), so every regime-gated variant holds
  zero positions regardless; the anomaly is structurally untradeable
  today.
- Dead-cat/reversion leg already REJECTED upstream
  (`set-daily-gainer-ls`, OPS-2638).

**Verdict: close — already adjudicated.** No new tradeable edge; no
registry change.

## How to verify

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` § "ENERG
  addendum — card `set-anomaly-sector-energ` (2026-12-23)" — table and
  verdict.
- Reproduce the cut:
  `python3 -c "import json;d=json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json'));rows=[r for r in d['cluster_days'] if r.get('sector')=='ENERG']"`
  then group by `repeat`/`regime_up` over `sec_fwd21_pct` (drop None).

spec_coverage:
  - item: "Evaluate whether the clustered sector (ENERG) carries forward-return edge net of 0.15%/leg via OPS-2601 event-study machinery"
    status: done
    note: "Parent eval already merged (dd181e00a4b); ENERG per-sector cut appended to set-sector-momfit-cluster-2026-12-22.md — repeat-up +1.26% < all-sector +2.26%, verdict close/no-edge."
  - item: "If pattern already has a verdict, say so and close"
    status: done
    note: "Verdict recorded in addendum: already adjudicated, no registry change; dead-cat reversion leg already REJECTED (OPS-2638)."

lessons:
  - Sibling sector-momfit-cluster cards (ENERG/INSUR/PROP filed 2026-12-23 alongside earlier BANK/TRANS/FOOD) all resolve to the same parent eval — check docs/reports/set-sector-momfit-cluster-*.md first; the per-sector cut is a pandas-free groupby over cluster_days.
  - cluster_days rows can carry sec_fwd21_pct=None at panel tail — filter Nones before statistics.mean or it raises TypeError.
