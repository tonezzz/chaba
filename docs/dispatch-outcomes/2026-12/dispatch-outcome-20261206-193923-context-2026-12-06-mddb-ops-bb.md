# Dispatch outcome — mddb-ops compaction automation (MEM-1870)

Card: `mddb-ops-compaction-automation-growth-detect-cadence-7b3e1f`
Branch: `dispatch/20261206-193923-context-2026-12-06-mddb-ops-bb`

## What I found

Most of this card was already implemented and merged before this dispatch ran:

- **Layer 1 (detect)** — PR #321 (`99f93dab390`) landed `scripts/ops/mddb-growth-check.py`
  plus the `mddb-ops-growth-check` job in `ssot.jobs.yml` (daily 08:45 +07 on **idc02**,
  not idc03 — a deliberate prior-dispatch choice documented in the job note).
- **Layer 2 (cadence)** — card `mddb-ops-compaction-cadence` (MEM-1868, done) shipped
  **option A**: `mddb-ops-compact` weekly timer on tony-dell, Sun 06:30 +07, verified
  active (next run 2026-12-13). The spec's recommended option B was never picked by
  Tony; A is what is deployed.
- **Layer 3** — `mddb-backup-offload` job declared + units generated, and the
  precompact cleanup card `delete-mddb-ops-precompact-20261206-rollback` (MEM-1872)
  already exists in backlog gated to Sun 2026-12-13.
- PR #320 is merged (`5689cfcd0ee`); the compact lane ran successfully 3x on 2026-12-06.

## What I changed / did

1. **Verified live state on idc02/idc03/tony-dell** (read-only probes).
2. **First growth-check report produced**: manually started
   `mddb-ops-growth-check.service` on idc02 — SUCCESS, wrote
   `reports/mddb-growth/{latest.json,stats.jsonl}`: db=3.33GiB, docs=287415,
   trips=none. Timer armed for Mon 2026-12-07 08:45 +07.
3. **Closed the real gap — offload timer was never installed on idc03**:
   `~/.local/bin/mddb-backup-offload.sh` existed but
   `mddb-backup-offload.timer` was not found. Installed the rendered units to
   `~/.config/systemd/user/`, daemon-reload, `enable --now`. Now armed:
   first run Sun 2026-12-13 10:00 +07.
4. **Fixed a bug in `mddb-growth-check.py`**: a quiet first `--emit` run posted a
   spurious "back under thresholds" inbox note (no preceding alert). Now posts only
   on real transitions (trip, trip-set change, or recovery). Committed on the
   dispatch branch — reaches idc02 via repo-sync after merge.
5. **Escalated the Layer-2 pick** via board request
   (`layer-2-cadence-pick-keep-a-weekly-sun-0-fd585c`): keep A (already live) vs
   switch to B. Default if unanswered: keep A.
6. Wrote trail doc `docs/ssot/jobs/mddb/2026-12-06-compaction-automation-verify-closeout.yml`.

## How to verify

- `ssh idc02 'cat ~/CascadeProjects/chaba/reports/mddb-growth/latest.json'` — first sample.
- `ssh idc03 'systemctl --user list-timers | grep offload'` — timer armed, Sun 10:00.
- `ssh tony-dell 'systemctl --user list-timers | grep compact'` — weekly cadence live.
- Board request on the card awaits Tony's A/B confirm.

lessons:
- ssot.jobs.yml jobs can be declared+generated yet never installed on the target host — always check `systemctl --user list-timers` on the host, not just the rendered units in git.
- render-jobs.py `--install` writes to the LOCAL ~/.config/systemd/user — for remote hosts you must run it there or scp the generated units + enable manually.
- First-run state bugs hide in dedupe-by-signature emitters: an unset state key compares unequal to everything, firing a spurious "recovery" note.
