# Dispatch outcome — chaba-phone-status-signals-spec-gap (2027-01-02, tony-dell)

## Summary

Spec-gap remainder for `chaba-phone-status-signals`: the single uncovered
item was "land on chaba-phone main + on-device /status verify". Re-verified
live state from tony-dell: the **land-on-main half is DONE** — chaba-phone
`origin/main@61ae3c5` contains all three diagnostics commits
(6be6864 enrich+/status+instrumentation, 6ae16f1 residual fixes,
ba5a9ba enriched-/status test asserts), landed 2026-01-01 19:16 by the
OPS-3754 session. The **on-device verify half remains environmentally
blocked and is declared not-done**: the update channel still serves
`0.9.137+bb472ab` (builtAt 2026-01-01T03:45Z — predates all diagnostics
work; publish is owned by the OPS-3754 tony-dell session and this
dispatch must not publish), and the phone is unreachable — app heartbeat
~15.1h stale, watchdog ssh=fail ~15.1h, tailnet_up=no, and a LAN sweep of
192.168.2.0/24 :8001 found only unrelated FastAPI "Sensor Reader"
services, so the phone is not on the home LAN either. No code changes
were possible or needed — chaba-phone is a foreign repo outside the
dispatch whitelist.

## What I verified this session (2027-01-02 ~12:38–12:55 +07)

- `git ls-remote https://github.com/tonezzz/chaba-phone.git main` →
  `61ae3c5d1779`; local `~/CascadeProjects/chaba-phone` `origin/main`
  log shows `61ae3c5 → ba5a9ba → 6ae16f1 → 6be6864 → … → bb472ab` —
  all spec commits are ancestors of main. `61ae3c5` itself is new since
  the last audit (adb side-install channel floor, card
  chaba-phone-parallel-session-collisions, landed ~12:30 today).
- `GET https://idc03.taila0626a.ts.net:8447/chaba-phone/version.json` →
  `0.9.137+bb472ab`, gitSha `bb472ab5`, builtAt `2027-01-01T03:45:19Z` —
  still the pre-diagnostics build.
- `GET https://idc03.taila0626a.ts.net:10000/phone-status` → watchdog
  ssh=fail, tailnet_up=no, app_heartbeat_age_s≈54267; app
  version=0.9.137+bb472ab, ws_state=down, stale=true.
- Direct probes: `curl http://100.92.65.6:8001/status` (tailnet) times
  out; `curl http://192.168.2.78:8001/status` (last documented LAN IP)
  no route to host; full 192.168.2.0/24 :8001 sweep → only
  192.168.2.84/.86 answer, both FastAPI "Sensor Reader" (unrelated).
- `scripts/remote-smoke.py` (post-publish smoke) fetches `/status` but
  records only version/version_code/ok/persona/ws_state — it does NOT
  capture the enriched fields, so even the standard smoke cannot prove
  this spec on-device. Filed AUD-4050 to extend it (backlog, manual —
  chaba-phone is not dispatch-whitelisted).

## Deliverables

- `docs/ssot/jobs/infrastructure/2027-01-02-chaba-phone-status-signals-landed-verify-pending.yml`
  — appended `reverify_2027-01-02-1238` block with this session's fresh
  evidence and the remote-smoke gap note (the file remains the durable
  verify-pending trail for the next session).
- Card `chaba-phone-remote-smoke-py-status-shoul-10200f` (AUD-4050)
  filed — extend remote-smoke.py /status capture to record enriched
  debug-plane field presence; unarmed/manual since chaba-phone is not
  in the dispatch whitelist.
- Card comms posted on chaba-phone-status-signals-spec-gap.
- No chaba-phone commits (nothing to land — already on main); this
  worktree carries only docs.

## Unblock conditions for the remaining item

1. OPS-3754 session (or operator) publishes a post-ba5a9ba build —
   version.json gitSha must pass `ba5a9ba`.
2. Phone returns to tailnet (and/or home LAN) — /phone-status shows
   fresh app heartbeat, ssh != fail.
3. Then: `curl http://100.92.65.6:8001/status` (or phone LAN IP) must
   return the enriched JSON — expect ok/version/persona/ws_state/
   service_running/voice_active/batt_*/wifi_*/uptime/last_gps/agents{}
   /control/heartbeat/screen_capture/mic_gated/earpiece/dcim/log_tail.
   `scripts/remote-smoke.py --host <phone> --expect-vc <new>` covers
   reachability; AUD-4050 adds enriched-field capture.

## How to verify

- Landed: `git -C ~/CascadeProjects/chaba-phone log --oneline origin/main`
  — 6be6864/6ae16f1/ba5a9ba present (or `git ls-remote origin main`).
- Channel: `curl -s https://idc03.taila0626a.ts.net:8447/chaba-phone/version.json`
  — wait for gitSha ≥ ba5a9ba.
- Phone: `curl -s https://idc03.taila0626a.ts.net:10000/phone-status`
  — wait for app.age_s fresh + watchdog tailnet_up=yes.
- Then the live `/status` curl above.

spec_coverage:
  - item: "land on chaba-phone main"
    status: done
    note: "origin/main@61ae3c5 contains 6be6864+6ae16f1+ba5a9ba (ls-remote + checkout log, re-verified 2026-01-02 12:4x +07)"
  - item: "on-device /status verify (GET /status returns enriched JSON on the phone)"
    status: not-done
    note: "environmental: channel still serves pre-work 0.9.137+bb472ab (publish=OPS-3754-owned, dispatch must not publish); phone tailnet-down ~15h, ssh fail, absent from LAN :8001 sweep — job note 2027-01-02-chaba-phone-status-signals-landed-verify-pending.yml tracks unblock conditions"

lessons:
  - spec-gap re-dispatches for phone-dependent verifies should probe BOTH reachability paths before declaring blocked: tailnet (100.92.65.6:8001) AND home LAN (192.168.2.0/24 :8001 sweep) — the phone's LAN IP floats via DHCP so sweep, don't trust the documented 192.168.2.78
  - :8001 on the LAN can false-positive on unrelated FastAPI services — identify by response shape (chaba-phone DebugServer returns its own JSON, not {\"detail\":\"Not Found\"}+openapi.json)
  - chaba-phone scripts/remote-smoke.py is the canonical post-publish smoke but only records 5 /status fields — enriched-contract verification needs either a manual payload check or the AUD-4050 extension
  - chaba-phone origin/main keeps moving between audits (61ae3c5 landed ~8min before this session) — always ls-remote fresh, never trust a same-day audit
