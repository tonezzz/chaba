# dispatch outcome — ops-data-durability-rsync

Card: ops-data-durability-rsync — nightly rsync replica of gitignored,
single-copy research datasets + gold-eval criticals to a second host.

## What changed (commit 7cc71656659 on dispatch branch)

- `scripts/data-durability-sync.sh` (new) — pull-model rsync runner that
  executes ON the replica host and pulls declared legs over ssh+tailnet.
  ADDITIVE only (no `--delete` anywhere — a durability copy must survive
  upstream deletions; no leg is a pure cache). Global deny-list:
  `*.env`, `.env*`, `*secret*`, `*credential*`, `*.pem`, `*.key`,
  `id_rsa*`, `id_ed25519*`, `.git`, `__pycache__`. flock-serialized,
  `MIN_FREE_GB=20` dest guard, per-leg continue-on-error, `--dry-run`
  itemizes, leg substring filter, writes `~/data-durability/status.json`,
  board-api `/inbox` alert on leg failure.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `data-durability-sync`,
  host **mn01**, `on_calendar '*-*-* 04:10:00'` (+07, between
  ada-standby-sync 03:16 / mn01-canary 03:30 and fleet-restic-backup
  05:30), Persistent, TimeoutStartSec=2h, Nice=10, emit_run,
  `condition_path` gate until chaba-repo-sync lands the script post-merge.
- `systemd/generated/mn01/data-durability-sync.{service,timer}` —
  rendered via `render-jobs.py --host mn01`.
- `docs/ssot/jobs/ops/2026-12-19-data-durability-rsync.yml` — runbook:
  coverage, exclusions, deployment, verify, restore path.
- `docs/ssot/generated/jobs.{mn01,idc03}.yml` — catalog re-render
  (mn01 picks up the new job; idc03 picks up pre-existing tmp-reaper
  drift, same precedent as vi-score-incremental-weekly).

## Coverage (replica root on mn01: `~/data-durability/<host>/<path>/`)

| leg | source | size |
|---|---|---|
| tony-dell | `~/gold-eval/` (YLG book, watch, paper, forecast, imports — confidential) | ~17M |
| tony-dell | `~/bank-harvest/` (kasset+cash ledgers, txns.db, pdf-index.db — confidential) | ~84M |
| tony-dell | `~/set-eval/` (SET eval state + shadow alerts) | ~18M |
| tony-dell | `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` (panels + SET50 factsheets) | ~1.48G / 9215 files |
| idc03 | `~/CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/data/` (set_stocks, us_prices, news_candidates GDELT pool) | ~35M |
| idc03 | `.../fdi-sector-impact/catalog/` | ~86K |
| idc03 | `~/CascadeProjects/chaba-tony-dell/data/` (vi-*, etoro, digests) | ~24M |

**Deliberately excluded:** macbook bank-harvest/gold-eval (already-stale
legacy copies per catalog), `~/.config/secrets` everywhere (restic
rebuild set owns it), MDDB collections (own backup tier), gdrive assets
(already off-host), `event_news_links.jsonl` (study output lived only in
a GC'd dispatch worktree — nothing exists to copy; the whole fdi data
dir is covered so future runs land in the replica automatically).

## Verification evidence

- Inventory sourced from `docs/ssot/generated/data-assets.yml`
  (OPS-1731 catalog, 80 stores) — coordinated, not duplicated.
- Replica host choice: **mn01** over idc02 — load 0.59 vs 6.04 (4 cores),
  115G vs 30G free disk; ssh mn01→{tony-dell,idc03} BatchMode verified.
- Dry-run: 7/7 legs itemized, zero secret-pattern hits in file lists.
- Full manual run (staged copy `~/data-durability-sync.staged.sh` on
  mn01, pre-merge bootstrap): **7/7 legs rc=0, 1580 MiB in ~4min**;
  `status.json` ok=true. Second run: 5s incremental, rc=0.
- Checksum spot-checks (source vs replica, all match):
  `gold_position.json` 88c68636…, `aligned.csv` b2520240… (tony-dell),
  `news_candidates.jsonl` 72dc931c… (idc03).
- Restore spot-check: reverse `rsync mn01:~/data-durability/tony-dell/
  gold-eval/gold_position.json` → tony-dell /tmp, sha256 identical.
- Units: installed to mn01 `~/.config/systemd/user/`, daemon-reload,
  `enable --now data-durability-sync.timer` — next elapse
  **Sun 2026-12-20 04:14:17 +07**. `systemctl start` of the service
  correctly skipped on `ConditionPathExists` (repo script not yet
  synced to mn01's exec checkout — gate works as designed; post-merge
  chaba-repo-sync lands it).

## Restore path (rollback)

Additive/pull-based: restore = reverse pull, e.g.
`rsync -az mn01:~/data-durability/tony-dell/gold-eval/ ~/gold-eval/`
per leg (1:1 path mirror). No --delete on restore unless source should
exactly equal replica. Full runbook in the jobs doc above.

## Notes / caveats

- bank-harvest `txns.db`/`pdf-index.db` are live sqlite DBs — nightly
  additive copy can catch mid-write state; same property restic would
  have. Acceptable for durability tier.
- Pre-merge window: units are armed on mn01 but the daily
  jobs-units-converge prune could remove them as orphans (render-marker
  files absent from committed manifests) until this branch merges;
  post-merge converge re-installs+activates. First real timer run is
  Sun 04:14 — by then merge+repo-sync should have landed the script.
- `~/data-durability-sync.staged.sh` left on mn01 home — harmless
  bootstrap copy; repo path is canonical after merge.

lessons:
- render-jobs.py --install installs LOCALLY only — for remote hosts scp systemd/generated/<host>/<id>.{service,timer} to ~/.config/systemd/user/ + daemon-reload + enable --now (what I did on mn01).
- jobs-units-converge prune (on every check since 2026-12-18) removes render-marked units absent from the committed manifest — hand-installing a not-yet-merged unit has a prune window until merge.
- condition_path on the job unit is the clean pre-merge gate: service skips (not fails) until chaba-repo-sync lands the script — verified live on mn01.
- mn01 >> idc02 for replica duty right now: load 0.6 vs 6.0, disk 115G vs 30G free — check load+df before picking a second-copy host.
- data-assets.yml (OPS-1731 catalog) is the right inventory source for durability work — 80 probed stores with host/path/sensitivity already resolved.
