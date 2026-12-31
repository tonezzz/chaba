# dispatch-outcome — chaba-phone-supervisor-reconcile (OPS-3008)

Session: 20261231-005628-two-supervisors-now-coexist-on (con01, attempt 1)
Card: chaba-phone-supervisor-reconcile

## What changed

Reconciled the two coexisting supervisors on the Honor X5d (chaba-phone)
into the agreed asymmetric hierarchy — **svc.sh is now a supervisor
daemon owning ALL leaf services; nest-agent.py keeps only phone-home
logic plus a last-resort svc.sh liveness check**.

Spec correction applied (card comms 2026-12-22 20:05): the on-device
`svc.sh` was never a daemon — it was a per-service respawn *wrapper*
(`svc.sh <name> <cmd>`, backoff 5s×6→30s cap) invoked by start-all.sh's
pgrep-guarded `sup()` calls. The reconcile therefore ships NEW canonical
files rather than patching the old ones.

### New/changed files

- `scripts/host/chaba-phone/svc.sh` — supervisor daemon (new). Single
  instance via `flock ~/.svc-daemon.lock` for life; 10s tick re-reads
  `~/.chaba-services.conf` (live add/remove/edit); per-service state in
  `~/.svc-state/`; ≥3 quick fails → 300s cooldown (90s stable uptime
  resets counter); optional health-url probe every 60s → 3 consecutive
  non-200 → kill+respawn; per-service logs; `~/svc.log` 512K rotation.
  Liveness: `pgrep:<ERE>` (comma-OR) or `tcp:<port>` banner probe —
  sshd uses `tcp:8022` because `pgrep -f 'sshd.*8022'` never matches the
  real cmdline AND a CachedFreezer-frozen sshd accepts TCP but sends no
  banner (both failure modes covered).
- `scripts/host/chaba-phone/start-all.sh` — rewritten as flock-serialized
  (`~/.start-all.flock`, 60s wait) launcher that ONLY ensures the svc.sh
  daemon runs (liveness = flock probe on `.svc-daemon.lock`). Boot chain
  `00-start.sh → start-all.sh → svc.sh → leaves` unchanged; watchdog,
  bashrc hook, and phone-cmd callers unaffected.
- `scripts/host/chaba-phone/chaba-services.conf` — TSV leaf table →
  deployed as `~/.chaba-services.conf`. Leaves: sshd (tcp:8022),
  phoneapp.py, telemetry.py (require-path guarded — LIVE de-facto per
  OPS-3567), nest-agent.py, opencode-proxy (pgrep script|socat +
  `/global/health` probe — health-watch moved here from nest-agent.py).
  Retired do-not-re-add documented: board-watch.py, dcim-sync-loop.sh.
- `scripts/host/chaba-phone/nest-agent.py` — stripped `heal()` leaf
  checks, SERVICES list, opencode-proxy watch, proxy globals; added
  `supervisor_alive()` (pgrep `svc[.]sh` + flock test) +
  `ensure_supervisor()` every 60s → `start-all.sh`; `restart` verb now
  routes supervisor bounce / self execv / leaf-kill-through-svc.sh;
  `svc_supervisor` field added to status blob.
- `ansible/playbooks/phone-node.yml` — new gated verb `deploy-stack`
  (backs up on-device files, scp+sha256-verify 5 files, start-all adopts
  live leaves — no restart storm — restarts nest-agent for new code,
  verifies daemon+leaves+sshd banner). proxy-apply documented as
  superseded-but-compatible.
- `docs/ssot/apps/ssot.apps.android-node.yml` — services block rewritten
  for the new hierarchy; dcim-sync/board-watch marked RETIRED;
  telemetry.py status corrected to restored-de-facto.
- `docs/ssot/jobs/infrastructure/2026-12-31-chaba-phone-supervisor-reconcile.yml`
  — runbook/trail doc.
- MDDB `chaba-phone/device-state` — supervisor-architecture section
  rewritten + dated log line appended (surgical replace, rev-safe).

### Local verification (svc.sh exercised on con01, HOME=/tmp/svc-test)

- start-all spawns daemon once; second start-all silent no-op; direct
  second svc.sh exits clean on flock.
- Dead leaf → respawn next tick (fails #1, #2 observed live).
- 3rd quick fail → cooldown armed + last spawn; during cooldown dead
  leaf NOT respawned, throttle-logged once/300s. **Bug found+fixed by
  this test**: `sw()` wrote state to wrong filenames (arg order) so
  fails/cooldown/hf never persisted — cooldown could never engage.
- Log single-copy fix: `log()` is stdout-only; start-all owns the
  `~/svc.log` redirect (was double-logging every line).
- `bash -n` svc.sh/start-all.sh, `py_compile` nest-agent.py/nest_outbox.py,
  `ansible-playbook --syntax-check --check phone-node.yml` — all clean.

## Result

Code-complete and locally verified. **Live deploy + card VERIFY block
PENDING** — the Termux stack has been frozen ~4h (ssh :8022 banner
timeout via idc03 jump, phoneapp :8000 dead, adb mDNS endpoint offline);
native Chaba app alive (vc131) with auto-revive already firing ~30min
cadence. Per KNOWN_PITFALLS this is expected — ship code+tests, mark
live-verify pending.

On thaw, one command does the deploy:

```
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=deploy-stack -e phone_apply=true \
  -e card_id=chaba-phone-supervisor-reconcile
```

Then the card's kill-matrix verify (kill each leaf → exactly one
svc.sh respawn; kill svc.sh → nest-agent revives via start-all; kill
nest-agent → svc.sh revives; 24h no-duplicate check).

Terminal case documented honestly: both supervisors dead → only Termux
reopen/boot revives (native foreground revive = OPS-0075 lane).

## How to verify

- Repo: `git show` this branch — files under `scripts/host/chaba-phone/`
  + `ansible/playbooks/phone-node.yml` deploy-stack verb.
- On-device after deploy: `pgrep -af svc.sh` (one daemon),
  `tail ~/svc.log`, `cat ~/.svc-state/*`, conf live-edit test.
- SSOT: `docs/ssot/apps/ssot.apps.android-node.yml` services block.

spec_coverage:
  - item: "svc.sh = process supervisor owning ALL leaf services (sshd, telemetry.py, phoneapp.py, dcim-sync-loop.sh AND nest-agent.py) with exponential backoff (3 fails -> 5min cooldown)"
    status: partial
    note: "daemon+backoff+cooldown implemented & locally verified; dcim-sync-loop.sh deliberately EXCLUDED — retired 2026-12-23 per OPS-3567 drift card (native DcimSyncWorker); sshd included via tcp:8022; live deploy pending phone thaw"
  - item: "nest-agent.py = phone-home logic only + LAST-RESORT svc.sh check -> start-all.sh; REMOVE heal() leaf checks"
    status: done
    note: "heal()/SERVICES/proxy-watch removed; ensure_supervisor() every 60s; restart verbs rerouted; py_compile clean"
  - item: "All restart paths serialize through start-all.sh under flock; nest-agent keeps pidfile single-instance guard"
    status: done
    note: "start-all.sh flocks ~/.start-all.flock (60s wait) + svc.sh self-flocks ~/.svc-daemon.lock; raced spawns harmless; pidfile guard untouched"
  - item: "Boot chain unchanged: 00-start.sh -> start-all.sh -> svc.sh -> leaves"
    status: done
    note: "interfaces preserved — watchdog/bashrc/phone-cmd callers need no changes"
  - item: "VERIFY: kill each service -> one restart by correct owner; kill svc.sh -> nest-agent revives; kill nest-agent -> svc.sh revives; no dup after 24h"
    status: not-done
    note: "requires live phone — Termux frozen ~4h at authoring; deploy-stack verb + kill-matrix steps documented in runbook for post-thaw execution"
  - item: "Update MDDB chaba-phone/device-state when done"
    status: done
    note: "architecture section rewritten + dated log line appended (marked DEPLOY PENDING)"

lessons:
  - "pgrep -f self-match footgun is real in BOTH directions: unbracketed patterns in a sh -c wrapper kill the wrapper itself (harmless but confusing), and bracketed patterns still match any cmdline containing the literal target path — keep kill commands free of the literal path string or run pkill in its own exec call"
  - "svc.sh state helpers MUST be tested end-to-end: sw() arg-order bug wrote fails/cooldown/hf to wrong filenames — cooldown could never engage and only a live kill-test caught it; bash unit-test with HOME=/tmp/fake is cheap and found it in minutes"
  - "daemon stdout->logfile + log()-also-appends-to-same-file = every line duplicated; pick ONE writer (start-all owns the redirect, log() stdout-only)"
  - "non-interactive bash defers SIGTERM while blocked in `sleep` — daemon death can lag ~TICK seconds; don't misread a still-listed pid as a failed kill"
  - "chaba-phone deploys are governed: all phone contact goes through ansible/playbooks/phone-node.yml verbs on idc03 (keys never leave idc03) — new phone ops belong there as gated verbs, not ad-hoc scp"
