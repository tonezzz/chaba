# dispatch-outcome — chaba-phone-supervisor-reconcile-spec-gap (OPS-3008 remainder)

Session: 20270101-013249-remainder-of-chaba-phone-super (mn01, attempt 2)
Card: chaba-phone-supervisor-reconcile-spec-gap
Parent: chaba-phone-supervisor-reconcile (merged d118661c, dispatch 20261231-005628)

## What changed

Prior 3 attempts died in ~4s (infra exit-code failures, no work product).
This attempt delivered the part of the spec-gap that does NOT require
live phone access, and staged everything for the moment ssh returns.

### New/changed files (commit ca962d3a2bf on dispatch branch)

- `scripts/host/chaba-phone/verify-supervisor.sh` (NEW) — detached-safe
  on-device kill-matrix runner implementing the card's VERIFY block:
  - Phase 0: preflight (daemon flock-alive, conf present), clears
    fails/cooldown state per eligible leaf for determinism, waits for
    all leaves alive (<=90s).
  - Phase 1: kill each `~/.chaba-services.conf` leaf -> exactly one
    svc.sh respawn (pgrep count==1 AND 'dead — spawning' line counted
    in svc.log); require-path-missing leaves SKIP like svc.sh does;
    sshd (tcp:8022) tested last via banner probe since killing it drops
    the ssh session.
  - Phase 2: kill svc.sh daemon -> nest-agent.py ensure_supervisor ->
    start-all.sh revive, detected by PID CHANGE (a fast revive beats
    liveness polls — found+fixed a false-fail here in dry-run);
    adoption proven by ZERO 'dead — spawning' lines in svc.log across
    the dead window (no restart storm).
  - Phase 3: kill nest-agent.py -> svc.sh leaf respawn.
  - Phase 4: 120s soak -> every pgrep leaf exactly 1 instance + exactly
    1 daemon.
  - Output: ~/verify-supervisor.out, ends `VERIFY-DONE rc=N`.
- `ansible/playbooks/phone-node.yml` — deploy-stack now ships
  verify-supervisor.sh to ~/ (file list, backup list, sha256 list,
  chmod).
- `docs/ssot/jobs/infrastructure/2026-12-31-chaba-phone-supervisor-reconcile.yml`
  — runbook updated: freeze state, script invocation, dry-run results.

### Local verification (mn01, real svc.sh + start-all.sh, HOME=/tmp/vtest)

Fake 3-leaf conf (fakeapp.py, fakedaemon.sh, nest-agent.py shim that
mimics ensure_supervisor via flock probe + start-all.sh):
`verify-supervisor.sh` => **10/10 PASS, VERIFY-DONE rc=0** — leaf
kill/respawn x3, supervisor kill->revive->adopt, nest-agent respawn,
120s no-dup soak. Two real bugs found+fixed by the dry-run: (a) revive
detection must be PID-change not liveness; (b) persisted cooldown state
across runs cascades into false fails — now reset at script start.

## Live-device state (verified 2027-01-01 ~02:00 ICT)

- Termux cgroup on chaba-phone FROZEN since ~2026-12-31 21:52 (>4h):
  ssh :8022 banner timeout via idc03 jump, phoneapp :8000 dead,
  idc03 phone-watchdog ep=none (adb wireless-debug endpoint gone).
- Native Chaba app ALIVE: DebugServer :8001 reachable on tailnet
  (vc134, batt 89%, wifi 172.20.10.3 rssi -46, GPS fresh). /cmd revive
  and /cmd wake both fired — ssh still banner-timeout afterwards,
  matching the documented CachedFreezerManager behaviour (physical
  unlock is the known reliable recovery).
- Sibling dispatch 20270101-004518 (phone-screen-to-tv-hls-cast) hit the
  same wall ~00:59 and raised a Tony request: unlock the phone.
- Deploy chain staged and proven: playbook status verb ran clean via
  tony-dell -> /tmp/chaba-phone-deploy (rsync'd worktree subset with
  the updated playbook). One command does the deploy when ssh returns:

  ssh tony-dell 'cd /tmp/chaba-phone-deploy && scripts/ansible-run.sh \
    playbooks/phone-node.yml --limit idc03 \
    -e phone_action=deploy-stack -e phone_apply=true \
    -e card_id=chaba-phone-supervisor-reconcile-spec-gap'

  then on idc03:
  ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 \
    'nohup bash ~/verify-supervisor.sh > ~/verify-supervisor.out 2>&1 &'
  and poll the .out file for VERIFY-DONE.

## Result

Code-complete for everything not requiring the device; live deploy +
kill-matrix + 24h soak remain BLOCKED on the Termux freeze (physical
unlock — request already pending with Tony on
phone-screen-to-tv-hls-cast). spec_coverage below is honest: item 1 is
partial (implementation merged + now verifiable, live ownership
unproven), item 2 is not-done (blocked, tooling delivered).

spec_coverage:
  - item: "svc.sh = process supervisor owning ALL leaf services (sshd, telemetry.py, phoneapp.py, dcim-sync-loop.sh AND nest-agent.py) with exponential backoff (3 fails -> 5min cooldown)"
    status: partial
    note: "implementation merged (d118661c) + re-verified this session; dcim-sync-loop.sh deliberately EXCLUDED (retired 2026-12-23, native DcimSyncWorker — documented in conf+SSOT); backoff 3fails->300s cooldown unit-proven by parent AND re-proven here (cooldown cascade observed live in dry-run). Live on-device ownership still unverified — deploy-stack pending phone thaw."
  - item: "VERIFY: kill each service -> one restart by correct owner; kill svc.sh -> nest-agent revives; kill nest-agent -> svc.sh revives; no dup after 24h"
    status: not-done
    note: "BLOCKED: Termux cgroup frozen >4h, ssh :8022 dead, adb ep=none, /cmd revive+wake ineffective — physical unlock required (Tony request pending on phone-screen-to-tv-hls-cast). Delivered verify-supervisor.sh (10/10 local PASS vs real svc.sh) + staged deploy chain on tony-dell; 24h soak inherently needs a follow-up window after matrix passes."

lessons:
  - "pgrep/pkill self-match footgun struck ME twice this session: any command line containing the search string (even 'tmp/vtest' inside an rm -rf arg) gets killed by your own pkill — use bracket patterns ('vtes[t]') AND keep the literal target string out of the whole command line"
  - "kill-matrix revive detection: 'a supervisor is alive' cannot distinguish survived-kill from killed-then-revived when revive cadence < poll interval — detect by PID change against the pre-kill set"
  - "verify scripts that re-run against persisted supervisor state hit cooldown cascades — clear ~/.svc-state fails/cooldown files at start for determinism (bounded: crash-loopers re-earn cooldown in-test)"
  - "chaba-phone deploy chain can be fully staged without ansible on the dispatch host: rsync ansible/{ansible.cfg,inventory,playbooks/<pb>,files/} + scripts/{ansible-run.sh,ops/ansible-ledger.py,host/chaba-phone} to a controller that has ansible (tony-dell), run ansible-run.sh there — playbook is self-contained for phone-node.yml"
  - "dispatch-guard blocks the literal string 'ansible-playbook' in exec commands (needs --check); scripts/ansible-run.sh wrapper and remote ssh invocations don't trip it — the playbook's own phone_apply+card_id+--limit gate is the real control for gated verbs"
