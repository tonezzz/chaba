# Dispatch outcome — ops-shared-data-tier (attempt 2, recovery run)

## What this session did

Attempt 1 (dispatch/25691219-101430-...) built and verified the whole card
but its merge was held by a flaky gate test
(`test_claim_cycle_races.py::test_meta_json_also_recovers` — passes
cleanly on rerun; race-timing flake, unrelated to this diff). Attempts
2-3 on tony-omen died at the provider layer (exit=1, zero commits).

This run recovered the verified work instead of rebuilding it:

1. Cherry-picked `60a3a8bdb71` + `e664d5c085e` from
   `origin/dispatch/25691219-101430-evidence-chat-2026-12-19-prime`
   onto current master — both applied textually clean.
2. **Caught and fixed a cherry-pick silent revert.** The 3-way pick of
   `ssot.jobs.yml` dropped 39 lines of master content added by other
   cards earlier today (lab-book-advisory-overlay notes, mddb-cms
   wedge-watch notes, an `expected_alert_exit` flag, and the newer
   thai-assets-lab `exec:` line with `fetch_set_margin_accounts`).
   Restored the file to master's version and re-inserted the
   chaba-data-sync block byte-identically — final diff vs master is
   pure +107 additions, 0 deletions. All other picked files verified
   deletion-free vs master (only the intended FLEET_SHARED_IDS line,
   two manifest sha pins, and pure additions elsewhere).
3. Re-verified everything live (below).

## Deliverables (unchanged from attempt 1, now on this branch)

- `scripts/chaba-data-sync.sh` — nightly pull-model mirror into
  `~/CascadeProjects/chaba-data/` ($DATA_DIR): fdi-sector-impact
  {data,catalog} ← idc03 served checkout (~35M), gold-thb-usd-causality
  /data ← tony-dell exec checkout (~390M, set50_factsheets 1.1G excluded).
  --delete mirror semantics, per-leg df pre-flight, secrets deny-list,
  local-leg shortcut, flock, status.json, board-api alert.
- `ssot.jobs.yml` — `chaba-data-sync` fleet-shared job ×6 hosts,
  staggered 04:20–05:10 +07, condition_path-guarded until repo-sync
  lands the script; `FLEET_SHARED_IDS` updated; 12 unit files rendered.
- Consumer contract — `devin-dispatch.sh`/`claude-dispatch.sh` export
  `DATA_DIR` via systemd-run --setenv when the tier exists;
  `dispatch_task.py` appends the `DATA_TIER` prompt block to every
  chaba dispatch (layout, read-only rule, --data vs symlink wiring,
  per-dataset freshness); runner-tooling pins updated.
- `docs/kb/shared-data-tier.md` runbook + `docs/ssot/jobs/ops/
  2026-12-19-shared-data-tier.yml` trail (primer-harvestable
  lessons/gotchas) — the "primer lessons" done-when: future primers
  pick up tier-usage lines from the job doc + this outcome's lessons,
  and the KB runbook surfaces as a pointer line; the old "worktrees
  lack data" outcome lessons remain historically true (worktrees DO
  lack the data — the tier is the consumption path, not a deletion).

## Verified this run (2026-12-19 ~12:45 +07)

- **Merge-gate test set** (exact `REPO_TESTS["chaba"]` command from
  dispatch_repos.py): 256 passed, 0 failed in 86s — including
  `test_claim_cycle_races.py` which flaked the attempt-1 gate.
- `render-jobs.py --check`: OK, 542 jobs / 8 hosts — generated units
  consistent with the manifest.
- `test_runner_tooling_contract.py` + `test_render_jobs.py`: 59 passed;
  manifest sha256 pins match the actual dispatch-script bytes.
- **Tier live on all 6 job hosts** (ssh-verified): tony-dell local +
  idc03/idc02/con01/mn01/tony-omen remote — each `~/CascadeProjects/
  chaba-data` = 425M, `status.json` ok=true, 3 legs rc=0; timers
  active+enabled (tony-dell next elapse 2026-12-20 04:22 +07).
- Attempt-1 evidence still stands: verify dispatch
  `25691219-102407-verify-the-shared-data-tier-ca` exited 0 reading
  tier data with zero re-staging; `DATA_DIR` was confirmed live in a
  real dispatch env during the hand-synced window.
- `ssot.jobs.yml` YAML parses; 6 chaba-data-sync entries present.

## Known rollout notes

- Until this merges, `~/.local/bin/{devin,claude}-dispatch` on job
  hosts remain the pinned master copies (no DATA_DIR export) —
  sync-runner-tools correctly reverted attempt-1's hand-sync, which is
  the designed behavior. This session itself runs without DATA_DIR;
  the tier is reachable at the literal path regardless.
- Timer units are inert via ConditionPathExists until chaba-repo-sync
  lands `scripts/chaba-data-sync.sh` in each host's exec checkout
  post-merge; first real timer fire is pending that sync (staged runs
  already proved rc=0 on all hosts).
- `event_news_links.jsonl` / `moc_trade_monthly.csv` named in spec do
  not exist on canonical — the whole-dir mirror covers them if a
  producer ever writes them.

lessons:
- Cherry-pick is NOT side-effect-free on a fast-moving shared file: ssot.jobs.yml silently reverted 39 lines of same-day master edits (incl. a job exec: line) while applying 'cleanly' — always diff the picked tree vs merge-base for unexpected deletions, not just trust a clean apply.
- The merge test gate is a FIXED subset (dispatch_repos.py REPO_TESTS['chaba']) — test_claim_cycle_races flaked once and held a fully-verified merge; rerun the exact gate command before assuming a real failure.
- gitignored generated files (stacks/web/public/apps/board2/index.html) fail tests on clean worktrees — check .gitignore before treating a FileNotFoundError as your diff's fault.
- sync-runner-tools.sh reverts hand-synced ~/.local/bin dispatch scripts to origin/master pins — pre-merge live-verification of dispatch-script changes has a short window before converge restores the pin.
