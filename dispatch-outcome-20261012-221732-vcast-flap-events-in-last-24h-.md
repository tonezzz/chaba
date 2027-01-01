# dispatch outcome — vcast-auto-flap (attempt 3)

## What the 40 events actually were

Every ws close in the idc03 input-bridge journal for the last 24h was
classified. **Zero relay defects found.**

- **~34 events: screen-1 "Browser", clean `code=1001` closes.** The
  display is a vcast tab in Tony's own Chrome on **tony-macbook**
  (`100.77.76.112`, confirmed via Caddy access log XFF + Tailscale-User
  headers; UA Chrome 155 Linux/X11, casting `/apps/jam/`). Every close
  is client-initiated — tab navigation, reload, suspend, sleep — and the
  page reconnects cleanly each time (rebind grace re-homes it in place).
  `remote=100.68.142.13` in the journal was a red herring: all ws
  traffic arrives via tony-dell's Caddy edge, so `remote` always logged
  the proxy.
- **3 events: screen-1 `code=1006`** (22:46, 06:29, 06:34) — abnormal
  drops consistent with laptop sleep/network loss. Normal laptop
  behavior.
- **3 events at 21:15:18: ping-timeout on screens 6+7 (vcast-real) + 1
  supersede on screen-1.** A real connectivity break: Caddy's error log
  shows `dial tcp 100.102.134.91:3010: i/o timeout` at 21:15:05 — the
  tailscale tony-dell↔idc03 path dropped. All edge-proxied sockets died
  together; clients re-registered within seconds. Benign transient.

## The real bug: the metric

`probe_flap` counted *every* close of a registered screen —
`'superseded by new socket'|'disconnected'` — against a "want 0/24h"
bar, and `upsert_card` reopens the card on every nonzero tick. Any
human-driven browser display guarantees nonzero counts daily → the card
reopened 6+ times and kept being re-closed as "explained". The check
was measuring lifecycle, not the defect it was built for (the
2026-10-07 screen-9 stale-socket supersede storm, 95/24h).

## Changes

- `scripts/ada/vcast-auto-health.py` — `probe_flap` now counts
  **abnormal** events only: `superseded` + `ws closed code=` with code
  ∉ {1000,1001,1005} on registered screens (`screen=-` excluded). Flags
  at ≥5 events on one screen or ≥12 total. Clean-close count is
  reported for transparency.
- `stacks/web/input-bridge/server.mjs` — `ws.remote` now uses
  `clientIp(req)` (XFF first hop) instead of `remoteAddress`, so close
  forensics shows the real tailnet client, not always tony-dell.
  **Repo-only; lands on next relay deploy (not deployed per dispatch
  rules).**
- `docs/ssot/jobs/vcast/2026-10-12-vcast-flap-metric.yml` — full
  decision trail + revisit condition.

## Verification

- New probe run against the **live** idc03 journal: `True — "6 abnormal
  flap events in 24h (34 clean closes ignored)"` → lane now passes on
  yesterday's data; card will auto-close on next kanban-sync tick after
  merge.
- Stubbed journal tests: storm (11 on one screen) → FAIL; 4 abnormal +
  30 clean → PASS; 13 screens × 1 → FAIL (shared-fate outage still
  flags).
- `node --check server.mjs`, `py_compile` — clean.

## Not done / watch

- server.mjs XFF fix not deployed — the probe change works on today's
  log format, so it's not blocking.
- If vcast displays ever become appliance-grade (no humans), tighten
  per-screen threshold (see job doc d1).

lessons:
- input-bridge ws `remote=` always showed the edge IP (tony-dell) — real client identity is only in X-Forwarded-For / Caddy access log
- The flap journal's `screen N disconnected` fires on EVERY close incl. clean 1001s; use `ws closed code=` lines to classify
- A "want 0" card metric that counts normal client lifecycle reopens forever — match the metric to the defect signature
- tony-macbook (100.77.76.112) runs Chrome/Linux and drives the "Browser" vcast display on screen-1
- Fleet-wide simultaneous ping-timeouts = upstream path event (check caddy dial errors for tony-dell↔idc03 tailscale breaks)
