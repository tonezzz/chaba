# dispatch outcome — litellm-liveliness-watchdog (attempt 3, this session)

## What happened

Attempt 1 (mn01) died exit=137 before writing anything. Attempt 2 (con01,
`dispatch/20261205-161822`) actually COMPLETED the work and pushed
`origin/dispatch/20261205-161822-add-a-small-timer-job-ssot-job`, but the
session ended before merge and merge-sweep could not land it ("no
served checkout for repo '?'"). This run recovered that branch instead of
re-implementing.

## What changed (on this branch)

Recovered via merge of `origin/dispatch/20261205-161822-...`:

- `scripts/litellm/liveliness-watchdog.py` — probes
  `http://100.102.134.91:4000/health/liveliness` with `curl --max-time 10`.
  After 2 consecutive failures (~10min at 5-min cadence) creates/reopens
  deduped board-api card `litellm-liveliness-alert` and comments probe
  detail; milestone comments at 6/12/24; RECOVERED comment closes the
  episode. State in `~/.local/state/litellm-liveliness-watchdog/state.json`
  keeps `consecutive_failures` — the hook for any future gated
  auto-remediation. Exits 1 on probe failure so timer-sentinel/
  job-health-sweep see it too. NEVER restarts litellm (per spec).
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `litellm-liveliness-watchdog`:
  host idc03, `every: 5min`, `timeout: 2m`, systemd dispatch.
- `systemd/generated/idc03/litellm-liveliness-watchdog.{service,timer}` —
  rendered units (OnBootSec=1min, OnUnitActiveSec=5min).
- `docs/ssot/jobs/infrastructure/2026-12-05-litellm-liveliness-watchdog.yml`
  — runbook (incident signature, alert policy, env, verify, install,
  open decisions) + this session's `coexistence:` section.
- `docs/ssot/generated/jobs.*.yml` — catalog regenerated
  (`render-jobs-catalog.py`); idc03 catalog now lists the job.
- Merge conflict in ssot.jobs.yml resolved keeping BOTH new entries
  (`litellm-restart` from master + `litellm-liveliness-watchdog`).

## Verified

- `python3 -c yaml.safe_load` on ssot.jobs.yml and the runbook — OK.
- `scripts/render-jobs.py --host idc03 --ids litellm-liveliness-watchdog --check` — OK (no unit drift).
- `liveliness-watchdog.py --check` / `--dry-run` exercised, incl. a real
  FAIL path (connection refused -> rc=1, correct detail string).
- Live probe of the target from con01: TCP connect OK, HTTP times out —
  see below.

## Live finding (reported on card comms)

LiteLLM wedged AGAIN during this session (~12:50 +07): `curl -m10` to
:4000/health/liveliness times out both from con01 AND from idc03 itself,
while `litellm.service` shows active/running. The TEMPORARY
`litellm-liveliness-guard` (auto-restart stopgap, max 8/day) did restart
#6 at 12:40; its own probe was OK at 12:44 and the wedge recurred <10min
later. Restart buys minutes, not hours — evidence the wedge mechanism is
not only the weekly heap/swap ratchet (card
litellm-weekly-restart-cadence-to-reset-97c28b stays in review; cadence
question unanswered by Tony's "proceed"). The watchdog's board-alerting
role is complementary: guard restarts silently, watchdog makes episodes
visible. Auto-remediation for the permanent job stays gated per the
answered board request; documented in the runbook.

## How to verify / finish

1. Merge this dispatch branch (merge-sweep or manual).
2. On idc03 after chaba-repo-sync delivers the script:
   `scripts/render-jobs.py --host idc03 --ids litellm-liveliness-watchdog --install`
3. `journalctl --user -u litellm-liveliness-watchdog.service` and
   `liveliness-watchdog.py --check` on idc03.
4. First real wedge creates card `litellm-liveliness-alert` lazily.

Open decision still on the card: whether the temporary guard's auto-
restart should be kept, folded into the watchdog, or removed once the
permanent decision lands.

lessons:
- A dispatch branch pushed by a dead session is recoverable — check
  `git branch -r | grep <session-slug>` before re-implementing; merge-sweep
  may never land it ("no served checkout for repo '?'").
- ssot.jobs.yml is a hot file: two jobs added at the same anchor
  (litellm-ledger) conflict on every parallel dispatch — expect and
  resolve by keeping both entries.
- `docs/ssot/generated/jobs.*.yml` is rendered by
  `scripts/render-jobs-catalog.py` and drifts whenever ssot.jobs.yml gains
  entries — regenerate it in the same commit.
- LiteLLM :4000 wedge signature verified live twice: TCP connect succeeds
  (~0.2s) but HTTP hangs to timeout; `systemctl is-active` stays "active"
  — only the HTTP probe detects it.
- `litellm-liveliness-guard` (temporary auto-restart, max 8/day) was
  already live on idc03 before this watchdog — check ssot.jobs.yml for
  sibling probe jobs before designing alerting to avoid duplicate probes.
