# Dispatch outcome — 20261201-210141-remaining-work-1-merge-origin-

Card: `tony-dell-devin-earlyoom-startup-fix` (attempt 2)
Branch: `dispatch/20261201-210141-remaining-work-1-merge-origin-` (local commits only — NOT pushed, per dispatch rails)

## What changed

1. **Merge of prior attempt's work** — merged the prior dispatch branch
   (`dispatch/20261201-202654-...`, attempt 1's pushed work) into this
   worktree as merge commit `52da5e46c1a`. The only real conflict was
   `ansible/playbooks/zram-swap-deploy.yml` (the file that failed
   merge-sweep last time): resolved by combining master's `--limit`
   usage docs with the dispatch's `zram_deploy_hosts` parameterization;
   the debug message uses unquoted `{{ inventory_hostname }}`.
   All touched YAML validated with `yaml.safe_load`.

2. **Seat decision codified (`keep-lxqt-0`)** — Tony answered
   `keep-lxqt-0` / `proceed` on 2026-12-01: the GDM-managed LXQt session
   on tty2/:0 is the physical seat. Commit `7f2fb7a5b4f` updates:
   - `AGENTS.md` — devin-desktop runbook now targets `:0`; legacy
     `xfce-seat`/`xorg-seat` `:1` path marked pending-retirement.
   - `docs/ssot/infrastructure/ssot.audit.hosts.yml` — added `gdm.service`
     as the critical seat unit; `xorg-seat`/`xfce-seat`/
     `barrier-pin-vt.timer` flipped to `expected_state: inactive`,
     `critical: false`, pending-retirement notes.
   - `docs/ssot/infrastructure/ssot.operations.yml` — post-restart checks
     now probe `:0` Xorg + lxqt-session and expect the legacy stack
     stopped; known-issue text rewritten for the :0 seat.
   - `docs/ssot/ssot.mysystem.home.yml` + `public/` copy — screen-timeout
     and Physical Display sections describe tty2/:0 seat; legacy units
     labeled PENDING RETIREMENT.
   - `docs/overview/hosts.tony-dell.yml` + `public/` copy — Physical seat
     line updated; verify commands expect `:0`.
   - `docs/kb/host-reboot-verification.md` — step 5 checks `:0`/lxqt and
     legacy units inactive; 2026-09-07 historical section annotated
     SUPERSEDED.
   - `ansible/playbooks/host-login-screen.yml` — tony-dell play probes
     `:0` Xorg + lxqt-session + gdm instead of the `:1` units; drift flag
     updated; header comments rewritten.
   - `docs/ssot/infrastructure/ssot.tony-dell-monitoring.yml`,
     `ssot.security.tony-dell.yml`, `tony-dell-drain-plan.md`,
     `docs/kb/health-check-tabs.md` — seat references updated.

3. **Job doc** — `docs/ssot/jobs/infrastructure/
   2026-12-01-tony-dell-earlyoom-zram-seat-drift.yml` records the full
   incident codification: live zram state, earlyoom `--avoid
   devin-desktop` exemption, `keep-lxqt-0` decision, all changes, and
   open items.

## Assessment of remaining-work items

- **(1) Merge fix/tony-dell-earlyoom-devin** — done via merge commit
  `52da5e46c1a`; conflict resolved. Branch is local-only; merge-sweep /
  dispatcher lands it. The prior `merge-conflict` board request is now
  resolved by this resolution — final comms posted on the card.
- **(2) zram for tony-dell** — already live and codified by attempt 1
  (`/dev/zram0` 8G zstd prio 100 ahead of the 8G dell-swap partition;
  `zram-swap.service` enabled). This run parameterized
  `zram-swap-deploy.yml` (`zram_deploy_hosts`) and added `zram_size: 8G`
  to `hosts.yml` + the audit census entry — all merged in.
- **(3) Display drift** — DECIDED: keep GDM LXQt on tty2/:0. All repo
  docs/checks updated. Host-side disable of `xfce-seat.service`,
  `xorg-seat.service`, `barrier-pin-vt.timer` remains a separate apply
  step (recorded in job doc `open_items.seat_cleanup`).
- **(4) In-app updater notice** — cosmetic only: `product.json`
  `updateUrl` points at `windsurf-stable.codeium.com` while the apt repo
  is `windsurf-stable.codeiumdata.com`; apt candidate == installed
  3.15.14. No action; documented in job doc `open_items.updater_feed`.

## How to verify

- `git log --oneline -3` on this branch: `7f2fb7a5b4f` (seat codification),
  `52da5e46c1a` (merge of attempt-1 work).
- `python3 -c "import yaml; yaml.safe_load(open(f))"` on any touched YAML.
- `grep -n "tty2/:0\|pending.retirement\|PENDING RETIREMENT" AGENTS.md
  docs/ssot/infrastructure/ssot.audit.hosts.yml
  docs/ssot/infrastructure/ssot.operations.yml` shows the :0 seat model.
- Card comms on `tony-dell-devin-earlyoom-startup-fix` carry the final
  summary; the open `merge-conflict` request is answered by the resolved
  `zram-swap-deploy.yml`.

lessons:
  - "Worktree path in this dispatch is dispatch-wt-20261201-210141-... — easy to typo as 20261001; verify pwd before file ops."
  - "The seat is GDM LXQt on tty2/:0 (X0 owned by tony); :1/vt7 xfce stack is legacy pending-retirement — do not restart it as the seat."
  - "systemctl --user probes must run in the user session; over ssh check `systemctl --user is-active` or read /run/user/1000 bus, not the system manager."
  - "zram-swap-deploy.yml parameterized via zram_deploy_hosts; merge conflict with master's --limit docs resolved by keeping both."
