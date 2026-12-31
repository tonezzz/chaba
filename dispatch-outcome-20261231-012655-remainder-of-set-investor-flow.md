# Dispatch outcome — set-investor-flow-direction-dig-072c65-spec--spec-gap-707a87 (gen-3 REMAINDER, attempt 2)

## What was done

The single uncovered spec item — per-stock net buy-sell pressure vs
fwd 1/5/10d returns on `set_pit_stocks` — cannot be powered until
~60 sessions of per-stock flow accrue (OPS-3588 owns the clock; retest
~2027-03). Rather than re-declaring identical state a third time, this
run did the two things that were actually still open:

1. **Re-ran `--backfill-nvdr` and made the data durable.** tony-macbook
   has `/usr/bin/google-chrome`, so playwright drives it directly —
   no chrome-headless-shell/.deb extraction (the con01 recipe is only
   needed on chrome-less hosts). Pulled **2026-11-30 → 12-29**: 19
   usable sessions, 9,113 symbol-days (API ~1-month wall re-confirmed
   at 11-27; 12-29 is new vs gen-2). Re-ran the dig: fwd1 IC
   +0.00..+0.03 nil, fwd5 +0.02..+0.11, fwd10 negative; jump
   conditioning on n=493 still ~coin-flip (sign-agree 0.41–0.52);
   verdict unchanged UNPROVEN/data-insufficient.

   **Durability fix:** gen-2's identical backfill died with its
   worktree (GC'd). This run `git add -f`ed the fetcher's CSVs into
   `experiments/gold-thb-usd-causality/data/` — the dir whose *tracked*
   files are refreshed daily and committed by
   `gold-thb-usd-data-commit.sh` (ExecStart[1] of gold-thb-usd-lab).
   Once merged: exec checkout's untracked copies resolve upstream-wins
   (verified strict supersets — 0 missing keys on all 7 files), daily
   refreshes auto-commit, tier mirror distributes. OPS-3588's NVDR leg
   is done by construction; residual = `--backfill-short`, fdi-sector
   `set_flow_*` tier mirror, job verification.

2. **Closed the last uncovered angle: per-stock investor-type
   endpoint probe — negative, definitive.** XHR-sniffed the PTT quote
   page (no investor-type calls), probed 10 candidate
   `/api/set/stock/{sym}/investor-*` paths (all 404), confirmed
   `/api/set/market/{SET,mai}/investor-type` ignores all date params
   (latest day only), settrade 403s. **No free per-stock
   foreign/institutional/local breakdown exists** — NVDR flow is the
   only per-stock pressure proxy; the literal spec item needs the paid
   SET product or years of accrual.

Committed CSVs (all `git add -f`, all strict supersets of tier):
`set_nvdr_stock_daily.csv` (9,113 keys), `set_nvdr_outstanding.csv`
(17,970), `set_nvdr_{overview,comparative,method,sector}_daily.csv`,
`set_short_sales_daily.csv` (8 sessions). ~2.5MB one-time; daily growth
~200KB — same order as existing tracked lab CSVs.

## Result / verdict

Direction-signal candidate: **UNPROVEN — data-insufficient** (unchanged
after the largest feasible window: 19 sessions, all feature variants
nil-to-weak, jump conditioning coin-flip). The spec item stays
**partial** — honestly: the powered per-stock foreign/institutional/
local study with trailing-year z cannot run (no such history exists;
proven again that no per-stock investor-type endpoint exists). What
changed for the better: the feasible per-stock window is now durable,
self-refreshing, and distributed — the next dispatch (or the ~2027-03
retest) starts from 19+ sessions instead of re-doing a lost backfill.

## Verification

```bash
# committed backfill present + correct window:
wc -l experiments/gold-thb-usd-causality/data/set_nvdr_stock_daily.csv
# expect 9114 lines; dates 2026-11-30..2026-12-29
# regenerated report numbers:
python3 -c "import json; d=json.load(open('docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json')); n=d['nvdr_per_stock']; print(len(n['dates']),'sessions', n['n_symbol_days'],'symbol-days'); print({k:round(v['ic_mean_per_day'],3) for k,v in n['cells'].items() if k.endswith('fwd1')})"
# expect 19 / 9113; fwd1 ICs ~0.001-0.033
# tier landing after merge + next chaba-data-sync (<=24h):
ls "$DATA_DIR/gold-thb-usd-causality/data/set_nvdr_stock_daily.csv"   # grows past 3409 rows
# durable-refresh path: gold-thb-usd-data-commit.sh ExecStart[1] of
# gold-thb-usd-lab.service commits tracked refreshes daily on tony-dell
```

spec_coverage:
  - item: "net foreign/institutional/local buy-sell pressure (level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on set_pit_stocks panel"
    status: partial
    note: "feasible scope exhausted + now durable: 19-session NVDR per-stock window (11-30..12-29, 9,113 symbol-days) re-run with level/change/z20-proxy/mcap features vs fwd1/5/10 on set_pit_stocks — fwd1 nil (+0.00..+0.03), fwd5 weak, fwd10 negative; jump conditioning n=493 sign-agree 0.41-0.52. Per-stock foreign/institutional/local breakdown + true trailing-year z remain impossible — endpoint probe 2026-12-31 proved no per-stock investor-type API exists; delegated to OPS-3588 (durable backfill now committed + >=60-session retest ~2027-03)"
  - item: "Deliverable: docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.md + JSON in shared tier"
    status: done
    note: ".md+.json regenerated and committed; JSON also refreshed at tracked experiments/gold-thb-usd-causality/data/set-investor-flow-2026-12-28.json -> tier via chaba-data-sync; NVDR/short-sales source CSVs now committed there too (first time the underlying data is durable in git)"
  - item: "Advisory only"
    status: done
    note: "no trading action; research dig only"

lessons:
  - "Dispatch-worktree data backfills die with the worktree — git add -f the CSVs into experiments/gold-thb-usd-causality/data/ (tracked lab-data dir committed daily by gold-thb-usd-data-commit.sh) and the series becomes durable + self-refreshing + tier-mirrored for free."
  - "Hosts with /usr/bin/google-chrome need no playwright browser install or .deb lib extraction — chromium.launch(executable_path=...) + headless passes Incapsula (verified tony-macbook 2026-12-31)."
  - "set.or.th has NO per-stock investor-type endpoint — verified by quote-page XHR sniff + 10 candidate 404s + market endpoint ignoring date params; don't re-probe, it's settled."
  - "A spec-gap chain at gen=3 with a time-blocked item: the productive move is shrinking the residual's blast radius (durability, endpoint closure), not re-running identical analysis — and declare partial honestly so the sweep parks it until the retest date."
