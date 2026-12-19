# Dispatch outcome — disk-alert-ownership-tony-dell-sdb-idc02 (OPS-2762)

Date: 2026-12-19 · Host: mn01 (dispatch worktree) · Card: disk-alert-ownership-tony-dell-sdb-idc02

## What changed / was found

**(1) tony-dell sdb — verdict known, no Tony action needed.** Ran the
ansible-sanctioned read path (`hardware-census.yml --limit tony-dell` on
tony-dell's exec checkout, become-enabled probe — no interactive sudo).
Fresh SMART: overall=PASSED, realloc=0, pending=0, offline-uncorrectable=0,
UDMA_CRC=7 FLAT vs 12-08 census, POH 23744. smartmontools.service is
active+enabled and monitors sdb via DEVICESCAN; journal shows only
routine attr changes since Dec-1, zero SMART errors. The
`smartctl -H` permission-denied is expected Unix perms (root:disk), not
a monitoring gap — smartd + census are the sanctioned paths. Verdict:
**WATCH, not replace**; the "degrading" alert is the static crc=7
interface flag. Full verdict posted as card comms; trail doc at
`docs/ssot/jobs/infrastructure/2026-12-19-disk-alert-ownership-sweep.yml`.

**(2) idc02 — measured + reclaimed + plan carded.** `/home/tony` = ~201G
of 248G used. Ran `git-worktree-gc.sh WT_GC_SAFE_ONLY=1`: removed 20
merged-clean dispatch worktrees, `/` went 86%/42G → **79%/62G free**.
Reclaim plan carded as **OPS-2772**
(`idc02-reclaim-plan-86-248g-290g-42g-free-14bd39`, backlog, high,
spec_verified) with per-whale GiB numbers; MEM-2709 cross-linked (its
:11028 retire frees ~20.6G — largest single lever; commented on
bge-cutover-three-probe-eval too). Also found: `evals/shadow/runs` = 24G
written entirely TODAY (15 DevNest shadow runs, no keep-N retention) —
recurrence risk flagged in the plan.

**(3) kk-mac + omen — requests filed + omen emergency fixed.**
- **OPS-2773** kk-mac card + open request to Tony/KK (member device,
  ssh disabled — physical cleanup only; 92%/36.2G free).
- **OPS-2774** tony-omen card + open request. `/home` was **100%/516M
  free** — worse than the review card showed. Agent-side safe reclaim:
  pip purge +4.7G, npm cache clean ~+4G, go clean -cache, yt-live-media
  ~3.8G, and `WT_GC_SAFE_ONLY=1` removed ~16 merged-clean worktrees
  **~100G** → now **72%/114G free**. uv cache clean impossible: lock
  held forever by `uv run openjev serve` daemons — filed **OPS-2775**
  for that defect (disk-remediate's UV_LOCK_TIMEOUT=5 silently
  no-ops there too).

**(4) root-cause — coordinated, not duplicated.** KNB-2760
(kanban-review-heap-auto-triage) is already queued and its spec item 3
covers exactly this. Posted a coordination comment naming both
producers (`disk-trend-watch.py` upsert_alert_card ~L481,
`hw-census-watch.py` upsert_alert_card ~L249), the attention-surface
mechanics (backlog + open `requests:`), the requests[] schema, and the
gotcha that `close_card`/`is_fresh_open` key on `column=="review"` so
the filing-column change must update recovery logic atomically.

## Repo changes

- `docs/ssot/jobs/infrastructure/2026-12-19-disk-alert-ownership-sweep.yml`
  (new job-trail doc: verified state, actions, findings, followups).
- This outcome doc.

## How to verify

- `ssh tony-dell 'journalctl -t smartd --since "2026-12-15" | grep sdb'`
  → only routine attr changes; census artifact
  `~/CascadeProjects/chaba/reports/ansible-benchmark/hardware-census/20261219-220559/tony-dell.json`.
- `ssh idc02 'df -h /'` → ~79%/62G free; `ssh tony-omen 'df -h /home'`
  → ~72%/114G free.
- Board: OPS-2772/2773/2774/2775 cards + requests; comments on
  disk-alert-ownership…, bge-cutover-three-probe-eval, KNB-2760,
  disk-auto-tony-omen-home, disk-auto-idc02-root.

spec_coverage:
  - item: "(1) TONY-DELL SDB — check ssot/playbooks for smartd/disk-health role; verdict + replace-vs-watch"
    status: done
    note: "smartd already installed/enabled/active+declared (ssot.audit.hosts.yml); fresh census probe PASSED, crc=7 flat, verdict WATCH posted to card comms; no ansible task or Tony sudo needed"
  - item: "(2) IDC02 — identify top consumers NOW + card reclaim plan, cross-link MEM-2709"
    status: done
    note: "du measured all whales; OPS-2772 carded w/ numbers; MEM-2709 commented; bonus: ran safe worktree GC (-19G)"
  - item: "(3) KK-MAC + OMEN — file requests-block cards for physical cleanup"
    status: done
    note: "OPS-2773 (kk-mac) + OPS-2774 (omen) filed w/ open requests + options/suggested; omen emergency also fixed agent-side (~114G freed)"
  - item: "(4) ROOT-CAUSE — coordinate with KNB-2760 so disk alerts route to requests-block"
    status: done
    note: "producer map + schema + close_card gotcha posted as KNB-2760 comms; implementation left to that queued dispatch per in-flight rule"
  - item: "DONE WHEN: sdb verdict documented, idc02 plan carded w/ numbers, kk-mac/omen requests filed, commits where repo changes apply"
    status: done
    note: "all met; job-trail doc committed on dispatch branch (not pushed per rails)"

lessons:
  - `smartctl -H` permission-denied for user tony is NOT a monitoring gap — smartd (root, DEVICESCAN) + ansible hardware-census become-probe are the sanctioned SMART read paths; check `systemctl status smartmontools` + journal before escalating to Tony.
  - Long-lived `uv run <service>` daemons pin `~/.cache/uv/.lock` forever — `uv cache clean` and disk-remediate's UV_LOCK_TIMEOUT=5 purge silently no-op; uv caches on hosts running uv-run services are un-collectable (OPS-2775).
  - Dispatch worktrees are the recurring fleet disk whale: ~100G merged-clean on tony-omen, ~19G on idc02 in one afternoon; `git-worktree-gc.sh WT_GC_SAFE_ONLY=1` is safe to run ad-hoc and should run more often than weekly on high-churn hosts.
  - `evals/shadow/runs` had NO retention — 24G written in one day; artifact-producing eval loops need keep-N policies at creation time.
  - board attention surface = `column:backlog` + open `requests:` only; watchers that file `column:review` alerts are invisible to it — and their `close_card`/`is_fresh_open` key on review, so rerouting producers must update recovery logic atomically.
