# Dispatch outcome — tony-dell-devin-earlyoom-startup-fix (remaining work)

Branch: `dispatch/20261201-202654-remaining-work-1-merge-origin-` (2 commits on origin/master; NOT pushed per dispatch rails — merge-sweep/dispatcher lands it).

## 1. Merge fix/tony-dell-earlyoom-devin — DONE
- The branch was **not on `origin`** (tony-dell:~/CascadeProjects/chaba) despite the card saying "origin/" — it was pushed to the **github remote** (`git@github.com:tonezzz/chaba.git`, commit `0a144f2`). Fetched and merged clean (`a6b5147`): adds `ansible/playbooks/earlyoom-avoid-devin-desktop.yml` (159 lines, already live on tony-dell — codification only).

## 2. zram for tony-dell — ALREADY LIVE, now codified
- Verified on host: `/dev/zram0` zstd 8G prio 100 ahead of the 8G `/dev/nvme0n1p2` dell-swap partition; `zram-swap.service` enabled+active since 2026-12-01 20:29 +07; setup script byte-matches the fleet template render. earlyoom swap arm now has real headroom.
- Codified: `zram-swap-deploy.yml` hosts parameterized (`-e zram_deploy_hosts=<host>`), `zram_size: 8G` added to tony-dell in `ansible/inventory/hosts.yml`, `zram-swap.service` added to tony-dell census in `ssot.audit.hosts.yml` (`c5c1b9d`).

## 3. Display drift — DECISION REQUESTED (board request `tony-dell-seat-drift-since-2026-11-30-ph-be76da`)
- Verified live: GDM→LXQt on tty2/:0 is the physical foreground since 2026-11-30; xfce-seat (user unit) still active on :1/vt7, xorg-seat (system) still runs root Xorg :1. `barrier-pin-vt.timer` is active but correctly does NOT steal the real session. devin watchdog + screen-blank-seat already target :0.
- AGENTS.md ~L405-455 and audit notes still document :1/vt7 xfce as the seat and claim GDM autologin disabled — stale pending Tony's choice. Recommended option A (keep LXQt :0, retire xfce/:1 stack) in the request.

## 4. In-app updater — COSMETIC, documented
- `dpkg`: devin-desktop 3.15.14-1795636274 installed == apt candidate (windsurf-stable.codeiumdata.com apt repo). The banner comes from the app's own updater feed `updateUrl: https://windsurf-stable.codeium.com` in product.json — different feed, expected divergence. No action.

## Deliverables
- Merge commit `a6b5147` + codification commit `c5c1b9d` on the dispatch branch.
- Job doc: `docs/ssot/jobs/infrastructure/2026-12-01-tony-dell-earlyoom-zram-seat-drift.yml` (live state, evidence, rollback, open items).
- Open board request for the seat decision; card comms posted throughout.

## Verify
- `git log --oneline -3` on the dispatch branch; `git show c5c1b9d --stat`.
- On tony-dell: `swapon --show`, `systemctl status zram-swap.service`, `zramctl`.
- Seat decision: watch card comms / answers.jsonl for request `tony-dell-seat-drift-since-2026-11-30-ph-be76da`.

lessons:
- The fix branch lived on the github remote, not origin — ls-remote both before declaring a pushed branch missing.
- barrier-pin-vt.sh intentionally won't chvt away from a real non-greeter session; active timer + unpinned vt is expected, not a bug.
- `systemctl is-active` over ssh checks the system manager — xfce-seat/barrier-pin-vt are user units; use `systemctl --user`.
