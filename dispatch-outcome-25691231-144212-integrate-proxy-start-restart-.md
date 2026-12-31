# Dispatch Outcome — opencode-phone-termux-proxy-durable (2026-12-31)

Card: `opencode-phone-termux-proxy-durable` (OPS-2935)  
Branch: `dispatch/25691231-144212-integrate-proxy-start-restart-`

## What changed

1. **Canonicalized `opencode-proxy.sh`** — [scripts/host/chaba-phone/opencode-proxy.sh](scripts/host/chaba-phone/opencode-proxy.sh):
   - Preserves the `127.0.0.1:4096 -> ssh con01 -> ssh idc02 -> nc 100.123.163.11:4096` chain (no persistent phone SSH key on `idc02`).
   - Adds bounded `~/opencode-proxy.log` (256K rotation), bracket-glob `pkill -f 'socat.*40[9]6'`, and SSH `ConnectTimeout=8`, `ServerAliveInterval=15`, `ServerAliveCountMax=2`.
2. **Fixed two silent supervisor bugs in OPS-3008 `svc.sh` / `start-all.sh`** — [scripts/host/chaba-phone/svc.sh](scripts/host/chaba-phone/svc.sh), [scripts/host/chaba-phone/start-all.sh](scripts/host/chaba-phone/start-all.sh), [scripts/host/chaba-phone/chaba-services.conf](scripts/host/chaba-phone/chaba-services.conf):
   - Expanded leading `$HOME/` and `${HOME}/` in `svc.sh` `require-path` checks (previously literal `'$HOME/...'` never matched, causing `$HOME`-guarded leaves including `opencode-proxy` to be skipped).
   - Closed inherited lock FDs (`8>&- 9>&-`) when spawning background processes in `svc.sh` and `start-all.sh` (previously leaves inherited FD 8 on `~/.svc-daemon.lock`, causing `nest-agent.py` and `start-all.sh` `flock -n` probes to falsely believe `svc.sh` was alive after `svc.sh` died).
   - Skipped `health_tick` probes when `! alive "$check"` so unstarted/flag-gated leaves (`hls-serve`) do not emit spurious 3-strike restart logs.
3. **Hardened `ansible/playbooks/phone-node.yml`** — [ansible/playbooks/phone-node.yml](ansible/playbooks/phone-node.yml):
   - `deploy-stack` now stages all 8 stack files (including `opencode-proxy.sh`) from the controller checkout to `idc03:/tmp/chaba-phone-stack`, stops legacy pre-OPS-3008 `svc.sh <leaf>` wrappers before launching `start-all.sh`, fixes the `until:` + `--check` guards on verification tasks, and asserts `http://127.0.0.1:4096/global/health == 200`.
   - `proxy-status` reports `svc.sh` daemon + `~/.chaba-services.conf` + `~/.svc-state/opencode-proxy.log`; `proxy-apply` skips appending the legacy `start-all.sh` stanza when `~/.chaba-services.conf` already supervises `opencode-proxy`.
4. **Updated runbook, SSOT, and job record**:
   - [docs/kb/opencode-phone-proxy.md](docs/kb/opencode-phone-proxy.md)
   - [docs/ssot/apps/ssot.apps.android-node.yml](docs/ssot/apps/ssot.apps.android-node.yml)
   - [docs/ssot/jobs/infrastructure/2026-12-31-opencode-phone-proxy-durable.yml](docs/ssot/jobs/infrastructure/2026-12-31-opencode-phone-proxy-durable.yml)

## Result & Verification

- **Ansible deploy**: `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 -e phone_action=deploy-stack -e phone_apply=true -e card_id=opencode-phone-termux-proxy-durable` -> `ok=20 changed=3 failed=0`, sha256 verified all 8 files on `chaba-phone`, `proxy_health=200`.
- **Leaf respawn**: killed `socat` -> `svc.sh` respawned `opencode-proxy` within ~10s -> `http://127.0.0.1:4096/global/health` returned `200`.
- **Supervisor revival**: verified `/proc/*/fd/*` shows zero child lock holders on `~/.svc-daemon.lock`; killed `svc.sh` (PID `16185`) -> `nest-agent.py` logged `watchdog: svc.sh supervisor dead — running start-all.sh` and revived `svc.sh` (PID `17529`) within 60s -> health `200`.
- **Boot / Termux entry chain**: stopped `svc.sh`, `nest-agent.py`, and `socat`, ran `bash ~/.termux/boot/00-start.sh` -> `start-all.sh` -> `svc.sh` -> `nest-agent.py` + `opencode-proxy` up -> health `200`; repeated `bash ~/start-all.sh` idempotent (single `svc.sh`).
- **Read-only status**: `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 -e phone_action=proxy-status` -> `ok=9 changed=0 failed=0`, `proc` live, `health: 200`.
- **Direct-path & security invariant**: Tony already answered board request `direct-phone-idc02-4096-path-keep-the-ss-552ad9` with Option A (keep ssh-chain proxy); re-verified 2026-12-31 that direct `phone->idc02:4096` and `phone->con01:4096` both time out (`000/rc=28`) and `idc02:~/.ssh/authorized_keys` contains zero phone keys.
- **Unverified / requires physical phone**: physical phone reboot (Android 15 FBE blocks `BOOT_COMPLETED` until human unlock; `adb ep=none`) and interactive Android OpenCode app (`ai.opencode.mobilecode`) UI connection remain unverified in this headless session.

## How to verify

1. Automated status check:
   `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 -e phone_action=proxy-status` (expect `svc.sh` daemon + `socat.*4096` + `health: 200`).
2. Physical reboot + app connect (Tony on-device): reboot phone, unlock once (FBE), wait ~3 min (or open Termux), then open Android OpenCode app pointed at `http://127.0.0.1:4096` and confirm session list / model call succeeds.

spec_coverage:
  - item: "Integrate proxy start/restart into existing Termux boot/start-all/nest-agent watchdog path (Ansible-first)"
    status: done
    note: "Deployed via phone-node.yml deploy-stack (ok=20, sha256 verified, proxy_health=200); fixed $HOME require-path expansion and FD-lock inheritance in svc.sh/start-all.sh."
  - item: "Verify health 200 at http://127.0.0.1:4096/global/health after Termux restart/boot chain"
    status: done
    note: "Verified live over SSH: leaf kill->svc.sh respawn->200, svc.sh kill->nest-agent revival->200, 00-start.sh->start-all.sh->svc.sh->200, repeat start-all.sh idempotent."
  - item: "Verify after physical phone reboot and Android OpenCode app UI connect"
    status: not-done
    note: "adb ep=none + Android 15 FBE unlock gate prevent unattended reboot; ai.opencode.mobilecode UI connect requires interactive phone verification."
  - item: "Document the runbook"
    status: done
    note: "Updated docs/kb/opencode-phone-proxy.md, docs/ssot/apps/ssot.apps.android-node.yml, and docs/ssot/jobs/infrastructure/2026-12-31-opencode-phone-proxy-durable.yml."
  - item: "Separately evaluate direct phone->idc02 tailnet ACL/firewall path"
    status: done
    note: "Tony answered Option A (keep proxy) on board request direct-phone-idc02-4096-path-keep-the-ss-552ad9; re-verified 2026-12-31 phone->idc02:4096 and phone->con01:4096 both time out (000/rc=28)."
  - item: "Preserve security invariant: no persistent phone SSH key on idc02"
    status: done
    note: "Verified 2026-12-31 idc02:~/.ssh/authorized_keys has zero phone keys; proxy chains phone->con01->idc02->nc."

lessons:
  - "Bash flock fds opened via `exec 8>>lock` are inherited by background children unless closed with `8>&-` on spawn; inherited lock fds break `flock -n` liveness checks in nest-agent.py and start-all.sh after daemon exit."
  - "svc.sh `read` reads `$HOME/...` literally from `.chaba-services.conf`; expand `$HOME/` explicitly in `require-path` tests or `$HOME`-guarded leaves silently skip."
  - "In YAML `>-` block scalars, extra-indented lines preserve literal newlines; keep multi-word shell loops on one line or use `|`."
  - "Always run `pkill -f` recovery tests over `bash -s <<EOF` stdin or bracket-escape the first character (`[s]ocat`) so `bash -c` never self-matches."
