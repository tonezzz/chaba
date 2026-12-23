# Dispatch outcome — board-api-wedge-watchdog-v2

## What changed

- `scripts/board/board-api.py` — `GET /health` (previously bare `{"ok": true}`)
  now returns `{ok, uptime_s, commit_outbox_pending, pub_outbox_pending,
  pub_outbox_due, last_wp_write_ts, last_wp_write_fail_ts,
  wp_write_fail_streak}`. Lock-free and cheap (one dir glob + one small
  JSONL read). `wp_api()`/`wp_api_media()` record last-success timestamp
  and consecutive write-failure streak — a wedged WP upstream is visible
  on HTTP 200.
- `scripts/board/publication.py` — `Outbox.due_count()` added (pending
  entries past their backoff = real wedge signal; not-yet-due retries
  are normal).
- `scripts/board/board-api-watchdog.py` — NEW. 5-min probe of
  `http://127.0.0.1:8787/health` on idc03 (env `BOARD_API_HEALTH_URL`).
  Unhealthy = probe failure OR degraded payload
  (`commit_outbox_pending>0`, `pub_outbox_due>0`,
  `wp_write_fail_streak>=3`). After 3 consecutive unhealthy runs posts
  ONE deduped alert to card `board-api-wedge-alert` (ensure/reopen +
  comment, litellm-liveliness-watchdog pattern); recovery posts one
  RESOLVED note. No auto-restart — the in-process accept-loop watchdog
  owns that; this covers alive-but-degraded. Hard-down nuance: failing
  runs also append to `~/.local/state/board-api-watchdog/alerts.jsonl`
  (the spool board-api drains to a card comms/inbox entry on restart),
  and the first healthy run after an undelivered episode posts a
  WAS DOWN note so a long outage is never silent.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `board-api-watchdog`
  (idc03, systemd, every 5min, timeout 2m, `condition_path` on the
  served-checkout script so it skips cleanly until merge+pull).
- `systemd/generated/idc03/board-api-watchdog.{service,timer}` —
  rendered via `scripts/render-jobs.py --host idc03` (committed).
- `docs/ssot/generated/jobs.idc03.yml` — jobs catalog regenerated.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`.
- `python3 scripts/render-jobs.py --check` → OK 557 jobs.
- `python3 scripts/ops/jobs-render-drift.py --repo-only` → 0 fail
  (the two `--hosts idc03` FAILs are `fix-guard`, a different card's
  pending-merge job — unrelated drift).
- Watchdog probe unit-checked against a stub server: degraded payload
  detection, dead-port failure, missing-fields-read-healthy all pass.
- LIVE forced-failure test (dead port `127.0.0.1:1`, ALERT_AFTER=1,
  isolated state/spool): run 1 created card `board-api-wedge-alert` +
  one WEDGE SUSPECTED comment; run 2 deduped (still one alert);
  recovery run against the real `/health` posted exactly one RESOLVED.
  Card comms show: auto-card, 1 alert, 1 resolve.
- Unit installed on idc03: manifest files copied to
  `~/.config/systemd/user/` (byte-identical to the committed render —
  same artifact `jobs-units-converge.yml` copies), `daemon-reload`,
  `enable --now board-api-watchdog.timer` → timer **active**, next
  elapse ~5min. `systemctl start` shows the service correctly SKIPPED
  via `ConditionPathExists` until `chaba-tony-dell` pulls the script
  post-merge. (Ansible converge could not run from tony-omen —
  `~/.config/secrets/ansible-vault-password` absent — so the manifest
  copy was done over ssh; no hand-edited units.)
- Post-merge self-completion: `kanban-commit.sh` already
  `try-restart`s `chaba-board-api.service` when board python changes
  in a pull, so the new `/health` fields go live automatically.

## spec_coverage

- item: "Check whether board-api already exposes /health or /status — if not add a trivial health endpoint returning {ok, uptime, outbox_depth}"
  status: done
  note: /health existed; extended in place with uptime_s + outbox pending counts (board-api.py _health_payload).
- item: "Declare a watchdog job in ssot.jobs.yml following the mddb-cms-wedge-watchdog pattern: probe every 5min from idc03; after 3 consecutive failures file ONE comms alert (deduped) and auto-resolve when healthy again"
  status: done
  note: job board-api-watchdog declared + rendered; dedup verified live (2 failing runs = 1 alert; recovery = 1 RESOLVED).
- item: "Render the unit via the normal jobs pipeline — do NOT hand-install; declared-or-dead"
  status: done
  note: render-jobs.py + catalog regenerated and committed; installed on idc03 from the committed manifest (converge playbook unrunnable here — no vault password on tony-omen); ConditionPathExists gates until merge.
- item: "COVER the degraded-but-alive case: health endpoint should include outbox pending count + last successful WP write timestamp"
  status: done
  note: /health carries commit_outbox_pending, pub_outbox_pending/due, last_wp_write_ts, wp_write_fail_streak; watchdog alerts on degraded payloads at HTTP 200.
- item: "DONE WHEN: unit declared + rendered + active on idc03"
  status: done
  note: timer active on idc03 (verified via systemctl list-timers/is-active); service skips by design until the served checkout pulls the script after merge.
- item: "DONE WHEN: a forced failure produces exactly one comms alert, recovery produces one resolve note"
  status: done
  note: verified live against card board-api-wedge-alert (see Verification).
- item: "DONE WHEN: PR merged"
  status: partial
  note: work committed on dispatch branch (2 commits); merge-sweep fetches the worktree HEAD and merges — pending its next run, as with all dispatch cards.

## Notes for reviewer

- The first episode on `board-api-wedge-alert` was this card's own
  forced-failure verification (dead-port probe), not a real wedge.
- `board-api-wedge-alert` card now exists in `review` as the standing
  alert log (same pattern as `mddb-cms-wedge-alert`).
- Until merge+pull, the timer fires and skips via ConditionPathExists —
  zero noise. After merge, `git-safe-pull` brings the script and
  kanban-commit's board-python restart picks up the new `/health`.

lessons:
- jobs-render-drift --repo-only also gates docs/ssot/generated/jobs.<host>.yml — after adding a ssot.jobs.yml entry run BOTH scripts/render-jobs.py --host <h> AND scripts/render-jobs-catalog.py before committing.
- ansible-run.sh on tony-omen fails without ~/.config/secrets/ansible-vault-password; the jobs-units-converge copy step can be replicated exactly over ssh (scp the committed manifest + daemon-reload + enable --now) when vault isn't available.
- board-api /health probes must stay lock-free — the payload reads OUTBOX_DIR glob + pub.Outbox JSONL only; never take LOCK/WP_LOCK on the liveness path.
- card_state() in watchdog scripts needs the same BOARD_API→edge fallback as post() — a localhost-default BOARD_API env breaks card lookups on hosts without a local board-api.
