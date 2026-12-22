# Dispatch outcome — idc03-zram-swap-dead-kernel-6-8-0-155

## What happened

idc03 rebooted 2026-12-22 09:40 onto kernel 6.8.0-155-generic. The kernel
upgrade installed linux-image/linux-modules for 155 but not
`linux-modules-extra-6.8.0-155-generic` (only the 6.8.0-151 copy remained).
zram.ko ships in linux-modules-extra on Ubuntu generic kernels, so
`modinfo zram` failed, and zram-swap.service crash-looped every ~5s
(NRestarts reached 3124) leaving only the 4 GiB /swapfile active.

## Fix applied

Re-ran the existing playbook — no edits needed:

```
cd ansible
ansible-playbook playbooks/zram-swap-deploy.yml --check --diff --limit idc03   # clean
ansible-playbook playbooks/zram-swap-deploy.yml --limit idc03                  # changed=1 (apt only)
```

The playbook's modinfo probe installed `linux-modules-extra-6.8.0-155-generic`
and restarted zram-swap.service. Unit files/scripts were already in desired
state (ok=11, changed=1, failed=0).

## Verification (live on idc03, ~14:10 +07)

- `zramctl` → `/dev/zram0 zstd 8G`, 4 streams, [SWAP], ~14 MiB already absorbed
- `/proc/swaps` → `/dev/zram0 partition 8G prio 100` ahead of `/swapfile file 4G prio -2`
- `free -m` → Swap total 12287 MiB (was 4095 during outage) — ~12 GB restored
- `systemctl show zram-swap` → ActiveState=active, SubState=exited,
  ExecMainStatus=0; NRestarts flat at 3124 across 20s+ sampling (was +1/~5s)
- `modinfo zram` → resolves under /lib/modules/6.8.0-155-generic/
- `dpkg -l linux-modules-extra-6.8.0-155-generic` → ii
- Other kernel modules: every `lsmod` entry resolves into the 155 module
  tree (0 missing); `systemctl --failed` = 0; no pending kernel upgrades;
  no /var/crash dumps. The missing extra package only affected never-loaded
  modules besides zram.
- `python3 scripts/audit-hosts.py --host idc03` → report at
  `reports/audit-hosts/idc03-20261222-141031.yml`; zram-swap.service shows
  `enabled` with no delta. Remaining deltas are pre-existing and unrelated
  (phone-watchdog units, etc-snapshot.timer, failed chaba-kanban-brief +
  trade-api user services, chaba-tony-dell split-brain checkout) — left for
  their own cards.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-22-idc03-zram-swap-kernel-6-8-0-155.yml`
  — full job trail (context, change, verification, rollback, followups)
- `reports/audit-hosts/idc03-20261222-141031.yml` — post-fix hygiene audit
- No code/playbook changes were needed; the deployed stack self-healed via
  its own declared converge path.

## Followup worth carding

Nothing auto-installs `linux-modules-extra-<newkver>` on kernel upgrade —
the failure is a silent crash-loop until earlyoom's swap-total line or a
journal read catches it. Options: a `modinfo zram || apt install
linux-modules-extra-$(uname -r)` check folded into an existing periodic
converge, or an apt hook. Not filed as a card in this dispatch (out of
spec scope) — noted in the job doc followups.

spec_coverage:
  - item: "restore zram swap on idc03 under kernel 6.8.0-155 (run ansible zram-swap playbook or install linux-modules-extra)"
    status: done
    note: "playbooks/zram-swap-deploy.yml --limit idc03 converged; linux-modules-extra-6.8.0-155-generic installed, zram0 8G zstd prio 100 live"
  - item: "systemctl restart zram-swap"
    status: done
    note: "playbook's systemd_service task restarted it; ActiveState=active ExecMainStatus=0"
  - item: "verify zramctl shows /dev/zram0 8G zstd prio 100 and /proc/swaps lists it"
    status: done
    note: "zramctl + /proc/swaps both confirm; 13.8M already swapped in"
  - item: "check whether other idc03 kernel-dependent modules are also missing post-upgrade"
    status: done
    note: "0 lsmod entries unresolved under 6.8.0-155; systemctl --failed=0; whole extra-package gap closed by the install"
  - item: "follow docs/kb/host-hygiene-rules.md; verify with scripts/audit-hosts.py --host idc03"
    status: done
    note: "audit run post-fix; report reports/audit-hosts/idc03-20261222-141031.yml, no zram delta"
  - item: "done-when: zram-swap.service active, zram0 in /proc/swaps, restart counter stops climbing, swap total ~12GB"
    status: done
    note: "all four verified live; NRestarts flat at 3124 (lifetime counter, does not reset); Swap total 12287 MiB"

lessons:
  - Ubuntu kernel upgrades via linux-image-virtual do NOT pull linux-modules-extra-<newkver> — the failure is a crash-looping oneshot, invisible until swap pressure or journal review.
  - The zram-swap-deploy playbook was already correct and idempotent — re-converge the playbook before hand-installing packages; its modinfo->apt path is the declared fix.
  - oneshot NRestarts is a lifetime counter — prove a crash loop stopped via ActiveState + flat counter, not NRestarts=0.
