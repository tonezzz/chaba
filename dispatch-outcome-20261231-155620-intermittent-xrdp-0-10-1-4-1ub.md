# Dispatch outcome — xrdp-sigsegv-reconnect-tony-dell (OPS-2968, apply + verification)

Executed Tony's approved workaround on `tony-dell` from controller `con01`
via the governed Ansible playbook `ansible/playbooks/xrdp-disable-dynamic-resizing.yml`,
verified idempotency and live service state, and recorded the trail in
`docs/ssot/jobs/infrastructure/2026-12-31-xrdp-dynamic-resizing-apply.yml`.

## What changed on tony-dell

- **Pre-apply state (read-only SSH):** `[Xorg]` in `/etc/xrdp/xrdp.ini`
  still lacked `enable_dynamic_resizing=false`; `/var/log/xrdp.log` was 0 bytes
  since the 2026-12-26 rotation (zero RDP attempts since 2026-12-22 07:08);
  `/tmp/.X11-unix` held `X0/X20/X99` only (no xrdp X sessions).
- **Preflight (`--check --diff`):**
  `scripts/ansible-run.sh playbooks/xrdp-disable-dynamic-resizing.yml --check --diff --limit tony-dell -e xrdp_resize_apply=true -e card_id=xrdp-sigsegv-reconnect-tony-dell`
  -> `rc=0`, `ok=7 changed=2 unreachable=0 failed=0` (exact 1-line insert
  `+enable_dynamic_resizing=false` under `[Xorg]`).
- **Applied:**
  `scripts/ansible-run.sh playbooks/xrdp-disable-dynamic-resizing.yml --limit tony-dell -e xrdp_resize_apply=true -e card_id=xrdp-sigsegv-reconnect-tony-dell`
  -> `rc=0`, `ok=9 changed=2 unreachable=0 failed=0` (28s).
  Backup written to `/etc/xrdp/xrdp.ini.2467841.2026-12-31@15:59:36~`.
  Run ledger recorded in `~/.local/state/chaba/ansible-runs.jsonl` and posted
  to card comms (`board_notified=true`).

## Verification

- **Idempotency (`--check --diff` post-apply):** `rc=0`, `ok=6 changed=0
  unreachable=0 failed=0` (`ini_changed=False`).
- **Live host checks on `tony-dell`:**
  - `sed -n '/^\[Xorg\]/,/^\[/p' /etc/xrdp/xrdp.ini` shows
    `enable_dynamic_resizing=false` directly under `[Xorg]`.
  - `xrdp.service` active/running (`MainPID=2468022`, restarted
    `2026-12-31 15:59:42 +07`), `ss -ltn | grep 3389` listening on `*:3389`,
    `journalctl -u xrdp.service` clean startup.
  - `xrdp-sesman.service` also restarted cleanly at `15:59:42 +07`
    (`MainPID=2468021`) due to systemd `Requires=xrdp-sesman.service` in
    `/usr/lib/systemd/system/xrdp.service`; zero xrdp X sessions existed to
    orphan, and `/etc/xrdp/reconnectwm.sh` remains the stock 3-line stub.

## Remaining / Rollback

- **Phone retry (spec item 1):** Requires Tony on `chaba-phone` (aFreeRDP) —
  board request raised on `xrdp-sigsegv-reconnect-tony-dell` to confirm clean
  login and subsequent reconnect without SIGSEGV now that the workaround is live.
- **Rollback:** Restore `/etc/xrdp/xrdp.ini.2467841.2026-12-31@15:59:36~`
  (or delete `enable_dynamic_resizing=false` under `[Xorg]`) and restart
  `xrdp.service`.

spec_coverage:
  - item: "(1) have Tony retry RDP from phone"
    status: not-done
    note: "requires Tony on physical phone (chaba-phone aFreeRDP); board request raised on card to verify login + reconnect now that enable_dynamic_resizing=false is live"
  - item: "(2) if reproducible, restart xrdp+xrdp-sesman in approved window (verify reconnectwm.sh)"
    status: done
    note: "xrdp.service restarted 2026-12-31 15:59:42 +07 via approved playbook apply (sesman also restarted cleanly via Requires=); 0 xrdp sessions to orphan; reconnectwm.sh verified stock stub; *:3389 active"
  - item: "(3) if persistent, evaluate xrdp upgrade past 0.10.1 or disable egfx/gfx channel"
    status: done
    note: "evaluated in 2026-12-29-xrdp-sigsegv-reconnect-eval.yml; Tony-approved enable_dynamic_resizing=false workaround applied to tony-dell via ansible-run.sh (rc=0, idempotent changed=0)"

lessons:
  - "con01 antigravity runner holds ~/.config/secrets/ansible-vault-password and ansible-playbook, so governed scripts/ansible-run.sh applies against tony-dell succeed cleanly from con01 once Tony answers the card's apply request."
  - "xrdp.service's unit file declares Requires=xrdp-sesman.service, so restarting xrdp.service via systemd also restarts xrdp-sesman.service at the same timestamp — verify zero active xrdp X sessions before restarting even when targeting xrdp.service only."
