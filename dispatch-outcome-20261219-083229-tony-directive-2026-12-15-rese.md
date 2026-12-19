# Dispatch outcome — ops-tg-research-digest (attempt 4, mn01/devin)

## What changed (commit 41efd42b8da on dispatch/20261219-083229-...-rese)

**Research digest section** — `scripts/report-daily-brief.py` gains
`research_section()`, appended to `comms_md` so it rides the existing
`tony-team-digest` CMS page AND the lane-narration stdin (a section,
not a new message — tg-channels-control-surface open decision 1). The
"## Research & VI pulse" block contains:

- VI scoreboard snapshot — newest `docs/reports/vi-scoreboard-*.json`
  headline + up to 4 forward rows filtered to `n_obs>1` (KNB-2519's
  weekly job output; placeholder rows excluded).
- Study findings — cards tagged `research` updated in the digest
  window (linkage/FDI/bank-credit/tech-shock et al.).
- Verdict queue depth — live count of pending `docs/reports/assessments`
  drafts (same `verdict:` front-matter signal as vi-verdict-triage.py).
- Cards awaiting Tony decision — open board requests (top 8).
- Ops event watch — events since window start read from the watcher
  JSONL sinks (`COMMS_OPS_SINK_DIR`, default `~/.local/state`).

**Ada lane → ada-ha group** — `scripts/report-comms-narrate.py` lanes
now carry a `chats` list. ada posts the same narration to Tony DM
(relay default) AND group `-5410424865`. `COMMS_NARRATE_CHAT_<LANE>`
still wins as single-target override; new `COMMS_NARRATE_CHATS_<LANE>`
replaces the list. kaewta unchanged. No chaba TG lane built (LINE
blocked, per spec).

**Ops-events batching** (scope-expanded item 2) — `ssot.jobs.yml`:
kanban-notify, nest-queue-watch, devin-dispatch-tg-watch flipped
`BOARD_NOTIFY_CHANNEL=tg` → `file` with stable sinks
`%h/.local/state/<name>.jsonl` (not the /tmp default). Generated idc03
units re-rendered and committed. Watcher docstrings updated.
`board_notify.py` file channel now mkdirs the sink parent.

**Docs** — `ssot.comms-digest.yml` documents `research_pulse` +
`ops_event_batching`; job trail at
`docs/ssot/jobs/reports/2026-12-19-tg-research-digest.yml`.

## Verified

- `research_section()` run against live card dir + reports: correct
  scoreboard rows, 9 research cards in window, verdict queue 52/8,
  11 open requests, clean degradation when sinks absent.
- `tests/test_comms_narrate.py`: 16/16 pass incl. new ada DM+group and
  chat-override tests.
- `render-jobs.py --host idc03 --ids <3 watchers>` regenerates units
  with the new Environment lines (verified in committed units).
- YAML + SSOT validation passed via pre-commit hook.

## Pending install (job-card rule — dispatch cannot install units)

- Re-install the 3 idc03 units post-merge:
  `render-jobs.py --host idc03 --ids kanban-notify,nest-queue-watch,devin-dispatch-tg-watch --install`
  (or jobs-units-converge). Until then watchers keep live-posting TG.
- First live group narration: next daily-brief.timer fire (19:05 +07)
  after merge — expect `[ada]` digest post in -5410424865.

## Notes / caveats

- The card's comms "SCOPE EXPANDED" text is truncated mid-sentence at
  the API level ("...and ") — implemented the literal scope (file
  channel + stable sinks + digest rollup) per the source doc's
  decision-2 recommendation. Live TG remains for board requests and
  dispatch FAILED (devin-dispatch-watch HA push — unchanged).
- Source doc `docs/reports/tg-channels-control-surface-2026-12-15.md`
  is NOT in the repo — it lives as MDDB `ada-cms-pages/
  tg-channels-control-surface`. Worth committing a copy.
- `jobs-render-drift.py --repo-only` shows 1 PRE-EXISTING fail
  (tony_dell/set-paper-trade.service content drift) — unrelated to
  this change.
- Worktree was ~30 commits behind origin/master at session start;
  merge-sweep handles landing.

lessons:
- The tg-channels-control-surface doc was never committed to the repo — it lives in MDDB ada-cms-pages; card specs citing docs/reports paths may point at CMS-only artifacts. Check MDDB /v1/get before declaring a source missing.
- board_notify file-channel events carry UTC ISO `at` — digest window filters must go through _parse_iso (tz-aware), not string compare.
- vi-scoreboard variants with n_obs<=1 are 0.0% placeholders — filter forward rows on n_obs>1 or the digest shows noise.
- render-jobs.py writes systemd/generated/<host>/<id>.{service,timer} into the worktree — those generated units ARE tracked and must be committed with ssot.jobs.yml changes.
