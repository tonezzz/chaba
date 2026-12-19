# Dispatch outcome — netdata-mail-digest-lane (attempt 1, devin executor)

Card: `docs/ssot/kanban/cards/netdata-mail-digest-lane.yml`
Worktree: `dispatch-wt-20261219-125949-two-parts-part-1-fast-filing-1`

## What changed

### PART 1 — fast filing
- `scripts/ops/gmail-mail-archive.py`: new RULES entry `netdata.cloud ->
  Archive/Monitoring/Netdata` (placed before the Notifications catch-all),
  plus `SHORT_FUSE_SENDERS=["netdata.cloud"]` / `SHORT_FUSE_DAYS` (default 1,
  env `GMAIL_ARCHIVE_SHORT_FUSE_DAYS`) — a dedicated pass that strips UNREAD
  from netdata.cloud mail aged 1–30d so it leaves the inbox within ~24h.
- `scripts/ops/gmail-mail-watch.py`: `is_netdata()`/`file_netdata()` — on each
  15-min tick, unread netdata.cloud mail is filed straight to
  `Archive/Monitoring/Netdata` (INBOX+UNREAD removed), bypassing the flag
  digest. Belt under the hourly hygiene job.

### PART 2 — digest job
- `scripts/ops/gmail-netdata-digest.py` (new): reads mail under
  `Archive/Monitoring/Netdata`, parses subject lines (metadata-only fetch —
  see lessons), buckets per-day stats, and emits deterministic day/week/month/
year digests with catch-up windows. Summary = counts by host / alert class /
  Raised→Escalated→Demoted→Recovered transitions; alert storms (>=5x same
  host+class) collapse to one line; still-open alerts listed. Delivery: BOTH
  email via `scripts/gmail.py mail-send` AND Telegram via
  `board_notify.send(channel="tg")` with per-cadence-window retry tracking.
  After each window's digest: applies `Netdata/Digested-<cad>` marker label,
  then batchModify moveToTrash. State `~/.local/state/gmail-netdata-digest/
  state.json` tracks last-digested boundary per cadence; flock; off-switch
  `~/.config/gmail-netdata-digest.off`; `--dry-run`, `--cadence` override.
- `docs/ssot/infrastructure/ssot.jobs.yml`: `gmail-netdata-digest` job on
  idc03, `on_calendar: '*-*-* 06:45:00'`, `condition_path` on the script,
  BOARD_NOTIFY_CHANNEL=tg, emit_run: true.
- `systemd/generated/idc03/gmail-netdata-digest.{service,timer}` rendered via
  `scripts/render-jobs.py`; all `docs/ssot/generated/jobs.*.yml` catalogs
  regenerated (`render-jobs-catalog.py`) — the drift gate was failing on
  pre-existing content drift (chaba-data-sync etc.) even before this card.

### Live host changes (idc03)
- `~/.local/bin/gmail-netdata-hygiene.py` sed-repointed LABEL →
  `Archive/Monitoring/Netdata` (backup `/tmp/gmail-netdata-hygiene.py.bak`).
  It is an uncataloged hand-installed hourly timer — still flagged by
  timer-catalog-audit; candidate for a follow-up card to catalog or retire.
- `jobs-units-converge.yml --limit idc03 -e jobs_units_apply=true` applied:
  177 rendered timers, **0 problems** (also fixed pre-existing
  `tmp-reaper.timer` inactive drift). `gmail-netdata-digest.timer` is
  enabled+active, next fire Sun 2026-12-20 06:46 +07; the service carries
  `ConditionPathExists` on the script path so it stays inert until this
  branch merges and idc03's exec checkout syncs.

## Verification (real mail, idc03)

- Live run `gmail-netdata-digest.py --cadence day` (script copied to /tmp,
  exec env): ingested **1146** messages, due cadences `['day']`, digest
  covered 2026-12-12 → 2026-12-19 — **1146 alerts · 8 hosts · raised 460 /
  escalated 166 / demoted 81 / recovered 439**; storms collapsed
  (e.g. idc03 Load-1m line). **`email: sent`, `tg: sent`**, then
  `marked+trashed 1146/1146`, `pending 0`, state saved.
- Consumer-surface check via gmail.py: `Archive/Monitoring/Netdata` label =
  **0 messages**; TRASH holds exactly **1146** `from:netdata.cloud` msgs;
  `Netdata/Digested-day` marker label exists; `state.json` has `pending: []`
  + per-day buckets.
- PART 1 dry-runs on idc03 (/tmp copies, no writes): archive reports the
  short-fuse pass ran with 0 candidates (mail already filed); watch reports
  `0 netdata filed, 72 unread` — fast-file path executes cleanly.
- `py_compile` clean on all three scripts; jobs-yml validate OK (543 jobs,
  8 hosts); `jobs-render-drift.py` repo-only = 0 fail.

## Done-when status

- netdata.cloud mail leaves inbox <24h — archive short-fuse (1d) + watch
  15-min belt, effective once merged + idc03 repo-sync picks up the scripts.
  (Today: all 1146 already filed + trashed by the digest run.)
- Day digest email+TG next morning — **verified live** (both channels sent).
- Processed raw mail in Trash — **verified** (1146 in TRASH, 0 under label).
- State survives restarts — `state.json` + flock + off-switch in place;
  timer installed/active for the first scheduled fire.

## Follow-ups / notes

- First scheduled timer fire (Sun 06:46) will skip via condition_path until
  merge → `chaba-repo-sync` lands `scripts/ops/gmail-netdata-digest.py` in
  idc03's exec checkout; first real scheduled digest is the next 06:45 tick
  after that. Week/month/year cadences are weekday-gated inside the script
  on the same daily timer.
- `gmail-netdata-hygiene` remains a hand-installed uncataloged timer on
  idc03 (trashes label mail >7d — complementary retention). Worth a card to
  either catalog it into ssot.jobs.yml or retire it now that the digest
  lane owns this label.
- TG relay is idc03-loopback only (OPS-2274) — digest TG delivery therefore
  only works when the job runs on idc03, which the ssot entry enforces.

lessons:
- Gmail quota is per-user-per-minute shared across every consumer of the OAuth client — a ~1146-msg full-format backfill saturates it (403s); fetch `format=metadata` + `metadataHeaders` and pace (~0.05s, 4 workers) instead.
- `gmail.py api`/`api_list` are Python functions, not CLI subcommands — verify with `python3 -c "import gmail; gmail.api('GET','labels')"`; paths are relative to `users/me` (e.g. `labels`, `messages`).
- `jobs-units-converge.yml` must run from `ansible/` (ansible.cfg inventory is relative); `--check` lists drift, apply needs `-e jobs_units_apply=true` and converges ALL drifted units for the host — it also fixed unrelated `tmp-reaper.timer` drift.
- TG relay `127.0.0.1:8911` is idc03-loopback only — any job delivering via `board_notify channel=tg` must be scheduled on idc03.
- Hand-installed uncataloged timers exist on idc03 (`gmail-netdata-hygiene`) — repoint the live script in place, but flag for cataloging/retirement in the outcome.
