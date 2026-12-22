# Dispatch outcome — fleet-reboot-window-os-update-20261222

Session: 25691222-092241 (attempt-1, tony-dell) — **stale duplicate** of the
execution session. Tony approved the rolling reboot in chat at 09:23 and a
sibling dispatch (20261222-093852, attempt-2) executed it via
`ansible/playbooks/host-reboot.yml`. This session stood down on execution
(posted a stand-down comm at 09:23) and instead performed independent
read-only verification of the rollout, then re-verified fleet state on resume
at ~17:20 +07.

## What was found / verified

All 5 pending hosts rebooted 2026-12-22 morning in the approved safe order
(con01 → idc02 → tony-dell → tony-omen → idc03):

| host | boot time (+07) | reboot-required | notes |
|---|---|---|---|
| con01 | 09:25:40 | cleared | 0 failed units, tailscaled+ssh active |
| idc02 | 09:29:57 | cleared | 0 failed units; :6379/:8795 listening |
| tony-omen | 09:39:20 | cleared | — |
| idc03 | 09:40:32 | **re-flagged (stale)** | running newest kernel 6.8.0-155; flag lists 155+linux-base but no newer kernel installed — cosmetic |
| tony-dell | 09:48:56, second boot 11:40:10 | cleared | ~16min first boot (slow, consistent with degrading-sdb alert); recovered ~10:07, rebooted again 11:40 — clean now |

idc03 writer stack verified healthy at 17:20 (all **user** units under
`user@1000.service`, not system units — `systemctl is-active board-api.service`
at system scope returns inactive and is misleading):

- `chaba-board-api.service`, `mddb.service`, `mddb-cms.service`,
  `mddb-ops.service`, `mddb-panel.service`, `caddy-edge.service`, all
  `ada-*.service` — running; :10000/:11027 listening on tailscale IP.
- `kanban-commit.timer` firing on schedule (last 17:15, next 17:30);
  `kanban-dispatch.timer` ~2min cadence; `board-api-watchdog.timer` active.
- board-api responsive throughout (all card comms calls succeeded).

Card comms record the executing session's own postboot verification
(host-postboot.yml per host, tony-dell recovery note at 10:13). Card was
merge-sweep verified and closed `done` by tony at 10:13.

## spec_coverage

    spec_coverage:
      - item: "Decision needed from Tony: when to reboot the 5 pending hosts"
        status: done
        note: "Tony decided in chat 09:22-09:23 (roll NOW, spec order); sibling dispatch 20261222-093852 executed. This dispatch did not re-raise a request — decision already made."
      - item: "SAFE ORDER: con01+idc02 first, tony-dell/omen, idc03 LAST with comms note"
        status: done
        note: "Boot times confirm order: con01 09:25, idc02 09:29, omen 09:39, idc03 09:40, dell 09:48 (dell/omen order swapped vs suggestion — both non-writer, immaterial)."
      - item: "Each reboot: verify /var/run/reboot-required clears + critical units active before next host"
        status: done
        note: "Independently verified at 17:20: all cleared; idc03 flag re-appeared but is stale (running newest kernel 6.8.0-155, no newer installed)."
      - item: "idc03: kanban-commit.timer + board-api.service must come back — verify post-reboot"
        status: done
        note: "Verified: chaba-board-api.service + mddb stack running as user units; kanban-commit.timer firing normally; writer loop uninterrupted."

## Result

No commits required — this was a verification/duplicate session. The reboot
window already happened; fleet is healthy. The only follow-up observation:
idc03's `/var/run/reboot-required` is stale (harmless; clears on next real
kernel update or can be removed manually if it trips monitors).

## How to verify

- `ssh <host> 'uptime -s; ls /var/run/reboot-required'` per host — boot times
  above, flags clear except stale idc03.
- `ssh idc03 'systemctl --user list-units | grep -E "board-api|mddb"; systemctl --user list-timers | grep kanban-commit'`
- Card comms on `fleet-reboot-window-os-update-20261222` — executing session's
  per-host postboot results + this session's verification notes.

lessons:
- [fleet-reboot-window] On idc03, board-api/mddb/ada services are **user** units (`systemctl --user`, user tony uid 1000) — system-scope `is-active` returns inactive and looks like an outage. Always check `--user` before declaring prod services down.
- [fleet-reboot-window] `/var/run/reboot-required` can re-flag stale after reboot when the running kernel IS the newest installed — check `uname -r` vs `dpkg -l linux-image-*` before treating it as pending work.
- [fleet-reboot-window] Dispatch duplicate-of-chat-approval: when card comms show Tony approved in chat and a sibling session claimed execution, stand down and verify — do not double-reboot.
