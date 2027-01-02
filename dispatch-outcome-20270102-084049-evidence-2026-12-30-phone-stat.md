# Dispatch outcome — evidence 2026-12-30 phone sshd flap (card phone-termux-sshd-flap-recurrence)

## What was done

Evidence/triage run. Live-verified the phone's state from idc02 + idc03
(board-api /phone-status, tailscale status/ping, direct curl probes,
idc03 phone-watchdog.log) and wrote the findings to
`docs/ssot/jobs/infrastructure/2026-01-02-phone-termux-sshd-flap-evidence.yml`
(committed on the dispatch branch, 8fd981da99e).

## Key finding

The phone is **fully dark**, not flapping: at 2027-01-01 21:36:33 +07
tailnet (Tailscale app), wireless adb, the Chaba app heartbeat FGS, and
Termux sshd all died within ~10s and have been silent ~11h. Last app
report before silence: vc137, battery 86% discharging, uptime ~8.3h.
Earlier same-evening sshd flaps (20:00, 21:02, 21:15) recovered cleanly
via watchdog start-all — the known flap pattern persists but tonight's
event is a whole-device power/freeze event (CachedFreezer cgroup freezes
are per-UID and cannot explain Tailscale+adb+app dying together).

No remote recovery path exists: watchdog pokes need adb (ep=none for
11h), typeall inject needs adb, tailnet-direct debug :8001 needs
tailscale, /mcp needs Termux. Recovery requires physical access.

## Actions taken

- Card comms: evidence summary posted.
- Board request raised on the card: was the phone powered off / dead,
  or should it have stayed on? (options + suggested answer included).
- Trail doc committed: `docs/ssot/jobs/infrastructure/2026-01-02-phone-termux-sshd-flap-evidence.yml`.

## Gaps noted (follow-up candidates, not implemented)

- phone-watchdog only posts outage alerts when tailnet_up=yes; an
  11h full-dark outage produced no board alert — only stale-heartbeat
  visibility in /phone-status. Candidate: alert on app_heartbeat_age_s.
- MCP phone_* tools are served by phoneapp.py inside Termux — they die
  with Termux by construction; true blast-radius isolation needs the
  server off-device or in the app FGS (debug-plane-v2 shipped vc127
  tailnet-direct :8001, closed by Tony 2026-12-30, but phone is dark).

## Verify

Spec verify ("ssh sustained >1h, phoneapp 200, MCP tools/call ok") is
**not evaluable** — every phone surface unreachable. Re-run after the
phone is physically revived; first check whether 21:36 was a power-off
vs freeze (`dumpsys power`, `logcat -b crash` if it was only asleep).

spec_coverage:
  - item: "Evidence 2026-12-30: characterize the ssh=fail / stale heartbeat state"
    status: done
    note: "Live /phone-status + watchdog log + tailscale/probe evidence captured; finding: whole-device dark event at 2027-01-01 21:36 +07, not an sshd flap — trail doc committed"
  - item: "(a) root-cause sshd death — logcat/Termux wake-lock, sshd -d logging"
    status: not-done
    note: "Impossible while device is dark; earlier same-evening flaps self-recovered via start-all. Deferred until phone returns — board request raised for physical check"
  - item: "(b) reduce blast radius — chaba-phone-debug-plane-v2 tailnet-direct debug server"
    status: partial
    note: "debug-plane-v2 already shipped (vc127+, card closed 2026-12-30) but MCP /mcp is served by phoneapp.py in Termux so it still dies with Termux; residual gap documented in trail doc"
  - item: "Verify: ssh sustained >1h, phoneapp 200, MCP tools/call ok"
    status: not-done
    note: "All phone surfaces unreachable ~11h; blocked on physical power-on/unlock — board request raised"

lessons:
  - "chaba-phone full-dark signature: tailnet offline + adb ep=none + app heartbeat stale within seconds = whole-device event (power-off/freeze), NOT the sshd-flap pattern — CachedFreezer is per-UID and cannot kill Tailscale+adbd+app FGS together."
  - "phone-watchdog outage alerts require tailnet_up=yes; a full-dark outage (tailnet down) posts NO board alert — only stale app_heartbeat_age_s in /phone-status reveals it."
  - "Watchdog FG escalation + typeall inject are adb-dependent; with ep=none for hours they are no-ops — check 'adb endpoint ... dead' + poke-gap growth in the log to distinguish flap vs dark."
  - "MCP /mcp on phoneapp.py is structurally Termux-bound — surviving Termux death needs the server in the app FGS or off-device; tailnet-direct :8001 (vc127+) only helps direct clients, not the phoneapp-proxied tools."
