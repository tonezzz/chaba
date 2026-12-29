# dispatch-outcome — opencode-phone-termux-proxy-durable (OPS-2935)

Attempt 2/2, host con01, branch `dispatch/20261230-033148-integrate-proxy-start-restart-`,
commit `1308c2f998e`. Attempt 1 (tony-omen) died exit=1 in ~5s — infra, not task;
this run did the full implementation.

## What changed

Durable start/restart for the phone's opencode-proxy
(`~/opencode-proxy.sh`: socat 127.0.0.1:4096 -> ssh con01 -> ssh idc02 ->
nc 100.123.163.11:4096 -> opencode-serve), wired into the existing
boot/start-all/nest-agent watchdog path:

- `scripts/host/chaba-phone/nest-agent.py` — new `ensure_opencode_proxy()`
  in the 60s loop: curls `http://127.0.0.1:4096/global/health` (-m 8),
  resets on 200, warns once if `~/opencode-proxy.sh` absent, restarts
  (pkill script + socat, nohup restart) after 3 consecutive non-200s.
  `opencode_proxy_http` added to the heartbeat status blob. Bracket-glob
  pkill patterns (`opencode-prox[y].sh`, `socat.*40[9]6`) so the `sh -c`
  wrapper's own cmdline can't self-match — unescaped `pkill -f
  'opencode-proxy.sh'` would kill the wrapper mid-command.
- `ansible/playbooks/phone-node.yml` — new verbs `proxy-status`
  (read-only probes) and `proxy-apply` (gated `phone_apply=true` +
  `card_id`): timestamped on-device backups, idempotent start-all.sh
  stanza append (grep-guarded, base64 snippet), canonical nest-agent.py
  deploy from idc03 checkout + sha256 verify + anchored pkill respawn
  wait, guarded proxy start, remote ~60s health poll + assert
  (waivable via `phone_proxy_health_required=false`, skipped under
  --check).
- `ansible/files/chaba-phone/start-all-opencode-proxy.snippet` — the
  stanza appended once to phone `~/start-all.sh`: pgrep + bash
  `/dev/tcp` port probe, `nohup bash ~/opencode-proxy.sh` only when
  :4096 is unserved. Shell-agnostic fallback ordering.
- `docs/kb/opencode-phone-proxy.md` — runbook: topology, why the ssh
  chain exists (ACL), durability layers, ops commands, post-reboot
  verification, direct-path evaluation, rollback.
- `docs/ssot/apps/ssot.apps.android-node.yml` — opencode-proxy.sh service
  entry; nest-agent role updated.
- `docs/ssot/jobs/infrastructure/2026-12-30-opencode-phone-proxy-durable.yml`
  — full job record.

## Result / verification

- `python3 -m py_compile nest-agent.py` OK; playbook YAML parses;
  `scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03
  -e phone_action=proxy-apply -e phone_apply=true -e card_id=...
  --check` → clean (ok=4, failed=0; command tasks skip under --check as
  designed). `lookup('file',...)|b64encode` stanza encoding verified via
  ad-hoc debug.
- **Live apply + verify NOT done**: chaba-phone was fully unreachable all
  session — ssh :8022 banner-stall via idc03, adb endpoint offline/mDNS
  empty, native app heartbeat stale (>8min and growing), watchdog
  `--once` found no adb endpoint (phone locked+frozen; guard-mode pokes
  not reviving). Board requests raised: (1) direct-path decision
  (options A keep-proxy / B widen ACL / C con01-listener, suggested A);
  (2) phone-awake window for live verify.
- Security invariant preserved: no phone key on idc02 created; proxy
  uses existing phone->con01 + con01->idc02 credentials only.

## How to verify (once phone is awake)

```
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=proxy-apply -e phone_apply=true \
  -e card_id=opencode-phone-termux-proxy-durable
# then: proxy-status shows proc match + health 200; open Android
# OpenCode app -> http://127.0.0.1:4096 -> session works.
```

Or manually on phone: `bash ~/opencode-proxy.sh`,
`curl http://127.0.0.1:4096/global/health` → 200.

spec_coverage:
  - item: "Integrate proxy start/restart into Termux boot/start-all/nest-agent watchdog path, Ansible-first"
    status: partial
    note: "mechanism complete+committed (start-all stanza, nest-agent 60s health watch, gated proxy-apply playbook); device application pending — phone unreachable all session"
  - item: "Verify after reboot/Termux restart: health 200 at 127.0.0.1:4096/global/health + Android OpenCode app connect"
    status: not-done
    note: "blocked — phone fully frozen (ssh banner-stall, adb gone, app hb stale); verification path built into proxy-apply assert + runbook; board request raised for awake window"
  - item: "Document the runbook"
    status: done
    note: "docs/kb/opencode-phone-proxy.md — topology, durability layers, ops, verify, rollback"
  - item: "Evaluate direct phone->idc02 tailnet ACL/firewall path vs proxy"
    status: done
    note: "evaluated: ACL allows :4096 only from idc02 itself — direct path impossible today; options+recommendation (keep proxy) in runbook/job doc; Tony decision requested on card"
  - item: "Preserve invariant: no persistent phone SSH key on idc02 without Tony approval"
    status: done
    note: "no idc02 credential created or referenced; proxy chain uses existing phone->con01 + con01->idc02 keys only"

lessons:
  - "pkill -f patterns that appear literally in the calling sh -c cmdline self-match and kill the wrapper mid-command — use bracket-globs (prox[y].sh, 40[9]6) or anchor ^python3."
  - "ssh host 'remote cmd' strips the outer quotes: remote metachars (|, &, ;) need the remote command wrapped so they survive to the remote shell — single-quote the whole remote command on the controller side, or double-quote with inner single quotes for remote quoting."
  - "Ansible templating does not see shell variables — {{ var }} inside a remote single-quoted string must be a real ansible var/lookup, not a var assigned earlier in the same shell line."
  - "chaba-phone deep-freeze signature: ssh TCP accepts but banner-stalls AND adb endpoint disappears AND app heartbeat goes stale — phone-watchdog --once reports 'no adb endpoint'; only unlock/wake recovers."
  - "assert tasks run in --check mode while command/shell tasks skip — gate verify-asserts on 'not ansible_check_mode' or --check runs false-fail."
