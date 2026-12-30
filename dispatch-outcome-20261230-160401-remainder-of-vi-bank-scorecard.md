# Dispatch outcome — vi-bank-scorecard-spec-gap (remainder, idc02)

## What changed

- **`docs/reports/vi-paper-ledger.json`** (+19 lines, committed
  `9c6638d0560` on `dispatch/20261230-160401-remainder-of-vi-bank-scorecard`)
  — `ledger.shadow.bank` seeded via `python3 scripts/vi-paper.py
  seed-shadow`, the designed post-merge mechanism for new shadow
  variants ("a new variant must NOT wait for the next quarterly
  refresh" — cmd_seed_shadow docstring; precedents: v1-exccre seed
  2026-12-26, v1-minhold2q seed 2026-12-29). Book: nav0=1M,
  date=2026-12-30, rule=`gate`, n=5
  (RCL.BK, BBL.BK, TOP.BK, AP.BK, SPALI.BK), held_quarters=1 each.
  Mark-only: no rebalance, no period entry, live selector untouched —
  the diff touches only the `shadow` block.

## How it was run (worktree-contained)

- The factsheet api store (~1.1G) and warm scoring/bars caches live
  only on the tony-dell exec checkout, so the worktree was equipped
  read-only: rsync'd `data/vi-{score,backtest,paper}` (~26M) and the 9
  bank `set50_factsheets/api/<T>/` dirs (~3.2M) from
  `tony-dell:~/CascadeProjects/chaba` into gitignored worktree paths.
- `seed-shadow` then ran the real pipeline: `thai_universe` (80 names)
  → `fetch_scores` with `extra_scorers=('bank',)` → `fetch_bars_map` →
  `shadow_select` + `update_shadow` for the single untracked variant.
- Sanity: v1 scores reproduced the prior dispatch's verified values
  exactly (BBL 61.3, KBANK 59.6, SCB 56.7, KTB 59.7, TCAP 59.5,
  TISCO 61.2, KKP 58.8, TTB 61.9); bank scores 68.3–76.2
  (KBANK 76.2, SCB 76.1 top). `bank_metrics` resolves all 9 banks,
  `None` for non-banks.

## Why this satisfies "next refresh shows bank picks in its shadow book"

- Next scheduled `vi-paper-refresh` is 2027-02-15 (quarterly
  `*-02,05,08,11-15 05:30 Asia/Bangkok`, ssot.jobs.yml). Its refresh
  loop iterates every non-retired `SHADOW_VARIANTS` id — `bank`
  included — builds `period['shadow']['bank']` with names/rule/nav/
  period_ret, and the report renders a `### bank` section
  (vi-paper.py ~L2201-2235, ~L1903-1941). That path is merged and
  needs no further wiring; the only missing piece was a post-merge
  seed, now committed. Once this branch merges, tony-dell's exec
  checkout picks the ledger up on its hourly sync — months before the
  refresh.
- A full off-cycle `refresh` was deliberately NOT run: it would execute
  a live paper-book rebalance + kill-streak eval ahead of the
  pre-registered quarterly cadence — out of scope for a spec-gap item.

## Honest caveat (filed as follow-up)

The seeded bank book's picks **coincide with the v1 gated set** —
not a bug, two by-design causes: (1) non-bank names fall back to v1
legs so their alt-bank score/gate equal v1; (2) among banks only BBL
passes the shared MOS gate (px ≤ 0.77·IV) — KBANK/SCB top the bank
ranking (~76) but trade at/above earnings-IV (banks use the
earnings-IV leg only; px/iv_earn 1.02–1.48 across the sector, TTB
0.99). Net: the variant records scorer separation in comps but
selection currently can't diverge from live. Carded as
`vi-bank-scorecard-follow-up-bank-variant-5ec569` (KNB-3772) with a
board request — recommended option: accept the discipline (post-hoc
gate-loosening for one variant is what the shadow race guards
against); revisit if no bank is held after 3–4 tracked refreshes.

## Spec coverage

```yaml
spec_coverage:
  - item: "acceptance: next refresh shows bank picks in its shadow book"
    status: done
    note: "ledger.shadow.bank seeded post-merge via seed-shadow (commit 9c6638d0560): rule=gate n=5 incl. BBL.BK, dated 2026-12-30; refresh loop emits period['shadow']['bank'] for every non-retired SHADOW_VARIANTS id — mechanically guaranteed at 2027-02-15 refresh. Caveat: picks currently coincide with v1 gated set (only BBL passes MOS among banks) — follow-up KNB-3772 filed."
```

## How to verify

- `python3 -c "import json;d=json.load(open('docs/reports/vi-paper-ledger.json'));print(d['shadow']['bank'])"`
  → names/nav/date present (after merge).
- Post-merge on tony-dell exec checkout: `python3 scripts/vi-paper.py
  status` lists `bank` among shadow ids; next refresh report
  `docs/reports/vi-paper-2027-02-15.md` shows `### bank — bank scorer`
  under Shadow books.
- Card comms on vi-bank-scorecard-spec-gap carry the same summary.

## Lessons

- `vi-paper.py seed-shadow` is the correct post-merge step for every
  new SHADOW_VARIANTS id — it writes only `ledger.shadow[id]`, needs
  no rebalance, and its docstring prescribes "run post-merge on the
  exec checkout, then commit the ledger delta". It can run equivalently
  in a dispatch worktree if the gitignored caches
  (`data/vi-{score,backtest,paper}`) and any variant-specific data
  dirs are rsync'd read-only from the exec checkout — scores reproduce
  exactly.
- A scorer-string shadow variant (`scorer='bank'`, no sector fields)
  needs zero vi-paper.py plumbing — but its shadow book can still
  coincide with v1 picks when (a) non-banks fall back to v1 legs and
  (b) the shared MOS gate rejects the differentiated names. Check
  px/iv per bank before assuming "bank picks" will appear.
- `seed-shadow` output prints only v1 scores — the alt-scorer view is
  invisible; verify bank scoring separately via
  `compute_metrics(rec,'bank')` + `score(m,'TH','bank')` on the
  fundamentals cache (`data/vi-score/fundamentals/<SYM>.json`).
