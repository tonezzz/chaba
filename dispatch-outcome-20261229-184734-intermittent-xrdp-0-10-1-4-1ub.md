# Dispatch outcome — xrdp-sigsegv-reconnect-tony-dell (OPS-2968, attempt 2)

Read-only re-verification + fix evaluation on tony-dell via SSH as user tony.
Attempt 1 (tony-omen, 17:57) died in ~6s on runner infra — not a task failure;
this run did the actual work. Job trail:
`docs/ssot/jobs/infrastructure/2026-12-29-xrdp-sigsegv-reconnect-eval.yml`.

## What changed since the 12-22 diagnosis

- **Zero RDP connection attempts since 2026-12-22 07:08** — the crash has had
  no chance to recur. Tony has not retried from the phone in ~7 days.
- **Host rebooted 2026-12-25 ~19:30; session :10 is gone.** The crash needed a
  reconnect to an *existing* session; the next phone login creates a new
  session (different code path, though the same channel negotiation runs).
- **xrdp/xrdp-sesman already restarted 4x since the crashes** (12-22 x2,
  12-24, 12-25 boot) — spec item (2) is moot; nothing to orphan.
- `reconnectwm.sh` = stock no-op stub at `/etc/xrdp/reconnectwm.sh`; sesman
  reconnect path intact. CRD session active on the host as an alternate path.

## Root-cause assessment

Signature matches upstream bug fixed in **xrdp v0.10.5** (PR #3680, issue
#3672): when the DRDYNVC DisplayControl channel is rejected by the client
(aFreeRDP does this on every connect — hence the ERROR lines on successes
too), the resize queue is never created and the child SIGSEGVs if the display
server requests a resize during reconnect. Explains intermittency. Not
backtrace-confirmed (crash file is root:whoopsie, unreadable). Ubuntu resolute
has only 0.10.1-4.1ubuntu0.1; upstream is at v0.10.8 (2026-12-25) with 3
release-series of additional CVE fixes the package lacks.

## Options (full detail in job doc)

- **A (recommended):** `enable_dynamic_resizing=false` in `[Xorg]` stanza of
  `/etc/xrdp/xrdp.ini` + `xrdp.service` restart only. Removes the DisplayControl
  channel and the whole crash class; keeps egfx. Reversible.
- B: `drdynvc=false` — also kills egfx; not preferred.
- C: build/ship xrdp ≥0.10.5 (0.10.8 current) — real fix + security backlog;
  separate upgrade job, no Ubuntu package exists.
- D: aFreeRDP client-side toggles — not reachable from fleet.

## Decision requested

Board request raised on the card: apply workaround A now vs Tony-retry-first
vs schedule upgrade vs close-as-stale. Awaiting Tony.

spec_coverage:
  - item: "(1) have Tony retry RDP from phone"
    status: not-done
    note: "requires Tony; zero attempts in 7d verified via xrdp.log+journal; raised as board request option"
  - item: "(2) if reproducible, restart xrdp+xrdp-sesman in approved window"
    status: not-done
    note: "moot — services already restarted 4x since crashes; no xrdp sessions exist to orphan; reconnectwm.sh verified stock no-op"
  - item: "(3) if persistent, evaluate xrdp upgrade past 0.10.1 or disable egfx/gfx channel"
    status: done
    note: "evaluated: crash matches #3672/#3680 fixed in 0.10.5; workaround = enable_dynamic_resizing=false (keeps egfx); upgrade path = build 0.10.8, no Ubuntu pkg"

lessons:
  - xrdp crash file /var/crash/_usr_sbin_xrdp.0.crash is root:whoopsie 640 — user tony (adm, not whoopsie) cannot read it; no NOPASSWD apport path on tony-dell.
  - tony-dell journal only reaches back to 2026-12-27 (vacuumed); xrdp.log rotation (.1.gz) is the reliable connection history — check it before trusting 'no entries'.
  - `enable_dynamic_resizing=false` is a per-session-stanza xrdp.ini knob (undocumented in 0.10.1 man page but present in binary); maintainer-endorsed fix for DisplayControl channel noise.
  - After a host reboot the reconnect-crash precondition (existing disconnected session) resets — verify session existence before treating a retry as equivalent repro.
