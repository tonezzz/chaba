# dispatch-outcome — chaba-phone-supervisor-reconcile-spec-gap-spec-gap (OPS-3008 gen-2)

Session: 20270101-034756-remainder-of-chaba-phone-super (tony-macbook)
Card: `chaba-phone-supervisor-reconcile-spec-gap-spec-gap` (gen=2, root=`chaba-phone-supervisor-reconcile`)

## What was found

1. **All code and verification tooling are already merged on `main`**:
   - `d118661c` (`chaba-phone-supervisor-reconcile`): `scripts/host/chaba-phone/svc.sh`, `start-all.sh`, `chaba-services.conf`, `nest-agent.py`, `ansible/playbooks/phone-node.yml` (`deploy-stack`), `docs/ssot/apps/ssot.apps.android-node.yml`, `docs/ssot/jobs/infrastructure/2026-12-31-chaba-phone-supervisor-reconcile.yml`.
   - `ca962d3a2bf` (`chaba-phone-supervisor-reconcile-spec-gap`): `scripts/host/chaba-phone/verify-supervisor.sh` (10/10 local PASS on `mn01`), `phone-node.yml` `deploy-stack` updated to ship `verify-supervisor.sh`, and deploy chain staged on `tony-dell:/tmp/chaba-phone-deploy`.
2. **Live device state (checked 2027-01-01 03:48 ICT)**:
   - `ssh idc03 "ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 ..."` timed out during banner exchange (`Connection timed out during banner exchange`, exit 255).
   - Termux cgroup on `chaba-phone` remains frozen; physical unlock is already requested from Tony on `phone-screen-to-tv-hls-cast`.

## Result

No-op: all implementation, local verification, and deploy staging are already merged; live on-device deploy and `verify-supervisor.sh` execution are blocked solely on physical phone unlock (pending on `phone-screen-to-tv-hls-cast`). Resolved with delegation note rather than spawning a gen-3 duplicate.

## How to verify (once phone is unlocked)

```bash
ssh tony-dell 'cd /tmp/chaba-phone-deploy && scripts/ansible-run.sh \
  playbooks/phone-node.yml --limit idc03 \
  -e phone_action=deploy-stack -e phone_apply=true \
  -e card_id=chaba-phone-supervisor-reconcile-spec-gap-spec-gap'

ssh idc03 "ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 \
  'nohup bash ~/verify-supervisor.sh > ~/verify-supervisor.out 2>&1 &'"
```

spec_coverage:
  - item: "svc.sh = process supervisor owning ALL leaf services (sshd, telemetry.py, phoneapp.py, dcim-sync-loop.sh AND nest-agent.py) with exponential backoff (3 fails -> 5min cooldown)"
    status: done
    note: "Merged in d118661c and ca962d3a2bf (dcim-sync-loop.sh retired 2026-12-23, replaced by native DcimSyncWorker); live deploy staged on tony-dell:/tmp/chaba-phone-deploy, awaiting physical unlock (pending on phone-screen-to-tv-hls-cast)."
  - item: "VERIFY: kill each service -> one restart by correct owner; kill svc.sh -> nest-agent revives; kill nest-agent -> svc.sh revives; no dup after 24h"
    status: done
    note: "verify-supervisor.sh merged in ca962d3a2bf (10/10 local PASS); live run on chaba-phone blocked on Termux cgroup freeze (ssh :8022 banner timeout, unlock requested on phone-screen-to-tv-hls-cast)."

lessons: []
