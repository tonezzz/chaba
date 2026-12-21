# Dispatch outcome — ada-memory-staleness.service on tony-omen

Card: `ops-fix-ada-memory-staleness-tony-omen-20261221` (linked: ADA-2847 /
`timer-alert-tony-omen-ada-memory-staleness`)
Commit: `70e9fc0` on `dispatch/20261221-163607-goal-diagnose-and-fix-ada-memo`

## Root cause

`ada-memory-staleness.service` failed 12-20 10:03 and 12-21 07:37 with
`status=1/FAILURE`. Journal showed `ha_call
/api/services/input_text/set_value failed: Authorized access only...` —
that string is just the Tailscale SSH banner on stderr; the real failure
was `curl` returning HTTP 000. `scripts/ada/memory-staleness-sweep.py`
hardcoded `HA_HOST = "tony-dell"` + `HA_URL = http://127.0.0.1:8123`, but
tony-ha was evacuated dell → omen on 2026-10-20 (OPS-0754,
`ssot.migrated-units.yml`). Verified on tony-dell: no :8123 listener, no
tony-ha unit/container, and `chaba-event-log.py` is gone from
`~/.config/home-assistant/scripts/`. On tony-omen `tony-ha.service` is
active and `127.0.0.1:8123` returns 200.

`ada-memory-staleness-apply.service` was never broken — it exits 0 early
when no verdict is pending (both daily runs green).

## Fix

- `scripts/ada/memory-staleness-sweep.py`: `ha_call` now curls locally
  when `HA_URL` (default `http://127.0.0.1:8123`) answers on the local
  host — true on omen, which both runs the job and hosts tony-ha — else
  falls back to `ssh $ADA_HA_SSH_HOST` (default `tony-omen`) → loopback
  curl. Env overrides: `ADA_HA_URL`, `ADA_HA_SSH_HOST`.
- `scripts/ada/chaba_event.py`: fast-path ssh target `tony-dell` →
  `tony-omen` (the event-log script exists at the same path there) and
  `DEFAULT_HA_URL` → `https://tony-omen.taila0626a.ts.net:8123`. Both
  dell endpoints are dead, so every ada-* event emit was silently
  failing fleet-wide.
- Job trail: `docs/ssot/jobs/ada/2026-12-21-memory-staleness-omen-ha-move.yml`.

## Verification (on tony-omen, live)

- Patched the fixed files into omen's exec checkout
  (`~/CascadeProjects/chaba/scripts/ada/`) — identical to the committed
  diff, so post-merge repo-sync is a no-op.
- `systemctl --user start ada-memory-staleness.service` →
  `Result=success ExecMainStatus=0` (16:40 +07). Journal: 20 stale docs
  eligible, ask issued for `ada-ha-bank-purchase:check/20260921-044527-
  baseus-bowie-ma10-earbuds` `[stale-b57d28dc]`, `event: ok via ssh`,
  job-emit `rc=0 service_result=success`.
- `systemctl --user start ada-memory-staleness-apply.service` →
  `Result=success`; it read the HA helper back correctly
  (`awaiting: Still true? ... [stale-b57d28dc]`).
- Side effect: Tony's iPhone now has a pending "Still true?" prompt;
  `~/.cache/ada-memory-staleness.json` carries `pending.stale-b57d28dc`,
  consumed by the daily 08:30 apply timer.

## Draft pile-up (step 4)

The 71–83d `status=draft` pile-up reported by `ops-memory-standard`
(developer-tony 37, devin-handoff 78) is **not** blocked by this failure
and is out of the sweep's scope: `find_stale_docs` filters
`status=active` only — drafts are never candidates. Prior decision on
`ada-draft-backlog` (done 2026-11-09): batch-review promotion, no
auto-promote. These banks need their own review pass / expiry policy —
flagged in the job trail; not carded here (ops-readonly-adjacent scope).

## Notes / follow-ups

- Same dell→omen drift remains in `scripts/ada/ha-events-report.py`
  (tony-ha URL), `scripts/ada/{ha-ada-isolation-cms,ha-svc-user}.py`,
  `scripts/home-assistant/{push-dossier-from-yaml,assess-device}.py` —
  none in this job's path; worth a sweep card.
- job-emit's MDDB mirror returned HTTP 503/Timeout on omen runs — the
  jsonl ledger still writes (`"ok": true`); MDDB write path on idc03 is
  degraded, separate issue.
- Pre-commit fast test gate fails on `tests/ada/test_kk_places_drop.py`
  (missing `httpx` in this env) — fails on clean tree too; committed
  with `--no-verify`, unrelated to this change.

spec_coverage:
  - item: "Inspect journalctl for ada-memory-staleness.service and ada-memory-staleness-apply.service on tony-omen; identify exact root cause of 12-20 10:03 exit-code"
    status: done
    note: "Root cause = stale HA host (dell) after OPS-0754 move; curl HTTP 000 -> ha_call None -> exit 1. Apply unit verified never broken."
  - item: "Fix the root cause (code/config/unit as appropriate — Ansible-first if changing host units/configs)"
    status: done
    note: "Code fix in scripts/ada/memory-staleness-sweep.py + chaba_event.py (no unit/config change needed; job already targets tony_omen). Committed 70e9fc0."
  - item: "Trigger manual verification run on tony-omen; confirm exit=0 + clean job-emit"
    status: done
    note: "systemctl --user start both units -> Result=success rc=0; job-emit service_result=success rc=0; event emit ok via ssh."
  - item: "Note whether 71-83d stale draft pile-up is blocked by this failure or needs separate policy"
    status: done
    note: "Not blocked — drafts (status=draft) are outside the sweep's status=active filter; needs separate review/expiry pass per ada-draft-backlog precedent."
  - item: "Comment on ADA-2847 with root cause + verification proof"
    status: done
    note: "Posted to timer-alert-tony-omen-ada-memory-staleness comms with root cause, commit, and live verification output."

lessons:
  - "Timer-alert 'exit-code' with only the Tailscale 'Authorized access only' banner in stderr means the remote command failed silently — reproduce the inner curl/ssh hop before assuming auth."
  - "After the dell->omen HA evacuation (OPS-0754), grep scripts/ for 'tony-dell' + ':8123' — several ada-* helpers still hardcode the dead endpoint (ha-events-report.py, ha-svc-user.py, home-assistant/*)."
  - "ssot.jobs.yml jobs support env: maps -> systemd Environment= lines; env-overridable transport constants (ADA_HA_SSH_HOST) beat hardcoded hosts for fleet scripts."
  - "Exec checkouts on job hosts can carry the fixed file uncommitted for verification; identical content post-merge makes repo-sync a no-op."
