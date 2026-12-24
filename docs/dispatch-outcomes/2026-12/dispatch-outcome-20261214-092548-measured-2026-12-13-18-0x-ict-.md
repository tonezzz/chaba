# Dispatch outcome — tony-dell-tmp-pressure (OPS-2344)

## What was done

**(a) One-time reap on tony-dell — DONE.** `/tmp` tmpfs 7.5G went from
6.0G used (80%) to 790M (11%), verified by `df -h` post-reap.

Verified before deleting: `lsof +D` = 0 open files on every candidate,
`/proc/*/cwd` scan = no process cwd under /tmp, `ps` = no
pytest/takeout/dispatch-merge running. `/tmp/devin-overflows-1000`
was explicitly excluded — live devin-dispatch sessions on tony-dell
were writing into it during the reap.

Removed:
- `takeout-x-djhlr8ow` 2.1G — stale extract.py scratch (in.zip + empty
  out/, 10d old, extraction finished/abandoned)
- `chrome-main-cache` 868M — stale tmpfs cache (no chrome holds it;
  intentional cache dir from google-chrome-launcher.sh, regenerates)
- `pytest-of-tony` 691M — finished pytest tmp dirs
- `/tmp/chaba-sec1936` 642M + `/tmp/dispatch-merge-zwf93dr9` 503M —
  **registered git worktrees** of `~/CascadeProjects/chaba`; removed
  via `git worktree remove --force` (plain rm -rf would leave stale
  worktree admin entries)
- `pc-tree` 230M — plain dir copy, not git
- `bnb0.45.5/0.46.1/0.48.2/0.50.2` ~237M — bitsandbytes wheels
- `pdfenv tns-unlock gmail-harvest-tmp ada-voice-ops-rcbilq1n
  chaba-lbc juc-test set_js subsdbg` — small stale dirs

**(b) Durable fix — DECLARED + rendered.**

- New `scripts/ops/tmp-reaper.py` (modeled on `nest-worker-gc.py`):
  6-hourly reaper for /tmp. Pattern tier (dispatch-*, takeout-x-*,
  pytest-*, chaba-*, bnb[0-9]*, `tmp.*` mktemp dirs, and
  `devin-overflows-*/shell-*` children) at 24h idle; generic tier
  (non-whitelisted top-level entries) at 7d. Live-gate = /proc
  cmdline+cwd+open-fd scan AND newest-mtime-in-tree. Pressure mode
  (>60% fs used): pattern 6h / generic 2d. Dot-entries and system
  prefixes (systemd-private-*, snap.*, ssh-*, tmux-, X11/pulse sockets)
  never touched.
- Declared in `ssot.jobs.yml` (`id: tmp-reaper`, host `tony_dell`,
  `00,06,12,18:20 Asia/Bangkok`, Persistent, emit_run+metrics).
- Units rendered: `systemd/generated/tony_dell/tmp-reaper.{service,timer}`.
  `render-jobs.py --host tony_dell --check` → OK 501 jobs.
- **Install pending merge** — dispatch close-out does not install
  units; after merge the exec checkout syncs and
  `render-jobs.py --host tony_dell --install` activates it.
- Dry-run verified on tony-dell: ~20k candidates, live-gate correctly
  held the flameshot lock and the test's own files.

**(c) Writer redirects — DONE.**

- `scripts/adobe-stock/reindex-sync.sh`: `mktemp -d` →
  `$HOME/var/tmp/adobe-reindex.XXXXXX` (`ADOBE_REINDEX_WORK_ROOT`
  override). reindex.json no longer touches tmpfs — removes the
  EDQUOT failure mode.
- `tools/extract.py`: default `takeout-x-*` workdir /tmp → `~/var/tmp`
  (the ~2GB in.zip + extracted photos were the single biggest tmpfs
  consumer). `--workdir` unchanged.

## Verification

- `/tmp` on tony-dell: 80% → 11% post-reap; 12% at 10:04 (`df -h`).
- **adobe-stock-reindex-sync 10:01 ICT run: PASSED** — status=0/SUCCESS,
  "indexes published to gdrive + synced to idc02 workspace",
  job-emit rc=0 (verified via systemctl + journalctl on tony-dell).
- `python3 -m py_compile` clean on both scripts; `bash -n` clean;
  ssot.jobs.yml YAML-valid; `render-jobs.py --host tony_dell --check`
  → OK 501 jobs; tmp-reaper.py dry-run on tony-dell verified live-gate.

## Files changed

- `scripts/ops/tmp-reaper.py` (new)
- `docs/ssot/infrastructure/ssot.jobs.yml` (+tmp-reaper job)
- `systemd/generated/tony_dell/tmp-reaper.{service,timer}` (new)
- `scripts/adobe-stock/reindex-sync.sh` (workdir → ~/var/tmp)
- `tools/extract.py` (default workdir → ~/var/tmp)
- `docs/ssot/jobs/infrastructure/2026-12-14-tony-dell-tmp-reaper.yml` (new)

lessons:
- /tmp on tony-dell accumulates ~20k top-level entries; big consumers are job scratch (takeout-x-*, dispatch-merge-*, pytest-of-*, mktemp tmp.*), not system files.
- chaba worktrees sometimes live UNDER /tmp (git worktree list showed /tmp/chaba-sec1936, /tmp/dispatch-merge-zwf93dr9) — use `git worktree remove --force` from the main checkout, never bare rm -rf.
- lsof +D is correct but slow on big trees; a /proc cmdline+cwd+fd token scan is the scalable live-gate (tmp-reaper.py tmp_refs()).
- devin-overflows-1000 is live whenever any devin session runs on the host — reap aged shell-* children, never the top dir.
- Prior two dispatch attempts failed on provider rate-limits (con01), not task errors — attempt 3 on tony-macbook completed cleanly.
