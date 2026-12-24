# Dispatch outcome — takeout-nest-worker-relocate-eval (OPS-1878)

## What was evaluated (read-only)

1. **Consumes/produces**: `scripts/ada/nest-worker.py --remote gdrive:takeout-nest --once`
   per host. Inputs are 100% remote on the rclone `gdrive:` remote —
   `takeout-nest/packs/<name>/` (pack.yml + per-pack `fetch:` of
   `tools/*.py`, `index/` shards, `catalog/known-hashes.txt`) and source
   zips at `gdrive:Takeout`. Outputs write back to the same store
   (pack dir, `publish:` prefixes, `manifest/*.json`,
   `queue/packs-index/` events). Host-local needs: repo checkout
   `%h/CascadeProjects/chaba` (worker script only — pack code comes from
   gdrive), workdir `~/.cache/nest-worker`, and
   `~/.config/secrets/gemini-api-key.env` for `cls-*` classify packs
   only. **No MDDB, no board-api, no idc02-local inputs.**

2. **Host-pinned vs queue-driven**: queue-driven, and already proven —
   identical transient `takeout-nest-worker.service` while-loops have
   run on **all five** eligible hosts (idc02, idc03, con01, tony-dell,
   tony-omen) since 2026-12-04 ~18:48 +07, sharing the queue via
   first-writer-wins `claim/` files with `requires`/`needs` re-checked
   at claim time. idc02 is one of five drainers, not a dependency.

3. **Target recommendation**: con01 over tony-dell, marginally — con01
   has 17G RAM avail vs dell's 5G and 51G vs 24G free disk (bnd-* packs
   declare `needs.disk_gb: 20`, so dell would self-gate often). But the
   real answer is **no single-host relocation**: keep the fleet-wide
   design and drop idc02 (most overloaded: 4 cores, load/core ~2.5)
   once codified units land. Caveat: `needs.disk_gb` understates real
   scratch (cls-Archive declares 12G, uses ~13G/attempt; 4 concurrent
   attempts = 52G on con01) — flagged on the owning card.

4. **Migration status**: BLOCKED on merge, not mobility. The 5×
   `takeout-nest-pack-worker` entries in `ssot.jobs.yml` exist only on
   unmerged branch `dispatch/20261206-112009-follow-up-to-ops-1732-process-`
   (card takeout-nest-future-import-hardening). Master has no takeout
   entries, so render-jobs can't run from this worktree and installing
   timers now would drift SSOT + double-run beside live transient loops.
   Post-merge sequence documented in the report (render --install ×5,
   `disable --now takeout-nest-worker.service` ×5, verify timer).

## Result

- Eval report committed on this dispatch branch:
  `docs/ssot/jobs/ops/2026-12-06-takeout-nest-worker-relocate-eval.yml`
- Card comms posted with findings; dependency + disk caveat cross-posted
  to `takeout-nest-future-import-hardening`.
- No service changes made (verify_only class; prod-host disables left
  for post-merge dispatch/operator).

## How to verify

- `ssh <host> 'systemctl --user list-units | grep takeout'` — transient
  worker active on all 5 hosts.
- `git show FETCH_HEAD:docs/ssot/infrastructure/ssot.jobs.yml | grep -n
  takeout-nest-pack-worker` on the pending branch — 5 host entries.
- `rclone lsf gdrive:takeout-nest/packs/ --dirs-only` — live pack queue.

lessons:
- takeout-nest "worker on idc02" was a false premise — transient
  takeout-nest-worker.service loops already run fleet-wide on 5 hosts;
  always `systemctl --user list-units | grep <name>` on EVERY host
  before evaluating a "relocate X off host Y" card.
- Codified ssot.jobs.yml entries can sit unmerged on a dispatch branch
  while the transient units they replace are already live — check
  `git branch -a` / FETCH_HEAD before concluding a job is undeclared.
- pack.yml `needs.disk_gb` is a per-claim gate, not a concurrency cap —
  same-pack claims on multiple hosts can oversubscribe scratch disk.
