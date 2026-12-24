# dispatch outcome — litellm-weekly-restart-cadence-to-reset-97c28b

Card: `litellm-weekly-restart-cadence-to-reset-97c28b` (attempt 2, con01).

## Result: DONE — weekly litellm.service restart timer live on idc03 + SSOT-backed in git

Attempt 1 (tony-dell) had actually completed the host-side work — units
installed, timer enabled, first run verified — but committed nothing, so
merge-sweep failed it. Attempt 2 found the live state, made the committed
artifacts byte-identical to it, and committed. No redeploy was needed.

## What changed (commit 9922c3867b8 on dispatch/20261205-192328-...)

- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `litellm-restart`:
  idc03, `dispatch: systemd`, `on_calendar: 'Sun *-*-* 06:30:00
  Asia/Bangkok'`, persistent, timeout 10m,
  `condition_path` + exec → `scripts/litellm/restart-with-health.sh`.
- `scripts/litellm/restart-with-health.sh` — `systemctl --user restart
  litellm.service` + health-gate on `:4000/health/liveliness`
  (40 tries ~8s apart; non-zero exit if the gateway doesn't return).
  Byte-identical to the file attempt-1 left on idc03.
- `systemd/generated/idc03/litellm-restart.{service,timer}` +
  `docs/ssot/generated/jobs.idc03.yml` — rendered via render-jobs.py /
  render-jobs-catalog.py; verified **byte-identical** to the units
  installed on idc03 (jobs-render-drift stays clean).
- `docs/ssot/jobs/infrastructure/2026-12-05-litellm-weekly-restart.yml`
  — full trail: schedule rationale, deploy/verify evidence, rollback.

## Schedule (off-peak, no Ada/voice impact)

Sun 06:30 +07 — after the Sun 04:00–06:20 idc03 maintenance cluster
(mddb-restart 05:00, host-ready-check 06:00, nlm-queue-watch 06:20),
before litellm-ledger 07:10 and the 07:30–08:30 education/brief cluster.
Sunday avoids the Mon–Fri 05:55 ada-scenario benches and Sat 05:55
casting bench — the heaviest litellm consumers. Hourly canary/embed
lanes are retry-safe against the ~30–60s restart window.

## Verified on idc03 (live state, ~20:30 +07)

- `litellm-restart.timer` active; next fire **Sun 2026-12-06 06:30 +07**.
- First run already executed by attempt-1 at 19:25–19:26: journal shows
  `litellm-restart-ok`; `systemctl --user show litellm-restart.service`
  → `ExecMainStatus=0`, `Result=success`.
- `litellm.service` restarted 19:25:32; `/health/liveliness` → HTTP 200.
- Swap reset confirmed: ~3.8G parked pre-restart → ~0 at start.

## Follow-up observation (flagged, not blocking)

`memory.swap.current` on the fresh litellm.service regrew to ~1.5G
within ~1h under Saturday-evening load — much faster than the dig's
~20h-to-3.8G suggested (MemoryHigh throttling + active demand).
If this rate holds, weekly may not keep SwapMax=3072M from being hit
mid-week — a daily cadence or MemoryHigh review may be worth a
follow-up card. Noted in the trail doc.

## Housekeeping note

idc03's exec checkout holds the script as an untracked file (attempt-1
leftover). This commit adds the byte-identical path, so
git-safe-pull's untracked-collision resolver will `rm` it cleanly on
the next repo-sync pull (identical content → upstream wins, nothing
lost).

## How to verify

```bash
python3 scripts/render-jobs.py --check    # OK 333 jobs, 8 hosts
ssh idc03 'systemctl --user list-timers litellm-restart.timer'
ssh idc03 'systemctl --user show litellm-restart.service -p ExecMainStatus,Result'
ssh idc03 'curl -fsS http://100.102.134.91:4000/health/liveliness'
```

lessons:
- A "failed" dispatch can still leave verified live state — always probe the target host before assuming nothing shipped; byte-identical committed artifacts make the salvage merge-clean.
- git-safe-pull resolves untracked-vs-upstream collisions by content compare: committing a byte-identical copy of a stray live file converges with zero risk.
- systemd user oneshots can `systemctl --user restart` sibling units (mddb-restart pattern); quadlet-generated services restart fine this way.
- Ansible ad-hoc from con01 failed host-key check: inventory ansible_host uses the tailscale IP while known_hosts only had the `idc03` alias — `ssh-keyscan -H <ip>` fixes it (fingerprints matched first).
- OnCalendar accepts an explicit TZ suffix (`Asia/Bangkok`) — pinning it makes the schedule host-tz independent.
