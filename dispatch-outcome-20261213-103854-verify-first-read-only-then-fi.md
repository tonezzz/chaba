# Dispatch outcome — 20261213-103854-verify-first-read-only-then-fi

Card: `news-jobs-duplicate-timers-cleanup` (OPS-2274)
Branch: `dispatch/20261213-103854-verify-first-read-only-then-fi`
Commits: `96ee4e6a3e5` (main change, 86 files), `d060e43d306` (jobs trail doc)

## What changed

### 1. Duplicate news-pipeline timers — deduped to idc03

Root cause: the OPS-2068 stale-branch merge (documented in
`docs/ssot/jobs/ops/2026-12-12-ops2068-rebalance-loopback-deps.yml`)
resurrected dual-host entries in `ssot.jobs.yml`, so every job below ran
on BOTH hosts. All live units carried the "rendered from ssot.jobs.yml"
marker — manifest-rendered, not ad-hoc.

Removed from `docs/ssot/infrastructure/ssot.jobs.yml` (14 host entries):

- **tony_dell**: `news-flood`, `wp-news-fetch`, `wp-news-situation`,
  `wp-lane-timeline`, `line-chat-timeline`, `kraut-rain-watch`,
  `chaba-nag`, `chaba-report-watch`, `chaba-repeat-asks-sync`,
  `gmail-mail-watch`, `hotmail-mail-watch`, `gmail-mail-archive`,
  `hotmail-mail-archive`, `mail-finance-digest`
- **tony_omen**: `focus-dispatcher-overnight`, `ada-tg-webhook-watch`,
  `devin-dispatch-tg-watch` (dormant/broken-per-OPS-2068 leftovers)

Direction correction mid-task: the mail jobs' canonical host is **idc03**,
not tony_dell — `board_notify` tg POSTs to ada-tg-relay `127.0.0.1:8911`
which is loopback on idc03 only (verified: dell's own :8911 refuses
connections; units carry no `BOARD_NOTIFY_TG_SEND_URL` override). The
OPS-2068 trail doc had already flagged the dell mail copies as silently
dead since 2026-12-08. idc03 entries kept + re-armed; dell entries
removed.

`wp-lane-timeline` idc03 entry moved `every: 15m` → `on_calendar: */15`
(wall-clock cadence + 5min randomized delay). Surviving canonical
entries got dedup-justification notes. Follow-up card filed:
`wp-lane-timeline-empty-items-session-ids-gone` (OPS-2278) — on idc03
the local journal has zero `session=` matches so it writes items=0.

Re-rendered `systemd/generated/` + `docs/ssot/generated/jobs.*.yml`;
pruned 10 stale `systemd/generated/tony_dell/` mail unit files
(render-jobs.py writes but never deletes orphans).

### 2. Live host convergence

- **idc03**: installed 5 mail unit pairs from `systemd/generated/idc03/`,
  `enable --now` all timers — watch timers fired immediately, archives +
  digest scheduled. `list-timers` shows exactly one timer per news job.
- **tony_dell**: removed unit files + `timers.target.wants` symlinks for
  all 14 retired jobs, `daemon-reload` + `reset-failed` — zero matching
  timers/files remain.
- **tony_omen**: removed orphaned `focus-dispatcher-overnight.service.d`
  drop-in; no tg-watch/overnight units remain.

### 3. Trade drift (OPS-2197)

- Deleted `stacks/web/public/apps/trade/` (tradecanvas-ui + wick-ui,
  77 files), `trade`/`trade-tradecanvas-ui`/`trade-wick-ui` entries in
  `stacks/web/public/apps/apps.yml`, trade-api/trading-terminal checks
  in `stacks/web/public/ssot.health.yml`.
- `docs/ssot/apps/ssot.apps.trade.yml` → status retired/superseded by
  gold lab.
- chaba-h3 `public/apps/trade` already removed via pushed commit
  `ac73636f2` on `chaba.h3` branch. Edge Caddyfile verified clean (routes
  retired earlier in ssot.routes.yml).
- Verified 404 on `chaba.h3.gizmo-thailand.com/apps/trade/...`,
  `idc02.taila0626a.ts.net/apps/trade/...`, and
  `idc02.taila0626a.ts.net/chaba-h3/apps/trade/...`.
- Backups on idc02: `apps-trade-20261213`, `chaba-h3-apps-trade-20261213`.

### 4. Other dual-host audit

36 remaining multi-host job ids audited — all justified: per-host-local
state jobs (fleet-restic-backup, dispatch-wt-clean, log-shipper,
runner-tools-converge, etc.), different-lane variants
(tool-events-emit-ada ada-voice vs ada-dev, cam-wall-pull-vps idc02 vs
idc03), or notes that already explain the split. `chaba-kb-audit`
con01+omen share an id but are different jobs (weekly chain vs Sun
audit). `kk-mac-model-status` dell+idc02 each annotate their own local
picker file.

## Verification

- `systemctl --user list-timers` on both hosts: one canonical timer per
  news job on idc03; zero retired-job timers on tony_dell/tony_omen.
- Mail timers on idc03 enabled and scheduled (watch fired on enable).
- `scripts/render-jobs.py` + `render-jobs-catalog.py` clean re-render;
  YAML + SSOT validation passed in pre-commit.
- `scripts/ops/jobs-render-drift.py`: remaining FAILs are pre-existing
  at HEAD (dispatch-wt-clean description drift idc03/mn01,
  ansible-disk-remediate-dell orphan) — unrelated.
- All `/apps/trade` URLs return 404.

## How to verify

```
ssh idc03 'systemctl --user list-timers | grep -E "wp-news|news-flood|lane-timeline|mail-"'
ssh tony-dell 'systemctl --user list-timers | grep -E "wp-news|news-flood|lane-timeline|mail-"'   # expect empty
curl -s -o /dev/null -w '%{http_code}' https://chaba.h3.gizmo-thailand.com/apps/trade/            # 404
python3 scripts/ops/jobs-render-drift.py
```

lessons:
- Dedup direction for board_notify tg jobs: the relay binds 127.0.0.1:8911 on idc03 only — tony_dell copies can never deliver TG pushes; verify the notify path per host before picking the survivor.
- render-jobs.py never deletes stale files in systemd/generated/<host>/ — after removing manifest entries, diff the dir against the job list and rm orphans by hand (10 stale dell mail units found this way).
- The OPS-2068 stale-branch merge left BOTH entries per job id in ssot.jobs.yml; when auditing duplicates, check `git log -p` for merge commits that resurrected removed blocks.
- wp-lane-timeline on idc03 writes items=0 every 15min — local journal has no ada-ai-kraut session= ids since ~Dec 11; tracked as OPS-2278.
- chaba.h3-gizmo Plesk host syncs the chaba.h3 branch on its own cadence — a pushed commit can take a while to 404 the retired UI; recheck later rather than assuming failure.
