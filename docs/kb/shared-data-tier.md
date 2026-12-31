# Shared data tier — `~/CascadeProjects/chaba-data` ($DATA_DIR)

**Status:** deployed 2026-12-19 (card `ops-shared-data-tier`, OPS-1742).
Producer: `chaba-data-sync.timer` per job host (ssot.jobs.yml, fleet-shared
id). Consumer contract: `$DATA_DIR` env in devin/claude dispatch sessions
+ the `DATA_TIER` block every chaba dispatch prompt carries
(`scripts/board/dispatch_task.py`).

## Why

Dispatch worktrees are cut from `origin/master` — the gitignored
`experiments/*/data/` panels (SET price archives, XAU/USD/THB series,
GDELT news pool) don't exist in them. Every data-touching dispatch used
to ssh-copy or rebuild the same datasets: a recurring 5–20 min staging
tax (the 'worktrees lack data' primer lessons). The tier is a nightly
read-only mirror on each job host so sessions consume instead of
re-stage.

## Layout

```
~/CascadeProjects/chaba-data/
  status.json                        # freshness surface (per-leg rc, bytes, ts)
  fdi-sector-impact/
    data/                            # <- idc03 served checkout
      set_stocks/  us_prices/        #    experiments/fdi-sector-impact/data/
      news_candidates.jsonl          #    GDELT news pool (~7.5MB, 16.7k rows)
      *_seen.txt  news_event_study_* news_es_summary_* watch.txt ...
    catalog/                         # <- events_*/news_events_*/macro_events
  gold-thb-usd-causality/
    data/                            # <- tony-dell exec checkout
      xau_usd*.csv usd_thb*.csv mai.csv set{,50,100}*.csv
      set-foreign-trade.csv set_pit_stocks{,_tr}/ set*_stocks{,_tr}/
      set_intraday/ jump_hazard_*.csv news_sentiment_*.csv gdelt_raw/ ...
```

Canonical sources (verified via OPS-1731 `data-assets.yml`):

| Tier path | Canonical host:path | ~Size |
|---|---|---|
| `fdi-sector-impact/{data,catalog}` | `idc03:~/CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/` | 35M |
| `gold-thb-usd-causality/data` | `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data` | 390M |

**Deliberately excluded:** `gold-thb-usd-causality/data/set50_factsheets/`
(~1.1G filings/PDF/raw doc-store — fundamentals dispatches pull it live
from tony-dell), all secrets patterns (`*.env*`, `*secret*`, `*.pem`,
`*.key`, `id_*`), `.git`, `__pycache__`.

## Freshness contract

Nightly mirror, staggered 04:20–05:10 +07 per host. Steady-state rsync
is minutes; first population was ~420M/host.

| Dataset | Safe-stale? | Rule |
|---|---|---|
| Price panels (set_stocks, us_prices, xau/usd_thb/mai, set*_stocks, set_pit*, set-foreign-trade, set_intraday, jump_hazard) | **Yes — ≤24h** | Market-calendar data; after-close dispatches are fine on the nightly mirror |
| `news_candidates.jsonl` pool | **No — ≤24h stale** | For TODAY's candidates pull live: `GET https://idc03.taila0626a.ts.net:10000/news-candidates?state=all&limit=500&offset=N` into worktree `data/news_candidates.jsonl` |
| `fdi-sector-impact/catalog`, study outputs | ≤24h acceptable | Promoted-event catalog moves continuously; re-promote via board-api if the study needs fresher |
| `set50_factsheets/` | n/a — not in tier | Pull live from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/` |

`$DATA_DIR/status.json` on each host records `finished_at`, per-leg rc,
`dest_bytes` — check it before trusting freshness.

### Tracked vs gitignored inside the gold-lab leg (added 2026-12-24, OPS-2707)

`gold-thb-usd-causality/data/` is covered by the root `.gitignore`
`data/` rule, so almost everything in it is gitignored and reaches
satellites ONLY through this tier. A small set of files was committed
before/around the ignore (`usd_thb.csv`, `xau_usd*.csv`, `usd_eur.csv`,
`predictions.csv`, `scored_window.json`, `set_constituents_pit.csv`,
`trended_*.csv|json`, `set_index_reviews/rosters.jsonl`, `SEAM.md`) —
those are tracked, so plain git checkouts see them too. Until
2026-12-24 they were only committed by hand/dispatch merges and went
stale everywhere else; they now commit daily via
`scripts/trading/gold/gold-thb-usd-data-commit.sh` (ExecStart[1] of
`gold-thb-usd-lab`, ~06:45 +07, CHABA_ROLE_COMMIT_OK exec escape +
git-safe-push). **Canonical-freshness host for the whole dir remains
tony-dell exec `~/CascadeProjects/chaba`** — when a session needs
better than ≤24h, pull live from there rather than any git checkout.

## Consumer rules (dispatch sessions)

1. **Read-only.** Never write into `$DATA_DIR` — the nightly `--delete`
   mirror treats canonical as truth and will drop stray writes anyway.
   Outputs go to the worktree's own `data/` as before.
2. **Wiring.** Scripts with `--data`/`--data-dir` args take the tier
   path directly. Scripts with hardcoded `DATA = ROOT/"data"` (most of
   `experiments/gold-thb-usd-causality/*.py` and the fdi scripts) need a
   worktree symlink — `data/` is gitignored, so this is safe:
   `ln -sfn "$DATA_DIR/gold-thb-usd-causality/data" experiments/gold-thb-usd-causality/data`
3. **Unset `$DATA_DIR`** means the host has no tier (or predates the
   contract) — pull live from the canonical paths in the table above.
4. The env var is exported by `devin-dispatch`/`claude-dispatch` only
   when `~/CascadeProjects/chaba-data` exists; the opencode lane does
   not set it (its prompt builder is separate — check `$DATA_DIR` or
   the path directly).

## Ops

- **Script:** `scripts/chaba-data-sync.sh` — pull model, runs on each
  job host; `--dry-run`, leg-substring filter, flock-serialized,
  per-leg df pre-flight (legs skip cleanly on low headroom and report
  in `status.json`), board-api `/inbox` alert on leg failure.
- **Mirror, not backup.** `--delete` keeps the tier faithful to
  canonical. Disaster recovery is OPS-1737's job:
  `scripts/data-durability-sync.sh` → `mn01:~/data-durability/`
  (additive, no delete). Different consumer, don't conflate.
- **Local legs:** when the job host IS canonical (hostname match), the
  leg rsyncs locally — idc03 mirrors fdi in place, tony-dell mirrors
  gold-lab in place.
- **Bootstrap:** units carry `ConditionPathExists=` on the repo script
  path, so timers stay inert until `chaba-repo-sync` lands the script
  post-merge; first population runs staged/manual.
- **Adding a dataset:** add a `name|canon_host|src-rel|dest-rel|
  min-free-MB|note` row to `LEGS` in the script + a matching note here.
  Keep canonical-host paths aligned with `docs/ssot/generated/
  data-assets.yml` (OPS-1731 catalog — regenerate via
  `scripts/data-asset-catalog.py`, don't hand-edit).

## Per-host coverage (2026-12-19 first population)

| Host | Tier | Notes |
|---|---|---|
| tony-dell | full (~420M) | gold-lab leg is local; fdi pulled from idc03 |
| idc03 | full | fdi legs local (served checkout); gold-lab pulled |
| con01 | full | both legs remote |
| mn01 | full | both legs remote; coexists with durability replica |
| tony-omen | full | both legs remote |
| idc02 | guarded | root fs ~96% — per-leg df floor decides; legs skip + report |
| tony-macbook | not deployed | laptop, intermittent — out of card scope |
