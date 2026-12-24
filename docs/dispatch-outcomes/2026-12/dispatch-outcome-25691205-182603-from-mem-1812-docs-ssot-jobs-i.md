# Dispatch outcome — idc02-ocb-bench-memory-cap (MEM-1812 rec #1)

## What was found
- The batch ansible jobs from the 2026-12-05 pressure event (bench-edu-manage
  ~3.5h, security-plan.yml, archive-pack.yml) were NOT ssot.jobs.yml units —
  `systemd-cgls` on idc02 shows ansible-playbook / python bench / sleep
  processes as direct children of **openchamber.service** (OpenChamber agent
  panes). Any pane session can spawn arbitrary batch work inside that cgroup.
- ssot.jobs.yml's idc02 ansible jobs (audit-board, catalogs) are separate
  small read-only units — unaffected, out of scope.
- openchamber.service was unbounded (MemoryMax/MemorySwapMax=infinity);
  live dig: 2.57G mem / 2.29G swap current, peaks 6.0G/2.6G since restart.
- Governance path: systemd-governance.yml owns CPU/IO weights only (memory
  excluded by design); the memory-cap precedent is idc03-memory-guard.yml
  (drop-in + set-property, gated apply, no restart). Routing benches to
  tony-omen was rejected as primary fix — pane-spawned work is ad-hoc and
  cannot be statically routed; the cgroup bound is the enforceable gate.

## What changed (commit 6c5079e848f on dispatch branch)
- `ansible/playbooks/idc02-ocb-memory-guard.yml` — new gated playbook
  (idc02_ocb_memory_guard_approved + card_id). Installs
  `~/.config/systemd/user/openchamber.service.d/60-memory-guard.conf`:
  MemoryHigh=4096M / MemoryMax=8192M / MemorySwapMax=2048M, daemon-reload,
  live `set-property` — no service restart. Verify task asserts effective
  cgroup values.
- `docs/ssot/jobs/infrastructure/2026-12-05-idc02-ocb-memory-cap.yml` —
  evidence trail (findings, bounds rationale, rollback, follow-ups).

## Applied + verified
- `--check --diff --limit idc02` clean (new drop-in + dir mode 0775->0755 only).
- Real run: ok=7 changed=2 failed=0.
- Live verify on idc02: MemoryHigh=4G, MemoryMax=8G, MemorySwapMax=2G at both
  systemctl and cgroup fs level; openchamber.service stayed active throughout.

## How to verify
- `ssh idc02 'systemctl --user show openchamber.service -p MemoryHigh,MemoryMax,MemorySwapMax'`
- `ssh idc02 'cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/openchamber.service/memory.{high,max,swap.max}'`
- Re-run: `cd ansible && ansible-playbook playbooks/idc02-ocb-memory-guard.yml --check --diff --limit idc02`

## Notes / follow-ups
- tony-dell's fallback ocb pane has the same unbounded exposure — noted in
  evidence file; worth a hosts-var extension if it stays past soak.
- Bounds are ceilings, not targets: MemorySwapMax=2G caps NEW swap growth
  (current 2.29G drains via reclaim under pressure); MemoryHigh throttles
  before Max kills. Pane is not an OOM-preferred victim.
- Rollback documented in the evidence file (delete drop-in + reset props).

lessons:
- OpenChamber/agent panes are batch-launch surfaces: heavy ansible/bench work spawned by pane sessions lands inside the pane's service cgroup — bounding the pane unit is the only enforceable gate; there is no job list to reroute.
- systemd-governance.yml deliberately excludes memory caps; per-host memory bounds follow the idc03-memory-guard.yml pattern (gated playbook, drop-in + set-property, no restart) — reuse that shape for new hosts/units.
- `systemd-cgls --user-unit <unit>` on the target is the fast way to prove which cgroup a runaway process actually lives in before choosing the cap target.
