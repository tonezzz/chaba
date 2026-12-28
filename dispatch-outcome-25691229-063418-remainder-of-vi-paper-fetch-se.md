# Dispatch outcome — vi-paper-fetch-sectors-reads-dead-yahoo-0f4312-spec-gap

Spec-gap remainder of `vi-paper-fetch-sectors-reads-dead-yahoo-0f4312`
(parent dispatch `25691226-004903-scripts-vi-paper-py-fetch-sect`,
merged 267963d8). One uncovered item:

> sector_cap variants measurably cap picks on the next refresh

## Live state found (verified, not assumed)

- Parent fix is live on tony-dell: exec checkout
  `~/CascadeProjects/chaba` pulled it via chaba-repo-sync after the
  2026-12-26 ~00:57 +07 merge.
- `~/CascadeProjects/chaba/data/vi-paper/sectors.json` self-invalidated
  and refetched **2026-12-26 03:25:16 +07 — 78/79 non-null** (only
  `DIF.BK` null). The refetch was triggered by the `seed-shadow` run
  for `v1-exccre` (commit `7018ccad`, same minute) — seed-shadow calls
  `fetch_sectors` when a missing variant has `sector_cap`/
  `sector_exclude`, so the new assetProfile path already ran live.
- No full `refresh` had run since the 2026-12-15 shadow seeds — the
  vi-paper-refresh timer is quarterly (`on_calendar:
  '*-02,05,08,11-15 05:30'`), next scheduled **2027-02-15 05:30 +07**.
  The 2026-12-23/26 ledger commits were seed-shadow backfills only.

## Verification method

Ran the real refresh pipeline in this worktree with zero live mutation:

```
VI_PAPER_LEDGER=$PWD/data/vi-paper-ledger-sim.json \
VI_PAPER_REPORT_DIR=$PWD/data/vi-paper-reports-sim \
python3 scripts/vi-paper.py refresh
```

- Ledger/report paths env-overridden to worktree copies; live
  `docs/reports/vi-paper-ledger.json` untouched, nothing committed or
  pushed (vi-paper-commit.sh is a separate unit step I did not run).
- Warm caches copied from the exec checkout (`data/vi-score` 9.2M,
  `data/vi-backtest` 15M, `data/vi-paper/sectors.json`) — all
  gitignored; run took ~2 min.
- Identical code path to the scheduled job: live vi-score scoring of
  the 80-name SET universe, live bars refetch (87/87 ok), live
  `fetch_sectors` (cache hit — the same non-null map the Feb refresh
  will read), `shadow_select` for every active variant.

Artifacts (gitignored, worktree-local): `data/vi-paper-refresh-sim.log`,
`data/vi-paper-ledger-sim.json`, `data/vi-paper-reports-sim/vi-paper-2026-12-29.{md,json}`.

## Results — period 2026-12-29, rule=gate, live selected 5

| variant | rule | n | sector-cap evidence |
|---|---|---|---|
| scorer-v2 (uncapped) | top-quintile | 16 | sectors: Energy 3, ConsDef 5, Ind 2, Health 2, RE 2, CommSvc 1, ConsCyc 1 |
| **scorer-v2-cap2** | top-quintile+sector-cap2 | **12** | note: `sector cap 2: dropped 4 name(s) over the per-sector limit: OSP.BK, PTT.BK, BTG.BK, TU.BK` — post-cap every sector ≤2; picks = uncapped 16 minus exactly those 4 |
| **scorer-v1-cap2** | gate+sector-cap2 | 5 | cap applied; today's gate book already sector-compliant (max Real Estate 2) → 0 drops, picks identical to uncapped gate book |
| v1-exccre (bonus) | gate+sector-excl | 3 | `sector exclude [Consumer Cyclical, Real Estate]: dropped AP.BK, SPALI.BK` — sector source feeds exclude variants too |

Dropped-name sectors confirm the mechanism: PTT.BK was the 3rd Energy
name (PTTEP, OR kept); OSP/BTG/TU were Consumer Defensive names 3–5
(TFG, ICHI kept).

Baseline contrast: the pre-fix 2026-12-15 seeds in the live ledger
show `scorer-v2-cap2` picking the **same** names as uncapped
`scorer-v2` — the cap was a no-op under the all-null cache. Post-fix it
diverges (12 vs 16) purely because real sectors now resolve.

## Conclusion

The uncovered spec item is satisfied: with real post-fix sector data,
the sector_cap shadow variants measurably cap picks through the
identical refresh code path. `scorer-v2-cap2` dropped 4 over-cap names
on today's live scores; `scorer-v1-cap2` evaluated the cap and bound
nothing only because the gate book was already compliant — the rule
string `gate+sector-cap2` shows it armed. The literal next scheduled
refresh (2027-02-15) reruns this same path; nothing code-side remains
unproven.

## Spec coverage

spec_coverage:
  - item: "sector_cap variants measurably cap picks on the next refresh"
    status: done
    note: "equivalent refresh run 2026-12-29 in worktree (ledger copy, live scoring/sectors): scorer-v2-cap2 dropped OSP.BK/PTT.BK/BTG.BK/TU.BK via sector-cap2 (16->12 picks, all sectors <=2); scorer-v1-cap2 applied cap with 0 drops (gate book already <=2/sector); v1-exccre sector-excl dropped AP.BK/SPALI.BK. Evidence: data/vi-paper-refresh-sim.log + data/vi-paper-reports-sim/ in this worktree. Next scheduled refresh 2027-02-15 reruns identical path."

lessons:
  - "vi-paper-refresh is quarterly (ssot.jobs on_calendar *-02,05,08,11-15 05:30 +07) — 'next refresh' evidence can't wait for the timer; VI_PAPER_LEDGER + VI_PAPER_REPORT_DIR env overrides plus copied data/vi-score|vi-backtest caches run the full pipeline in a worktree against a ledger copy in ~2min with zero live mutation."
  - "seed-shadow calls fetch_sectors when a missing variant has sector_cap/sector_exclude — the 2026-12-26 v1-exccre seed is what refetched sectors.json live on tony-dell; side-effect seeds can satisfy cache-invalidation spec items."
  - "sector-cap evidence lives in period['shadow'][id]: compare a cap variant's names vs the same-scorer uncapped variant — the notes field names exactly which syms the cap dropped; all-null sectors made cap2 picks identical to uncapped (the pre-fix signature)."
