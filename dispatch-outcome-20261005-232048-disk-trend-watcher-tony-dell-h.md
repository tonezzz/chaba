# Dispatch outcome — lab-disk-trend-watch

## What changed

- **`scripts/ada/disk-trend-watch.py`** (new) — periodic disk-trend watcher in
  the cms-auto-health family, hooked into the kanban-sync health lane
  (15-min tick on tony-dell). Per host in `ssot.audit.hosts.yml` it runs one
  SSH probe: `df -PTk`/`df -Pk` (fstype-filtered, same-device mounts deduped)
  plus `du -sk` on a dir watchlist (`~/.cache` + children + `/var/log`, so
  yt-live-media is caught automatically when it regrows). Samples append to
  `~/var/chaba/health/disk-trend.jsonl`; a least-squares KiB/day slope per
  host+mount over a 7d window forecasts days-to-full (needs ≥6h sample span).
  Alerts open `disk-auto-<host>-<mount>` cards in review — at ≥90% used or
  forecast to fill ≤7d — and auto-close on recovery; one batched push per
  tick for newly opened cards. `--report` prints the trend table;
  `--sample-file` injects fixtures; `--selftest` runs a synthetic >90%
  fixture end-to-end.
- **`scripts/board/board_notify.py`** — `send()` accepts a comma-separated
  channel list (`ha,yomi`); fans out, True when any channel accepts.
- **`scripts/ada/kanban-sync.sh`** — runs the watcher after vcast-auto-health
  with `--reports-root "$SRC/reports"` (cards commit via the existing
  `git add cards/` block; reports go to the served checkout so the detached
  worktree stays ff-clean).
- **`docs/ssot/infrastructure/ssot.reports.yml`** — new L1 node `disk-trend`
  under the `fleet` domain (meta + artifact at `reports/disk-trend/`).
- **`docs/ssot/jobs/infrastructure/2026-10-05-disk-trend-watch.yml`** — full
  design/decision/limitations record.

## Alerting semantics

- pct ≥ `DISK_TREND_CRIT_PCT` (90) → critical card; days-to-full ≤
  `DISK_TREND_FILL_D` (7) → fill card. Top growers (24h du delta ≥256MiB)
  are flagged in the report and inside card notes.
- Push channels default `ha,yomi`: HA iPhone push is live now; the LINE leg
  activates once the yomi session is restored and `BOARD_NOTIFY_YOMI_CHAT`
  is set (per the board-request-notify channel decision — LINE was dead at
  implementation time, fails soft until configured).

## Verification

- `--selftest` → PASS: synthetic 92% host produced `disk-auto-synth-dell-root`
  (review, high), file-channel push fired, trend +13.33 GiB/d → 3.0d to full,
  yt-live-media flagged +2.0 GiB/24h.
- Trend-only path: 70% mount at +25 GiB/d → "fills in ~2.4d" card + push
  (fires below the instantaneous 90% threshold — the gap this card exists for).
- Re-run on an open card → updates in place, no duplicate push; flat history →
  auto-close to done.
- Live run on tony-dell: 5/6 hosts reachable (macbook offline), 14 mounts
  trended, history seeded at `~/var/chaba/health/disk-trend.jsonl`, 0 alerts
  (`/` at 81%).
- `node scripts/ssot-validate-all.mjs`: the new job doc validates (fixed a
  missing `title`); the only other error is preexisting on
  `jobs/kanban/2026-10-05-board-request-notify.yml` (same missing field,
  untouched).

## After merge

The next kanban-sync tick starts accumulating real trend samples; forecasts
become meaningful after ~6h of history. Known limits and followups are in
the job doc (push-on-open only, du watchlist scope, macbook reachability).
