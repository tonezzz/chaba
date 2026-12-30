# Dispatch outcome — set-anomaly-sector-media (2026-12-30)

## What was done

Card `set-anomaly-sector-media`: recurring R1 `sector-momfit-cluster`
anomaly — 3 momentum-fit (mom6>0) MEDIA gainer-entries (2 distinct
symbols) across 2 runs since 2026-12-22, regime FLAT (SET mom6 −3.6%).

Followed the established sibling-card pattern (BANK/TRANS/ENERG/FOOD/
PROP/COMM/FIN/CONS/ETRON/AUTO/PETRO/INSUR all resolved the same way):
per-sector cut of the parent eval `cluster_days`, no rerun.

- Reconstructed members from `$DATA_DIR/.../set_anomaly_scan/state.json`
  + the 12-29 scan JSON: **PLANB** (+1.94%, mom6 +73.6, 12-24;
  +3.05%, mom6 +82.4, 12-29) and **MAJOR** (+3.81%, mom6 +44.1, 12-29)
  — 3 entries, 2 distinct symbols, both `sector_laggard`. VGI (+7.3%)
  is `dead_cat` mom6 −0.0 — not a member.
- MEDIA per-sector cut (n=37 cluster-days all-time, n=6 repeat):
  cluster-up sec fwd21 +0.97% (n=35) vs +1.87% all-sector mean;
  **repeat-up −0.09% (n=6, hit 0.33)** — the only negative repeat cell
  among all adjudicated sectors (vs +2.26% cross-sector mean; next
  weakest COMM +0.19%). Down-regime n=2 only.
- Both members fail the OPS-2601 top-tercile-sector continuation cell
  (MEDIA sec_rank 7/17, sec_mom12 +32.3%, top_tercile False); only
  MAJOR clears the eval's +3% cluster-day floor. Last eval-level MEDIA
  cluster day 2026-08-17 — >4 months stale.

## Deliverables (commit 5dbbfb85fbe on dispatch branch)

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new
  "MEDIA addendum" section with the stats table and verdict.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `media_clusters` block (same schema as `etron_clusters` etc.).

## Verdict

**Close — already adjudicated, weakest repeat cell yet.** The parent
eval's "no new tradeable edge" verdict applies; MEDIA adds no
independent signal. No registry change; `set-daily-gainer-ls` stays
`reject`, `sector-mom12-ls` stays `candidate`. Dead-cat reversion leg
remains REJECTED (OPS-2638).

## How to verify

- `git show 5dbbfb85fbe` — MD addendum + JSON `media_clusters`.
- Recompute: filter `cluster_days` in the eval JSON for
  `sector=="MEDIA"`, group by `repeat`/`regime_up`, mean of
  `sec_fwd21_pct`.

spec_coverage:
  - item: "Evaluate whether the recurring MEDIA sector-momfit-cluster carries forward-return edge net of 0.15%/leg; close with verdict if already adjudicated"
    status: done
    note: "Per-sector cluster_days cut appended to parent eval (MD+JSON); verdict 'close — already adjudicated' recorded in the MEDIA addendum; no new edge found (repeat-up -0.09%, n=6)."

lessons:
  - "R1 sector-momfit-cluster sibling cards are pure JSON cluster_days cuts — ~20 lines of stdlib python, no pandas, no rerun; append a `media_clusters`-style dict to the eval JSON and a matching addendum section to the eval MD, then commit."
  - "Scan state.json only retains ~3 runs — reconstruct cluster members from it plus the triggering day's scan JSON top_gainers (symbol+sector+stock_mom6m_pct+pheno all present)."
  - "MEDIA is the first adjudicated sector with a NEGATIVE repeat-up cell (-0.09%, n=6) — thin-n, but worth noting if R1 keeps filing MEDIA cards."
