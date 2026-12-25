# Dispatch outcome — lab-report-delivery-digest

Card: `lab-report-delivery-digest` (follow-up to KNB-0070)
Branch: `dispatch/20261218-164129-follow-up-to-knb-0070-report-l` — commit `c54ac99ec47` (9 files, +572)
Host: idc02 worktree; live touches on idc02 (web docroot), idc03 (systemd via ansible), tony-omen (HA websocket)

## What changed

1. **`scripts/report-delivery-digest.py`** (new) — reads `docs/ssot/generated/report-ledger.yml`, diffs per-request status against `data/report-ledger-digest-state.json` (gitignored runtime state — correct for the writer host), emits a <20-line digest of NEW transitions into `produced`/`delivered` plus the still-awaiting count and oldest item. Posts through the existing door only: ONE `/publish` milestone (`visibility: members` — required for the members-surface telegram sink) whose fan-out writes the board audit comm onto the standing card `lab-report-request-ledger` AND sends Telegram; server-side noise policy debounces. First run seeds baseline silently; later runs post only on real deltas (`--force-post`, `--dry-run`, `--no-post`, `--state`, `--ledger`, `--api`, `--card` flags).
   - Verified: baseline run → forged-delta run listed exactly the flipped item → second run "no new transitions" → real fire returned comms+publish sent; comms visible on `lab-report-request-ledger`.
   - Gotcha fixed during verification: remote `/publish` callers must pass `"from": "<daemon-name>"` (job_actor allows ACTORS or `^[a-z0-9][a-z0-9._-]{0,40}$`); `/comment` actors are only `{devin,ada,chaba,tony}`.

2. **Dashboard card** — new static app `stacks/web/public/apps/report-ledger/index.html` (fetches same-origin `/apps/board-api/report-ledger?limit=300`, renders open / produced-undelivered / delivered tiles, oldest-open-age, actionable table sorted by age). Deployed to the live edge docroot `idc02:~/web-srv/public/apps/report-ledger/` and registered in `apps.yml` (System & Ops). Added a `reports` panel view (iframe → `https://tony-ha.surf-thailand.com/apps/report-ledger/`) to the **tony-ha chaba-admin** dashboard via new `scripts/home-assistant/mutate-chaba-admin-report-ledger-tab.py` + `push-dashboard.py` websocket on tony-omen (`saved chaba-admin`); `lovelace.chaba_admin` readback confirms the view; `sync-ssot-from-live.sh --instance tony-ha` resynced the snapshot (clean one-view diff). Page verified 200 on `https://idc02.taila0626a.ts.net/apps/report-ledger/` and its API fetch returns live JSON. **Scope note:** only the tony-ha "Chaba admin" dashboard got the tab; ada-ha chaba-admin was left alone — same iframe URL makes it a one-mutate follow-up if wanted.

3. **Cadence** — `ssot.jobs.yml` job `report-ledger-nightly` on idc03 (served checkout `chaba-tony-dell`, `on_calendar *-*-* 07:45`, persistent, 20m): oneshot ExecStart chain `report-ledger.py` → `report-delivery-digest.py` (digest runs only if regen succeeds). Units rendered to `systemd/generated/idc03/` and installed via `ansible/playbooks/jobs-units-converge.yml --limit idc03 -e jobs_units_apply=true -e card_id=lab-report-delivery-digest` — timer **enabled+active**, next elapse **2026-12-19 07:46 +07**, playbook verify "0 problem(s)". This also covers the intent of `nightly-report-ledger-refresh-timer-host-46758e` (commented there).
   - First-run evidence: manual `systemctl --user start` on idc03 — step 1 regenerated the ledger rc=0 (279 requests); step 2 failed rc=2 solely because `report-delivery-digest.py` isn't on the served checkout until this branch merges (hourly mirror sync — well before the 07:45 fire). Recorded in job-runs.jsonl.

## Side effects to know

- The converge apply also repaired pre-existing idc03 drift: activated declared-but-inactive `gmail-token-watch.timer` + `god-benchmark-wiki-refresh.timer`, and refreshed unit files for `fleet-restic-backup`, `news-event-*`, `primary-source-boi` to match committed manifests (converge's designed behavior).
- Verification left a "probe" comment and one real digest comms+Telegram on `lab-report-request-ledger`.

## How to verify

- `python3 scripts/report-delivery-digest.py --dry-run` in a checkout; run twice with `--state /tmp/x.json` → second shows "no new transitions".
- `curl https://idc02.taila0626a.ts.net/apps/report-ledger/` (or the HA tab on tony-ha chaba-admin → Reports).
- `ssh idc03 'systemctl --user list-timers report-ledger-nightly.timer'` → active; `journalctl --user -u report-ledger-nightly.service` after 07:45.
- Job trail: `docs/ssot/jobs/infrastructure/2026-12-18-report-delivery-digest.yml`.

lessons:
- board-api `/publish` needs `"from"` matching ACTORS or a daemon-name regex when the caller isn't loopback — remote digest producers must set it or get a bare 400.
- `/publish`'s board sink already writes the audit comm to the event's `card` ref — a separate `/comment` post duplicates it; one publish covers comms+telegram.
- `visibility: members` is required for the telegram sink surface; `private` events never reach Telegram.
- jobs-units-converge `--limit <host> -e jobs_units_apply=true` also activates OTHER declared-but-inactive timers on that host — expect fleet drift repair, not just your unit.
- web edge docroot on idc02 (`~/web-srv/public`) is a live superset of `stacks/web/public` — new static apps deploy by copying the dir in AND committing the source + apps.yml entry.
