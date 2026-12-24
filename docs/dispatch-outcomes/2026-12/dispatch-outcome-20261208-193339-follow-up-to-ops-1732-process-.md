# Dispatch outcome — takeout-nest-future-import-hardening (attempt 3)

Card: `takeout-nest-future-import-hardening`. Worktree:
`dispatch-wt-20261208-193339-follow-up-to-ops-1732-process-` on mn01.
No push, no deploy — land the codified work on the dispatch branch for
merge-sweep.

## Why this run exists

Attempts 1–2 completed the full 4-piece implementation on 2026-12-06
(commit `722f9cd5365` on `dispatch/20261206-112009-...`) but merge-sweep
conflicted twice on `ssot.jobs.yml` / `ssot.audit.hosts.yml` /
`ssot.gdrive-roots.yml` + stale generated units. A 2026-12-07 tony-dell
session resolved it onto `dispatch/25691207-154925-...` (gone from
origin), then merge-sweep still refused the branch ("unverified partial
work") and the attempt cap tripped. Tony re-armed the card 2026-12-08.

## What this run did

1. **Cherry-picked `722f9cd5365` onto current master** (`d8f6575d68b`),
   resolving conflicts by union:
   - `ssot.jobs.yml` — re-inserted the 5× `takeout-nest-pack-worker`
     entries (idc02/idc03/con01/tony_dell/tony_omen) between queue-mgr
     and devnest-report-feed, **adding `emit_run: true`** per the
     2026-12-07 fleet-wide job-run emit convention (the original
     entries predated it).
   - `ssot.audit.hosts.yml` — kept master's OPS-1930 litellm
     `expected_absent` entries AND added the 5 takeout-nest-worker
     transient-loop tripwires.
   - `ssot.gdrive-roots.yml` — auto-merged; Takeout (cold-source) +
     takeout-nest (warm, full `layout:` block) data-tier declarations
     intact.
2. **Re-rendered only the takeout units** — `render-jobs.py --host`
   for the 5 hosts then reverted all non-takeout output: master's
   `systemd/generated/` is stale vs today's RandomizedDelaySec herd
   control (338 files of `+RandomizedDelaySec=5min` drift) — pre-existing,
   out of scope, left for the render-jobs owner. Takeout units now
   carry the `ExecStopPost job-emit.py` hook.
3. **Synced `tools/classify.py` FROM gdrive** — the gdrive copy carried
   OPS-1905 (SIGTERM scratch-leak fix) + OPS-2077 (PR_SET_PDEATHSIG
   orphan watchdog, ppid check, 2-min heartbeat, streamed rclone
   progress, HTTP-429 retry) hotfixes never backported to the repo.
   All 5 tools now md5-identical repo↔gdrive.
4. **`stage-packs.py` cls `needs.disk_gb` 12→16** — relocate-eval
   measured ~13G real scratch per cls attempt vs declared 12G; re-uploaded
   to `gdrive:takeout-nest/tools/` to keep the pack-fetch mirror honest.
5. **Deliberately dropped the 512-file `.dispatch-scratch/` checkpoint
   payload** from the old branch — classified JSONL/index shards/pack
   drafts/small.zip are scratch outputs whose canonical copies live on
   gdrive; committing them was checkpoint sweep-up, not deliverable.

## Verified

- `python3 -m py_compile` clean on all 5 tools.
- `python3 scripts/render-jobs.py --check` → `OK 434 jobs, 8 hosts`.
- `python3 tools/stage-packs.py --dry-run` against LIVE gdrive
  (mn01 rclone): 136 Takeout zips all covered, 0 new idx/med packs,
  album phase staged 27 cls/bnd packs for 14 never-classified albums
  gated on `takeout-media-barrier-2` (DONE), 2 Thai-album slug
  collisions disambiguated, cls packs now declare disk_gb 16.
  Nothing written (dry-run).
- gdrive↔repo md5 match on all 5 `tools/*.py`.
- Live catalog already exists: `gdrive:takeout-nest/catalog/photos.db`
  (7,183 photos / 25 albums / 338 slips≥0.7) + `known-hashes.txt`
  built 2026-12-06 — dedup ledger is armed for the next import.

## Still owed (operator/post-merge — unchanged from attempt 1)

- `render-jobs.py --host <h> --install` + `systemctl --user disable
  --now takeout-nest-worker.service` on each of the 5 hosts (runbook
  `docs/ssot/jobs/infrastructure/2026-12-06-takeout-nest-import-hardening.yml`).
- Host-hygiene audit (`scripts/audit-hosts.py`) after the rendered
  units actually land on hosts — expected_absent tripwires are armed
  in ssot.audit.hosts.yml but the audit runs post-install.
- Real `stage-packs.py` run for the 27 pending album packs — spends
  Gemini + bandwidth, left as operator decision (open_item in runbook).
- con01 remains SSH-unverified from mn01 (publickey denied) — job note
  flags it; card spec says the host was verified in the OPS-1732 session.

lessons:
- render-jobs.py --host rewrites EVERY unit for that host — after
  today's RandomizedDelaySec change the generated/ tree is ~338 files
  stale fleet-wide; scope re-renders to the jobs you touched and revert
  the rest or the merge diff explodes.
- Tools that live on gdrive:<store>/tools/ drift silently — gdrive
  classify.py had two cards' worth of hotfixes (OPS-1905/OPS-2077) the
  repo never saw; md5-compare repo vs gdrive copies before assuming
  the committed version is canonical.
- A dispatch checkpoint commit can sweep hundreds of .dispatch-scratch
  files into the branch — cherry-pick the real work commit only, not
  the checkpoint, when re-landing.
